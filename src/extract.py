#!/usr/bin/env python3
"""Pull the study's procedures out of every downloaded price file into out/prices.csv.

Streams each raw file (csv module for CSV, ijson for JSON), so memory stays small
even for the 21.5 GB Mayo file. Handles the CMS template as published by these
hospitals: v2/v3 "tall" CSV, "wide" CSV (one column group per payer/plan) and JSON.

Rules:
  * A row matches a procedure when any of its codes equals the procedure code:
    CPT procedures match code type CPT or HCPCS; MS-DRG procedures match type MS-DRG
    (leading zeros ignored). A multi-code row that matches two procedures yields a
    row for each.
  * Every value is copied verbatim from the raw file (strings stripped of outer
    whitespace; JSON numbers kept in their literal decimal form). Only placeholder
    tokens such as "N/A" or "null" are written as empty. Nothing is computed.
  * All billing classes and modifier rows are kept; modifiers are in `modifiers`.
  * One output row per payer/plan entry. A charge with no payer entries yields
    one row with empty payer fields (gross / cash / min / max only).
  * source_locator: CSV  -> "line:<physical line where the record starts>"
                    (wide CSV adds ";payer_plan:<payer>|<plan>")
                    JSON -> "standard_charge_information[i].standard_charges[j]"
                            + ".payers_information[k]" for payer rows.

Usage:  python -I src/extract.py                 (all files in raw/manifest.csv)
        python -I src/extract.py --only 030037    (comma-separated CCNs)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crosswalk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"

PRICE_COLS = ["ccn", "hospital", "system", "code_type", "code", "description_in_file",
              "setting", "billing_class", "modifiers", "payer_name", "plan_name",
              "payer_family", "methodology", "negotiated_dollar", "negotiated_percentage",
              "negotiated_algorithm", "median_amount", "p10", "p90", "count",
              "gross_charge", "discounted_cash", "min_negotiated", "max_negotiated",
              "file_last_updated", "source_file", "source_locator"]

QUALITY_COLS = ["ccn", "hospital", "system", "status", "file_last_updated", "file_version",
                "file_format", "source_file", "file_location_names", "file_records_total",
                "file_payer_entries_total", "rows_matched", "procedures_found",
                "procedures_total", "procedures_missing", "payer_rows", "share_dollar",
                "share_percentage_only", "share_algorithm_only", "share_no_rate",
                "share_median", "note"]

NULL_TOKENS = {"", "n/a", "na", "null", "none", "nan"}
CPT_TYPES = {"CPT", "HCPCS"}

csv.field_size_limit(1 << 30)


# --------------------------------------------------------------------------- helpers
def clean(v) -> str:
    """Verbatim text of a raw value; placeholder tokens become ''."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Decimal):
        s = str(v)
    else:
        s = str(v).strip()
    return "" if s.lower() in NULL_TOKENS else s


def load_procedures(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


class Matcher:
    """Maps a list of (code, type) pairs from the file to our procedures."""

    def __init__(self, procedures: list[dict]):
        self.cpt = {p["code"].strip().upper(): p for p in procedures if p["code_type"] in ("CPT", "HCPCS")}
        self.drg = {p["code"].strip().lstrip("0"): p for p in procedures if p["code_type"] == "MS-DRG"}
        self.all_codes = set(self.cpt) | set(self.drg) | {p["code"].strip() for p in procedures}

    def match(self, codes: list[tuple[str, str]]) -> list[dict]:
        found, seen = [], set()
        for code, ctype in codes:
            c, t = code.strip().upper(), ctype.strip().upper()
            p = None
            if t in CPT_TYPES:
                p = self.cpt.get(c)
            elif t == "MS-DRG":
                p = self.drg.get(c.lstrip("0"))
            if p is not None and id(p) not in seen:
                seen.add(id(p))
                found.append(p)
        return found


def blank_row() -> dict:
    return {c: "" for c in PRICE_COLS}


# --------------------------------------------------------------------------- CSV
def _tidy_header(h: str) -> str:
    """Header text with BOM/outer spaces removed and spaces around '|' dropped
    (Mayo writes "standard_charge | methodology")."""
    return re.sub(r"\s*\|\s*", "|", h.strip().lstrip("\ufeff").strip())


def _norm_header(h: str) -> str:
    return _tidy_header(h).lower()


def parse_csv(path: Path, matcher: Matcher, stats: dict):
    """Yield (procedure, row_fields) for matching records in a CMS CSV (tall or wide)."""
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f)
        meta_head = next(reader)
        meta_vals = next(reader)
        meta = {_norm_header(k): (meta_vals[i].strip() if i < len(meta_vals) else "")
                for i, k in enumerate(meta_head)}
        stats["file_last_updated"] = meta.get("last_updated_on", "")
        stats["file_version"] = meta.get("version", "")
        stats["file_location_names"] = meta.get("location_name", "")
        raw_header = [_tidy_header(h) for h in next(reader)]
        header = [h.lower() for h in raw_header]
        idx = {h: i for i, h in enumerate(header)}
        code_cols = []
        n = 1
        while f"code|{n}" in idx:
            code_cols.append((idx[f"code|{n}"], idx.get(f"code|{n}|type")))
            n += 1
        if not code_cols:
            raise ValueError(f"{path.name}: no code|N columns in header")
        wide = "payer_name" not in idx
        stats["file_format"] = "csv_wide" if wide else "csv_tall"
        payer_groups = _wide_groups(raw_header) if wide else None

        def g(row, name):
            i = idx.get(name)
            return clean(row[i]) if i is not None and i < len(row) else ""

        records = payer_entries = 0
        prev_end = reader.line_num
        for row in reader:
            start_line = prev_end + 1
            prev_end = reader.line_num
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            records += 1
            if not wide and g(row, "payer_name"):
                payer_entries += 1
            # cheap pre-filter before building the code list
            codes = []
            hit = False
            for ci, ti in code_cols:
                if ci < len(row):
                    code = row[ci].strip()
                    if code:
                        ctype = row[ti].strip() if ti is not None and ti < len(row) else ""
                        codes.append((code, ctype))
                        if code.upper() in matcher.all_codes or code.lstrip("0") in matcher.all_codes:
                            hit = True
            if not hit:
                continue
            procs = matcher.match(codes)
            if not procs:
                continue
            base = {
                "description_in_file": g(row, "description"),
                "setting": g(row, "setting"),
                "billing_class": g(row, "billing_class"),
                "modifiers": g(row, "modifiers"),
                "gross_charge": g(row, "standard_charge|gross"),
                "discounted_cash": g(row, "standard_charge|discounted_cash"),
                "min_negotiated": g(row, "standard_charge|min"),
                "max_negotiated": g(row, "standard_charge|max"),
            }
            if not wide:
                rec = dict(base)
                rec.update({
                    "payer_name": g(row, "payer_name"),
                    "plan_name": g(row, "plan_name"),
                    "methodology": g(row, "standard_charge|methodology"),
                    "negotiated_dollar": g(row, "standard_charge|negotiated_dollar"),
                    "negotiated_percentage": g(row, "standard_charge|negotiated_percentage"),
                    "negotiated_algorithm": g(row, "standard_charge|negotiated_algorithm"),
                    "median_amount": g(row, "median_amount"),
                    "p10": g(row, "10th_percentile"),
                    "p90": g(row, "90th_percentile"),
                    "count": g(row, "count"),
                    "source_locator": f"line:{start_line}",
                })
                for p in procs:
                    yield p, rec
            else:
                emitted = False
                for (payer, plan), cols in payer_groups.items():
                    vals = {k: (clean(row[i]) if i < len(row) else "") for k, i in cols.items()}
                    if not any(vals.get(k) for k in ("negotiated_dollar", "negotiated_percentage",
                                                       "negotiated_algorithm", "median_amount")):
                        continue
                    rec = dict(base)
                    rec.update({"payer_name": payer, "plan_name": plan,
                                "source_locator": f"line:{start_line};payer_plan:{payer}|{plan}"})
                    for k in ("methodology", "negotiated_dollar", "negotiated_percentage",
                              "negotiated_algorithm", "median_amount", "p10", "p90", "count"):
                        rec[k] = vals.get(k, "")
                    emitted = True
                    for p in procs:
                        yield p, rec
                if not emitted:
                    rec = dict(base)
                    rec["source_locator"] = f"line:{start_line}"
                    for p in procs:
                        yield p, rec
        stats["file_records_total"] = records
        stats["file_payer_entries_total"] = payer_entries if not wide else ""


def _wide_groups(header: list[str]) -> dict:
    """{(payer, plan): {field: column index}} for a wide CSV header.

    Payer and plan keep the header's own spelling; field names compare lower-case."""
    groups: dict = {}
    for i, h in enumerate(header):
        parts = [x.strip() for x in h.split("|")]
        parts[0] = parts[0].lower()
        if parts[0] == "standard_charge" and len(parts) == 4:
            payer, plan, field = parts[1], parts[2], parts[3].lower()
        elif parts[0] in ("median_amount", "10th_percentile", "90th_percentile", "count",
                          "estimated_amount", "additional_payer_notes") and len(parts) == 3:
            field, payer, plan = parts[0], parts[1], parts[2]
        else:
            continue
        field = {"10th_percentile": "p10", "90th_percentile": "p90"}.get(field, field)
        groups.setdefault((payer, plan), {})[field] = i
    return groups


# --------------------------------------------------------------------------- JSON
def parse_json(path: Path, matcher: Matcher, stats: dict):
    import ijson

    with open(path, "rb") as f:
        top = {}
        for prefix, event, value in ijson.parse(f):
            if prefix == "standard_charge_information" and event == "start_array":
                break
            if prefix in ("last_updated_on", "version") and event in ("string", "number"):
                top[prefix] = clean(value)
            if prefix == "location_name.item" and event == "string":
                top.setdefault("location_name", []).append(value)
    stats["file_last_updated"] = top.get("last_updated_on", "")
    stats["file_version"] = top.get("version", "")
    stats["file_location_names"] = "; ".join(top.get("location_name", []))
    stats["file_format"] = "json"

    records = payer_entries = 0
    with open(path, "rb") as f:
        for i, item in enumerate(ijson.items(f, "standard_charge_information.item")):
            records += 1
            charges = item.get("standard_charges") or []
            for sc in charges:
                payer_entries += len(sc.get("payers_information") or [])
            codes = [(clean(c.get("code")), clean(c.get("type")))
                     for c in (item.get("code_information") or []) if isinstance(c, dict)]
            procs = matcher.match(codes)
            if not procs:
                continue
            desc = clean(item.get("description"))
            for j, sc in enumerate(charges):
                mods = sc.get("modifier_code") or sc.get("modifiers") or ""
                if isinstance(mods, list):
                    mods = "|".join(clean(m) for m in mods)
                base = {
                    "description_in_file": desc,
                    "setting": clean(sc.get("setting")),
                    "billing_class": clean(sc.get("billing_class") or item.get("billing_class")),
                    "modifiers": clean(mods),
                    "gross_charge": clean(sc.get("gross_charge")),
                    "discounted_cash": clean(sc.get("discounted_cash")),
                    "min_negotiated": clean(sc.get("minimum")),
                    "max_negotiated": clean(sc.get("maximum")),
                }
                loc = f"standard_charge_information[{i}].standard_charges[{j}]"
                payers = sc.get("payers_information") or []
                if not payers:
                    rec = dict(base, source_locator=loc)
                    for p in procs:
                        yield p, rec
                for k, pi in enumerate(payers):
                    rec = dict(base)
                    rec.update({
                        "payer_name": clean(pi.get("payer_name")),
                        "plan_name": clean(pi.get("plan_name")),
                        "methodology": clean(pi.get("methodology")),
                        "negotiated_dollar": clean(pi.get("standard_charge_dollar")),
                        "negotiated_percentage": clean(pi.get("standard_charge_percentage")),
                        "negotiated_algorithm": clean(pi.get("standard_charge_algorithm")),
                        "median_amount": clean(pi.get("median_amount")),
                        "p10": clean(pi.get("10th_percentile")),
                        "p90": clean(pi.get("90th_percentile")),
                        "count": clean(pi.get("count")),
                        "source_locator": f"{loc}.payers_information[{k}]",
                    })
                    for p in procs:
                        yield p, rec
    stats["file_records_total"] = records
    stats["file_payer_entries_total"] = payer_entries
    if not stats["file_last_updated"]:
        # last_updated_on may legally come after the big array; find it with a second pass
        with open(path, "rb") as f:
            for prefix, event, value in ijson.parse(f):
                if prefix == "last_updated_on" and event in ("string", "number"):
                    stats["file_last_updated"] = clean(value)
                    break


def sniff(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(4096).lstrip(b"\xef\xbb\xbf").lstrip()
    return "json" if head.startswith(b"{") else "csv"


def parse_file(path: Path, matcher: Matcher, stats: dict):
    if sniff(path) == "json":
        return parse_json(path, matcher, stats)
    return parse_csv(path, matcher, stats)


# --------------------------------------------------------------------------- driver
def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def share(n: int, d: int) -> str:
    return f"{n / d:.4f}" if d else ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", help="comma-separated CCNs")
    ap.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = Path(args.root)
    out = root / "out"
    out.mkdir(exist_ok=True)

    hospitals = read_csv(root / "hospitals.csv")
    procedures = load_procedures(root / "procedures.csv")
    matcher = Matcher(procedures)
    manifest_path = root / "raw" / "manifest.csv"
    manifest = read_csv(manifest_path) if manifest_path.exists() else []
    file_for = {m["ccn"]: m for m in manifest}
    only = set(args.only.split(",")) if args.only else None

    all_rows: list[dict] = []
    quality: list[dict] = []
    for h in sorted(hospitals, key=lambda r: r["ccn"]):
        if h["status"] != "ok" or (only and h["ccn"] not in only):
            continue
        q = {c: "" for c in QUALITY_COLS}
        q.update({"ccn": h["ccn"], "hospital": h["name"], "system": h["system"],
                  "status": h["status"], "procedures_total": len(procedures)})
        m = file_for.get(h["ccn"])
        path = root / m["local_path"] if m else None
        if not m or not path.exists():
            q["note"] = "status ok but no downloaded file yet (see raw/manifest.csv)"
            quality.append(q)
            print(f"{h['ccn']}: no file", file=sys.stderr)
            continue
        print(f"{h['ccn']}: parsing {m['local_path']}", file=sys.stderr, flush=True)
        stats: dict = {}
        rows = []
        for proc, rec in parse_file(path, matcher, stats):
            r = blank_row()
            r.update(rec)
            r.update({"ccn": h["ccn"], "hospital": h["name"], "system": h["system"],
                      "code_type": proc["code_type"], "code": proc["code"],
                      "source_file": m["local_path"]})
            rows.append(r)
        for r in rows:
            r["file_last_updated"] = stats.get("file_last_updated", "")
        all_rows.extend(rows)
        found = sorted({(r["code_type"], r["code"]) for r in rows})
        missing = [p["code"] for p in procedures if (p["code_type"], p["code"]) not in found]
        payer = [r for r in rows if r["payer_name"]]
        n = len(payer)
        dollar = sum(1 for r in payer if r["negotiated_dollar"])
        pct_only = sum(1 for r in payer if not r["negotiated_dollar"] and r["negotiated_percentage"])
        alg_only = sum(1 for r in payer if not r["negotiated_dollar"] and not r["negotiated_percentage"]
                       and r["negotiated_algorithm"])
        no_rate = n - dollar - pct_only - alg_only
        median = sum(1 for r in payer if r["median_amount"])
        q.update({k: stats.get(k, "") for k in ("file_last_updated", "file_version", "file_format",
                                                  "file_location_names", "file_records_total",
                                                  "file_payer_entries_total")})
        q.update({"source_file": m["local_path"], "rows_matched": len(rows),
                  "procedures_found": len(found), "procedures_missing": " ".join(missing),
                  "payer_rows": n, "share_dollar": share(dollar, n),
                  "share_percentage_only": share(pct_only, n),
                  "share_algorithm_only": share(alg_only, n), "share_no_rate": share(no_rate, n),
                  "share_median": share(median, n)})
        if stats.get("file_payer_entries_total") == 0:
            q["note"] = "file has no payer-specific negotiated charges at all (gross and cash only)"
        quality.append(q)
        print(f"  {len(rows)} rows, {len(found)}/{len(procedures)} procedures, "
              f"{n} payer rows", file=sys.stderr, flush=True)

    # payer crosswalk: add any new (payer, plan) pairs, then label rows from the file
    xw_path = root / "payers_crosswalk.csv"
    pairs = {(r["payer_name"], r["plan_name"]) for r in all_rows if r["payer_name"]}
    xw = crosswalk.update(xw_path, pairs)
    for r in all_rows:
        if r["payer_name"]:
            r["payer_family"] = xw.get((r["payer_name"], r["plan_name"]), {}).get("payer_family", "unmapped")

    # flag hospitals whose matched prices are identical to another hospital's
    sig_cols = ("code_type", "code", "setting", "billing_class", "modifiers", "payer_name", "plan_name",
                "negotiated_dollar", "negotiated_percentage", "negotiated_algorithm",
                "gross_charge", "discounted_cash")
    sigs: dict = {}
    for r in all_rows:
        sigs.setdefault(r["ccn"], []).append(tuple(r[c] for c in sig_cols))
    sigs = {k: tuple(sorted(v)) for k, v in sigs.items()}
    for q in quality:
        twins = sorted(k for k, v in sigs.items() if k != q["ccn"] and q["ccn"] in sigs and v == sigs[q["ccn"]])
        if twins:
            msg = "matched prices identical to " + ", ".join(twins)
            q["note"] = f"{q['note']}; {msg}" if q["note"] else msg

    _write(out / "prices.csv", PRICE_COLS, all_rows)
    _write(out / "quality.csv", QUALITY_COLS, quality)
    digest = hashlib.sha256((out / "prices.csv").read_bytes()).hexdigest()
    print(f"prices.csv: {len(all_rows)} rows, sha256 {digest}", file=sys.stderr)
    return 0


def _write(path: Path, cols: list[str], rows: list[dict]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


if __name__ == "__main__":
    sys.exit(main())
