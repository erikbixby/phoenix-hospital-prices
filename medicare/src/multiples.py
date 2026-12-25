"""Table 2: each Phoenix hospital's commercial median as a multiple of what Medicare pays that hospital.

multiple = commercial_median / Medicare facility amount at that hospital:
  imaging, scopes, surgery -> OPPS national rate x (0.60 x hospital WI + 0.40)
  77067 (OPPS status A)    -> PFS TC, non-facility, Arizona
  labs                     -> CLFS rate
No doctor's fee on either side (the commercial medians are facility fees).

Writes out/commercial_vs_medicare.csv (one row per hospital x code) and out/multiples_summary.csv (medians by
level). Phoenix Children's (CCN 033302) is computed and kept with excluded=pediatric, and any critical access
hospital (Wickenburg here; Medicare pays it on its costs, not OPPS rates) with excluded=critical_access; both are
left out of every summary row.
Run:  python3 -I src/multiples.py
"""
import csv
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cms  # noqa: E402

OUT = os.path.join(cms.ROOT, "out", "commercial_vs_medicare.csv")
OUT_SUM = os.path.join(cms.ROOT, "out", "multiples_summary.csv")
PEDIATRIC_CCN = "033302"

COLS = ["hospital", "system", "ccn", "hospital_type", "code", "plain_name", "group", "commercial_median",
        "medicare_basis", "medicare_national_rate", "wage_index", "wage_index_source", "medicare_amount", "multiple",
        "below_medicare", "excluded", "note"]
SUM_COLS = ["level", "key", "n_pairs", "median_multiple", "min_multiple", "max_multiple", "n_below_1", "rank"]


def f4(x):
    return f"{x:.4f}"


def hospital_wi(ccn, impact, table2, table3):
    """The wage index OPPS applies to this hospital, and where it came from."""
    if ccn in impact:
        wi = impact[ccn]["wi"]
        if ccn in table2:
            assert abs(table2[ccn]["wi"] - wi) < 1e-9, (ccn, wi, table2[ccn]["wi"])
        return wi, "CY2026 OPPS final-rule impact file (post-reclassification WI; = IPPS FY2026 Table 2)"
    wi = table3[cms.PHX_CBSA]["wi"]
    return wi, "IPPS FY2026 Table 3, CBSA 38060 (hospital not in the OPPS impact file or Table 2)"


def build():
    pfs = cms.load_pfs()
    gpci, _ = cms.load_gpci()
    cf = pfs[("45378", "")]["cf"]
    assert abs(cf - cms.CF_EXPECTED) < 1e-9, cf
    addb = cms.load_addb()
    clfs = cms.load_clfs()
    impact = cms.load_opps_impact()
    table2 = cms.load_table2()
    table3 = cms.load_table3()
    names = cms.load_procedures()

    hosp = {}
    for r in csv.DictReader(open(cms.P["hospitals"], newline="", encoding="utf-8")):
        assert r["name"] not in hosp, f"duplicate hospital name {r['name']}"
        hosp[r["name"]] = r
    summary = list(csv.DictReader(open(cms.P["summary"], newline="", encoding="utf-8")))
    published = sorted({r["hospital"] for r in summary})
    unmatched = [h for h in published if h not in hosp]
    if unmatched:
        raise SystemExit(f"FAIL: published hospitals with no match in hospitals.csv: {unmatched}")

    tc77067 = pfs[("77067", "TC")]
    assert tc77067["status"] == "A"
    tc_amount = cms.pfs_amount(tc77067["work"], tc77067["pe_nf"], tc77067["mp"], gpci, cf)

    rows = []
    for r in summary:
        code = r["code"]
        if r["code_type"] != "CPT" or code not in cms.GROUP_OF or r["commercial_median"] == "":
            continue
        h = hosp[r["hospital"]]
        assert h["system"] == r["system"], (r["hospital"], h["system"], r["system"])
        ccn = h["ccn"]
        g = cms.GROUP_OF[code]
        note = []
        b = addb[code]
        if g == "labs":
            basis, nat, wi, wi_src = "CLFS", clfs[code], None, ""
            med = nat
        elif code == "77067":
            assert b["si"] == "A"
            basis, nat, wi, wi_src = "PFS TC non-facility (OPPS status A)", None, None, ""
            med = tc_amount
        else:
            assert b["si"] in cms.OPPS_PAID_SI, (code, b["si"])
            wi, wi_src = hospital_wi(ccn, impact, table2, table3)
            basis, nat = f"OPPS SI {b['si']} APC {b['apc']}", b["rate"]
            med = cms.opps_adjust(nat, wi)
        if not ccn[:1].isdigit():
            note.append("no CMS CCN in hospitals.csv (probably billed under another campus's CCN); metro WI used")
        if h["hospital_type"] == "critical_access":
            note.append("critical access hospital: Medicare pays it on cost, not OPPS, so the OPPS benchmark does not apply; left out of the headline")
        if ccn == PEDIATRIC_CCN:
            note.append("children's hospital: Medicare is no benchmark for children")
        commercial = float(r["commercial_median"])
        m = commercial / med
        rows.append({
            "hospital": r["hospital"], "system": r["system"], "ccn": ccn, "hospital_type": h["hospital_type"],
            "code": code, "plain_name": names[code], "group": g, "commercial_median": commercial,
            "medicare_basis": basis, "medicare_national_rate": nat, "wage_index": wi, "wage_index_source": wi_src,
            "medicare_amount": med, "multiple": m, "below_medicare": "Y" if m < 1.0 else "N",
            "excluded": ("pediatric" if ccn == PEDIATRIC_CCN
                         else "critical_access" if h["hospital_type"] == "critical_access" else ""), "note": "; ".join(note),
        })
    order = {c: i for i, c in enumerate(cms.CODES)}
    rows.sort(key=lambda o: (o["hospital"], order[o["code"]]))
    return rows


def summarize(rows):
    inc = [o for o in rows if not o["excluded"]]

    def stat(level, key, sub):
        ms = [o["multiple"] for o in sub]
        return {"level": level, "key": key, "n_pairs": len(ms), "median_multiple": statistics.median(ms),
                "min_multiple": min(ms), "max_multiple": max(ms), "n_below_1": sum(1 for x in ms if x < 1.0),
                "rank": ""}

    out = [stat("overall", "all", inc)]
    for g in cms.GROUPS:
        out.append(stat("group", g, [o for o in inc if o["group"] == g]))
    for c in cms.CODES:
        sub = [o for o in inc if o["code"] == c]
        if sub:
            out.append(stat("code", c, sub))
    hs = [stat("hospital", h, [o for o in inc if o["hospital"] == h]) for h in sorted({o["hospital"] for o in inc})]
    hs.sort(key=lambda s: (s["median_multiple"], s["key"]))
    for i, s in enumerate(hs, 1):
        s["rank"] = i
    out += hs
    ss = [stat("system", s, [o for o in inc if o["system"] == s]) for s in sorted({o["system"] for o in inc})]
    ss.sort(key=lambda s: (s["median_multiple"], s["key"]))
    for i, s in enumerate(ss, 1):
        s["rank"] = i
    out += ss
    return out


def fmt(v):
    if v is None:
        return ""
    return f4(v) if isinstance(v, float) else str(v)


def write(rows, summ, path=OUT, path_sum=OUT_SUM):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLS)
        for o in rows:
            w.writerow([fmt(o[c]) for c in COLS])
    with open(path_sum, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(SUM_COLS)
        for s in summ:
            w.writerow([fmt(s[c]) for c in SUM_COLS])


def main():
    rows = build()
    summ = summarize(rows)
    write(rows, summ)
    inc = [o for o in rows if not o["excluded"]]
    print(f"pairs: {len(rows)} total, {len(inc)} in headline (Phoenix Children's and critical access excluded: "
          f"{len(rows) - len(inc)}), hospitals in headline: {len({o['hospital'] for o in inc})}")
    for s in summ:
        print(f"{s['level']:8} {s['key'][:52]:52} n={s['n_pairs']:3} median={s['median_multiple']:6.2f} "
              f"range {s['min_multiple']:5.2f}-{s['max_multiple']:6.2f} below1={s['n_below_1']} {s['rank']}")
    srcs = sorted({(o["hospital"], o["wage_index"], o["wage_index_source"][:40]) for o in rows if o["wage_index"] is not None})
    print("WI by hospital:", sorted({(w, s) for _, w, s in srcs}))
    print(f"wrote {OUT}\nwrote {OUT_SUM}")


if __name__ == "__main__":
    main()
