"""Spot-check Table 1's PFS and ASC components against Noridian's published Arizona fee schedules, and the
PFS amounts against the data behind CMS's PFS Look-Up Tool.

Noridian is the Medicare contractor (MAC, jurisdiction F) that pays Arizona claims; its fee schedules are an
independent publication of the same CMS rates, already rounded to cents. Reads xlsx as data only (openpyxl).
Writes out/spotcheck.csv and prints a match count.
Run:  python3 -I src/spotcheck.py
"""
import csv
import json
import os
import sys

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cms  # noqa: E402
import rates  # noqa: E402

SC = os.path.join(cms.RAW, "spotcheck")
OUT = os.path.join(cms.ROOT, "out", "spotcheck.csv")


def noridian_pfs():
    out = {}
    wb = openpyxl.load_workbook(os.path.join(SC, "noridian-pfs-az00-jan2026.xlsx"), read_only=True)
    ws = wb.worksheets[0]
    for row in ws.iter_rows(values_only=True):
        if not row or len(row) < 4 or row[1] is None or not isinstance(row[3], (int, float)):
            continue
        fac = (row[0] or "").strip() == "#"
        out[(str(row[1]).strip(), (row[2] or "").strip(), "fac" if fac else "nonfac")] = float(row[3])
    return out


def noridian_asc():
    out = {}
    wb = openpyxl.load_workbook(os.path.join(SC, "noridian-asc-38060-jan2026.xlsx"), read_only=True)
    for row in wb.worksheets[0].iter_rows(values_only=True):
        if row and row[0] and isinstance(row[3], (int, float)) and not row[1]:
            out[str(row[0]).strip()] = float(row[3])
    return out


LOOKUP_CODES = ["45378", "43239", "70450", "72148", "66984", "74177"]


def lookup_tool_checks(pfs, gpci, add):
    """The PFS Look-Up Tool's own backend data (pfs.data.cms.gov): its RVUs and Arizona GPCIs, priced with the
    formula the tool documents. The rendered tool sits behind an AMA CPT license click-through we did not accept,
    so this checks the tool's data, not its screen."""
    loc = json.load(open(os.path.join(SC, "pfs-lookup-localities-2026.json")))["results"]
    az = [r for r in loc if r["locality"] == cms.AZ_MAC + cms.AZ_LOC]
    assert len(az) == 1, az
    g = (float(az[0]["gpci_work"]), float(az[0]["gpci_pe"]), float(az[0]["gpci_mp"]))
    add("AZ GPCIs equal GPCI2026.csv vs Look-Up Tool backend", "-", "-", float(g == gpci), 1.0)
    for code in LOOKUP_CODES:
        res = json.load(open(os.path.join(SC, f"pfs-lookup-indicators-{code}.json")))["results"]
        for r in res:
            if abs(float(r["conv_fact"]) - cms.CF_EXPECTED) > 1e-9 or r["modifier"].strip() not in ("", "26", "TC"):
                continue
            mod = r["modifier"].strip()
            ours = pfs[(code, mod)]
            for setting, pe_key, pe_ours, na in (("nonfac", "full_nfac_pe", ours["pe_nf"], r["full_nfac_pe_naflag"]),
                                                 ("fac", "full_fac_pe", ours["pe_f"], r["full_fac_pe_naflag"])):
                if na.strip() == "NA":
                    continue
                theirs = cms.pfs_amount(float(r["rvu_work"]), float(r[pe_key]), float(r["rvu_mp"]), g, float(r["conv_fact"]))
                mine = cms.pfs_amount(ours["work"], pe_ours, ours["mp"], gpci, ours["cf"])
                add(f"PFS {setting} vs Look-Up Tool backend RVUs", code, mod or "(none)", mine, round(theirs, 2))


def main():
    rows, _ = rates.build()
    by = {o["code"]: o for o in rows}
    pfs = cms.load_pfs()
    gpci, _ = cms.load_gpci()
    npfs, nasc = noridian_pfs(), noridian_asc()
    checks = []

    def add(what, code, mod, ours, theirs):
        checks.append({"check": what, "code": code, "modifier": mod, "ours": f"{ours:.4f}",
                       "ours_cents": f"{round(ours + 1e-9, 2):.2f}", "reference": "" if theirs is None else f"{theirs:.2f}",
                       "match": "Y" if theirs is not None and abs(round(ours + 1e-9, 2) - theirs) < 0.005 else "N"})

    for code in cms.CODES:
        if cms.GROUP_OF[code] == "labs":
            continue
        for mod in ("", "26", "TC"):
            r = pfs.get((code, mod))
            if not r:
                continue
            for setting, pe in (("nonfac", r["pe_nf"]), ("fac", r["pe_f"])):
                if setting == "nonfac" and r["nf_na"] == "NA":
                    continue
                ours = cms.pfs_amount(r["work"], pe, r["mp"], gpci, r["cf"])
                key = (code, mod, setting)
                # Noridian prints the facility row only when it differs from non-facility
                theirs = npfs.get(key, npfs.get((code, mod, "nonfac")) if setting == "fac" else None)
                add(f"PFS {setting} vs Noridian", code, mod or "(none)", ours, theirs)
        o = by[code]
        if o["asc_amount"] is not None:
            add("ASC amount CBSA 38060 vs Noridian", code, "(none)", o["asc_amount"], nasc.get(code))
    # the cap case: 70473 is capped in Arizona; Noridian flags it "C"
    r = pfs[("70473", "")]
    capped = cms.imaging_office(cms.pfs_amount(r["work"], r["pe_nf"], r["mp"], gpci, r["cf"]),
                                cms.load_oppscap()[("70473", "")][1])
    add("PFS nonfac after OPPS cap (70473 cap case) vs Noridian", "70473", "(none)", capped, npfs.get(("70473", "", "nonfac")))

    lookup_tool_checks(pfs, gpci, add)

    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(checks[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(checks)
    n = sum(c["match"] == "Y" for c in checks)
    for c in checks:
        if c["match"] != "Y":
            print("MISMATCH", c)
    print(f"spot-check: {n} of {len(checks)} matched to the cent -> {OUT}")
    for kind in sorted({c["check"].split(" vs ")[-1] for c in checks}):
        sub = [c for c in checks if c["check"].split(" vs ")[-1] == kind]
        print(f"  {kind}: {sum(c['match'] == 'Y' for c in sub)}/{len(sub)}")


if __name__ == "__main__":
    main()
