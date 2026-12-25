#!/usr/bin/env python3
"""Independent checker for the Medicare story (Medicare by setting; commercial as a multiple of Medicare).

Written only from the rules now published as RULES.md ("Inputs", "Codes" and "The rules"). Does not read or
import anything under src/, out/, public/ or tests/. Run with:  python3 -I verify/verify.py  (from the story folder
or anywhere; paths are resolved from this file). Reads, read-only: the CMS files in raw/ (downloaded by
src/fetch.py), the FY2025 IPPS tables in verify/raw/ (downloaded by verify/fetch.py) and the frozen hospital files
in inputs/. Writes only verify/medicare_by_setting.csv, verify/commercial_vs_medicare.csv, verify/summary.md.
"""
import csv
import hashlib
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STORY = os.path.dirname(HERE)
RAW = os.path.join(STORY, "raw")
VRAW = os.path.join(HERE, "raw")

F_RVU = os.path.join(RAW, "rvu", "PPRRVU2026_Oct_nonQPP.csv")
F_GPCI = os.path.join(RAW, "rvu", "GPCI2026.csv")
F_CAP = os.path.join(RAW, "rvu", "OPPSCAP_Oct.csv")
F_ADDB = os.path.join(RAW, "oppsb", "508-compliant-version-2026_October_Web_Addendum_B.10.14.26.txt")
F_AA = os.path.join(RAW, "asc", "508-Version-Oct-2026-ASC-AA.csv")
F_BB = os.path.join(RAW, "asc", "508-Version-Oct-2026-ASC-BB.csv")
F_CLFS = os.path.join(RAW, "clfs", "PUF_CLFS_CY2026_Q4V1.csv")
F_T2 = os.path.join(RAW, "wage", "CMS-1833-F Tables 2.txt")
F_T3 = os.path.join(RAW, "wage", "CMS-1833-F Tables 3.txt")
# FY2025 Table 3 (correction notice), from the zip inside CMS's FY2025 tables zip: verify/fetch.py unpacks it to cn/
F_T3_25 = os.path.join(VRAW, "ipps25", "cn", "CMS-1808-CN Tables 3.txt")
F_PARTA = os.path.join(RAW, "deductible", "cms-2026-parts-a-b-premiums-deductibles.html")
INPUTS = os.path.join(STORY, "inputs")   # the hospital story's files, frozen 2026-12-25 (inputs/SOURCE.md)
F_SUMMARY = os.path.join(INPUTS, "hospital-prices-summary.csv")
F_HOSP = os.path.join(INPUTS, "hospitals.csv")
F_PROC = os.path.join(INPUTS, "procedures.csv")

MAC, LOC = "03102", "00"
CF_EXPECTED = 33.4009
CBSA = "38060"
GROUPS = {
    "imaging": ["70450", "72148", "74177", "76700", "77067"],
    "labs": ["80048", "80053", "80061", "85025"],
    "scopes": ["43239", "45378", "45380"],
    "surgery": ["47562", "49505", "29881", "66984"],
}
CODES = [c for g in GROUPS.values() for c in g]
GROUP_OF = {c: g for g, cs in GROUPS.items() for c in cs}
OPPS_PAID_SI = {"T", "J1", "S", "V", "Q3"}
PEDIATRIC_CCN = "033302"


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def money(s):
    s = (s or "").strip().replace("$", "").replace(",", "").replace('"', "")
    return float(s) if s not in ("", ".") else None


def fail(msg):
    sys.exit("FAIL: " + msg)


# ---------------------------------------------------------------- PFS
def load_rvu():
    rows = {}
    cf_seen = set()
    with open(F_RVU, newline="", encoding="latin-1") as f:
        r = list(csv.reader(f))
    hdr_i = next(i for i, row in enumerate(r) if row and row[0] == "HCPCS")
    hdr = r[hdr_i]
    if hdr[25] != "FACTOR" or hdr[29] != "AMOUNT":
        fail("unexpected PPRRVU layout")
    for row in r[hdr_i + 1:]:
        if not row or row[0] not in CODES:
            continue
        d = dict(code=row[0], mod=row[1], desc=row[2], status=row[3], work=float(row[5]),
                 pe_nf=float(row[6]), na_nf=row[7].strip(), pe_f=float(row[8]), na_f=row[9].strip(),
                 mp=float(row[10]), pctc=row[13], glob=row[14], cf=float(row[25]),
                 img_family=row[28], opps_pe_nf=float(row[29]), opps_pe_f=float(row[30]), opps_mp=float(row[31]))
        cf_seen.add(d["cf"])
        rows[(d["code"], d["mod"])] = d
    if cf_seen != {CF_EXPECTED}:
        fail(f"CF {cf_seen} != {CF_EXPECTED}")
    return rows


def load_gpci():
    with open(F_GPCI, newline="", encoding="latin-1") as f:
        for row in csv.reader(f):
            if len(row) >= 7 and row[0] == MAC and row[2] == LOC:
                return dict(name=row[3], pw=float(row[4]), pe=float(row[5]), mp=float(row[6]))
    fail("no GPCI row")


def pfs(d, g, cf, setting):
    pe = d["pe_nf"] if setting == "nf" else d["pe_f"]
    return (d["work"] * g["pw"] + pe * g["pe"] + d["mp"] * g["mp"]) * cf


def pfs_opps_cap_formula(d, g, cf):
    """RVU26D.pdf: OPPS Non-Facility Payment Amount = [(Work*GPCI)+(OPPS NF PE*PE GPCI)+(OPPS MP*MP GPCI)]*CF"""
    return (d["work"] * g["pw"] + d["opps_pe_nf"] * g["pe"] + d["opps_mp"] * g["mp"]) * cf


def load_cap():
    cap = {}
    with open(F_CAP, newline="", encoding="latin-1") as f:
        for row in csv.DictReader(f):
            if row["CARRIER"] == MAC and row["LOCALITY"] == LOC and row["HCPCS"] in CODES:
                cap[(row["HCPCS"], row["MOD"])] = (float(row["FACILITY PRICE"]), float(row["NON-FACILTY PRICE"]))
    return cap


# ---------------------------------------------------------------- OPPS / ASC / CLFS
def load_addb():
    out = {}
    with open(F_ADDB, newline="", encoding="latin-1") as f:
        for row in csv.reader(f, delimiter="\t"):
            if row and row[0] in CODES:
                out[row[0]] = dict(si=row[2].strip(), apc=row[3].strip(), rate=money(row[5]),
                                   nat_copay_raw=row[6].strip(), nat_copay=money(row[6]), min_copay=money(row[7]))
    return out


def load_asc(path, rate_col):
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.reader(f):
            if row and row[0] in CODES:
                out[row[0]] = dict(pi=row[4].strip(), rate=money(row[rate_col]))
    return out


def load_clfs():
    out = {}
    with open(F_CLFS, newline="", encoding="latin-1") as f:
        r = csv.reader(f)
        for row in r:
            if len(row) > 5 and row[1] in CODES and row[2] == "":
                out[row[1]] = dict(rate=float(row[5]), eff=row[3], ind=row[4])
    return out


def load_t2():
    out = {}
    with open(F_T2, newline="", encoding="latin-1") as f:
        for row in csv.reader(f, delimiter="\t"):
            if row and len(row[0]) == 6 and row[0][:2].isdigit():
                out[row[0]] = dict(wi_precap=row[4], wi=float(row[5]), lowwage=row[6], geo_cbsa=row[11], pay_cbsa=row[12])
    return out


def load_t3(path):
    with open(path, newline="", encoding="latin-1") as f:
        for row in csv.reader(f, delimiter="\t"):
            if row and row[0] == CBSA:
                return dict(name=row[1], wi=float(row[6]), rwi=float(row[8]), pre_floor=float(row[14]),
                            rural_floor_eligible=row[12])
    fail("no Table 3 row")


def load_names():
    """Plain-language procedure names from the hospital story's procedure list (inputs/procedures.csv)."""
    with open(F_PROC, newline="", encoding="utf-8") as f:
        names = {r["code"]: r["plain_name"] for r in csv.DictReader(f) if r["code_type"] == "CPT"}
    missing = [c for c in CODES if c not in names]
    if missing:
        fail(f"no plain name for {missing}")
    return names


def part_a_deductible():
    import re, html as H
    t = open(F_PARTA, encoding="utf-8", errors="replace").read()
    t = H.unescape(re.sub(r"<[^>]+>", " ", t))
    m = re.search(r"inpatient hospital deductible that beneficiaries pay if admitted to the hospital will be \$([\d,]+) in 2026", t)
    if not m:
        fail("deductible sentence not found")
    return float(m.group(1).replace(",", ""))


NOTES = """
## Where the rules (RULES.md) were ambiguous or differ from CMS documentation

1. **ASC wage index.** The rules: ASC uses `WI_CBSA` = FY2026 Table 3 for CBSA 38060, i.e. 1.0741 (that value is
   post-rural-floor). CMS pays ASCs on the IPPS *pre-floor, pre-reclassification* wage index (ASC payment policy
   since CY2008; CY2026 OPPS/ASC rule). This checker took that figure from Table 3's "Pre-Frontier and/or Pre-Rural
   Floor..." column: 0.9786. Both computed (`asc_amount_spec`, the rules taken literally, with 1.0741;
   `asc_amount_cms_wi` with 0.9786). The 5% cap on decreases does not bite (FY2025 pre-floor 1.0163 x 0.95 = 0.9655
   < 0.9786). Only the surgery ratios change (ASC is the cheapest setting there).
   **Neither is CMS's own figure.** CMS's CY2026 ASC wage index file (CMS-1834-FC, the wage index CMS pays ASCs with)
   gives CBSA 38060 **1.0117**, and Noridian's ASC fee schedule for Phoenix matches it to the cent; the main pipeline
   uses 1.0117. So 0.9786 is Table 3's pre-floor column, not CMS's ASC wage index, and the "pre-floor" ASC columns
   here (`*_cms_wi` in `medicare_by_setting.csv`) are this checker's reconstruction, not CMS's ASC rates.
2. **OPPS copay column.** Addendum B's "National Unadjusted Copayment" is "." for all 11 separately paid codes here;
   the populated column is "Minimum Unadjusted Copayment" (= 20% of the rate). Used the minimum when the national is
   ".", wage-adjusted with the same 60/40 formula, capped at $1,736. Cap never binds (largest 1,290.22, 47562).
3. **Patient share for labs.** Clinical lab tests on the CLFS carry no Part B coinsurance (SSA 1833(a)(1)(D) /
   1833(b)(3)); patient share is $0, not 20%. The 20% is kept only in `patient_20pct_if_applied`.
4. **77067 is a screening code** (a screening mammogram): no coinsurance and no deductible by law, so the 20% shown
   for it in Table 1 is not what a patient pays. Also, 77067 is imaging family 99 (not subject to the DRA OPPS cap).
5. **Imaging office cap.** None of the 5 imaging codes is listed in OPPSCAP_Oct.csv for 03102/00, so the cap does not
   bite. Independent check with RVU26D.pdf's formula (Work, "OPPS PE", "OPPS MP" columns): the OPPS-based amount is above
   the PFS TC/global for all four capped-family codes, consistent with the file. (The rules' "lesser of" reading matches.)
6. **340B remedy offset.** Addendum B header: "For the subset of providers to which the 340B remedy offset applies,
   adjusted OPPS payment rates can be calculated by applying the ratio 0.9951" (SI J1, Q3, S, T, V...). The rules ignore
   it. Applying it to every OPPS pair moves the overall median from the headline to the value printed above (about +0.5%).
   Which hospitals are exempt (enrolled after 1 Jan 2018) was not determined.
7. **Hospitals without a Table 2 wage index:** Abrazo Arizona Heart and Abrazo Cave Creek (ADHS ids, no CCN),
   Phoenix Children's 033302 (IPPS-excluded children's hospital) and Wickenburg 031300 (critical access hospital).
   Fallback used: CBSA 38060 Table 3 WI. Every Phoenix-CBSA hospital in Table 2 is 1.0741 anyway, so no number moves.
   **But Wickenburg is a CAH:** Medicare pays it ~101% of reasonable cost, not OPPS, so its "multiple" is against an
   OPPS proxy, not what Medicare pays it. Headline without it is printed above.
8. **Hospital WI = 1.0741 everywhere is Arizona's rural floor**, not Phoenix's own wage data (pre-floor 0.9786). Correct
   per CMS (OPPS uses the post-reclass, post-floor IPPS WI).
9. **"Median per system / per group / overall"** is not defined as median of pairs vs median of hospital (or code)
   medians. Headline numbers are medians of pairs; the alternatives are printed above. Python `statistics.median`
   (even n = mean of the two middle values).
10. **Table 1 ratio for scopes** uses the office (PFS non-facility global) as "cheapest available", since the PFS
    non-facility NA indicator is blank for 43239/45378/45380. Scopes are seldom done in an office, as the page says;
    `ratio_hospital_to_asc` is also given.
11. **Not in the rules, so ignored:** the Part B annual deductible, multiple-procedure discounting,
    OQR 2% reduction, Q3 composite packaging when imaging is billed with other services, and the QPP conversion factor.
"""


def med(xs):
    return statistics.median(xs) if xs else None


def f2(x):
    return "" if x is None else f"{x:.4f}"


# ---------------------------------------------------------------- main
def main():
    rvu = load_rvu()
    g = load_gpci()
    cf = CF_EXPECTED
    cap = load_cap()
    addb = load_addb()
    aa = load_asc(F_AA, 6)
    bb = load_asc(F_BB, 6)
    clfs = load_clfs()
    t2 = load_t2()
    t3 = load_t3(F_T3)
    t3_25 = load_t3(F_T3_25)
    ded = part_a_deductible()
    names = load_names()

    wi_opps_cbsa = t3["wi"]          # RULES.md: CBSA 38060 FY2026 Table 3 (post rural floor)
    wi_asc_spec = t3["wi"]           # RULES.md, literally: the same Table 3 value
    wi_asc_cms = t3["pre_floor"]     # Table 3 pre-floor WI, the checker's reading of CMS's ASC method (note 1: CMS's own ASC WI is 1.0117)
    # ASC 5% cap on decreases vs prior year (FY2025 pre-floor), check only
    asc_cap_floor = t3_25["pre_floor"] * 0.95
    asc_cap_bites = wi_asc_cms < asc_cap_floor

    def opps_adj(x, wi):
        return x * (0.60 * wi + 0.40)

    def asc_adj(x, wi):
        return x * (0.50 * wi + 0.50)

    checks = []
    # NA indicator assertion: NA <=> 090-day with nonfac PE == fac PE
    for c in CODES:
        d = rvu.get((c, ""))
        if d is None:
            fail(f"no PFS row for {c}")
        if d["na_nf"] == "NA":
            if not (d["glob"] == "090" and d["pe_nf"] == d["pe_f"]):
                fail(f"{c}: NA but not 090/nonfac=fac")
        elif d["glob"] == "090" and d["pe_nf"] == d["pe_f"] and d["status"] == "A":
            fail(f"{c}: 090 nonfac=fac but no NA")
    checks.append("NA indicator set exactly on the 090-day codes whose nonfac PE = fac PE (29881, 47562, 49505, 66984).")

    t1 = []
    for c in CODES:
        grp = GROUP_OF[c]
        d = rvu[(c, "")]
        b = addb.get(c, {})
        row = dict(code=c, group=grp, plain_name=names[c], pfs_status=d["status"], glob_days=d["glob"],
                   opps_si=b.get("si", ""), opps_apc=b.get("apc", ""))
        if grp == "labs":
            r = clfs[c]["rate"]
            row.update(clfs_rate=r, office_total=r, asc_total=r, hospital_total=r,
                       patient_office=0.0, patient_asc=0.0, patient_hospital=0.0,
                       patient_20pct_if_applied=0.2 * r, ratio_hospital_to_cheapest=1.0,
                       note="CLFS, same in every setting; Part B lab tests carry no coinsurance (SSA 1833(a)(1)(D)), so patient share is $0; 20% shown only for comparison")
            t1.append(row)
            continue

        nf_global = pfs(d, g, cf, "nf")
        f_global = pfs(d, g, cf, "f")
        row.update(pfs_nonfac_global=nf_global, pfs_fac_global=f_global, nonfac_na=d["na_nf"])
        cap_note = ""
        if grp == "imaging":
            tc = rvu[(c, "TC")]
            pc = rvu[(c, "26")]
            tc_nf = pfs(tc, g, cf, "nf")
            pc_f = pfs(pc, g, cf, "f")
            pc_nf = pfs(pc, g, cf, "nf")
            listed = cap.get((c, "")) or cap.get((c, "TC"))
            formula_tc = pfs_opps_cap_formula(tc, g, cf) if tc["img_family"] != "99" else None
            formula_gl = pfs_opps_cap_formula(d, g, cf) if d["img_family"] != "99" else None
            capped_tc = min(tc_nf, cap[(c, "TC")][1]) if (c, "TC") in cap else tc_nf
            capped_gl = min(nf_global, cap[(c, "")][1]) if (c, "") in cap else nf_global
            bit = (capped_tc < tc_nf) or (capped_gl < nf_global)
            # formula-based check (independent of OPPSCAP listing)
            bit_formula = (formula_tc is not None and formula_tc < tc_nf) or (formula_gl is not None and formula_gl < nf_global)
            cap_note = (f"OPPSCAP lists 03102/00: {'yes' if listed else 'no'}; cap bit: {'yes' if bit else 'no'}; "
                        f"RVU26D formula OPPS amt TC={f2(formula_tc)} global={f2(formula_gl)} (imaging family {tc['img_family']}) -> "
                        f"{'would bite' if bit_formula else 'would not bite'}")
            row.update(pfs_tc_nonfac=tc_nf, pfs_tc_nonfac_capped=capped_tc, pfs_26_fac=pc_f, pfs_26_nonfac=pc_nf,
                       pfs_nonfac_global_capped=capped_gl, opps_cap_listed=bool(listed), opps_cap_bit=bit,
                       opps_cap_formula_tc=formula_tc, opps_cap_formula_global=formula_gl, cap_note=cap_note)
            office = capped_gl
            prof_part = pc_f
        else:
            office = None if d["na_nf"] == "NA" else nf_global
            prof_part = f_global
        row.update(office_total=office, pfs_prof_part_fac=prof_part)

        # ASC
        asc_amt_spec = asc_amt_cms = None
        if grp in ("scopes", "surgery"):
            a = aa[c]
            asc_amt_spec = asc_adj(a["rate"], wi_asc_spec)
            asc_amt_cms = asc_adj(a["rate"], wi_asc_cms)
            row.update(asc_pi=a["pi"], asc_national_rate=a["rate"], wi_asc_spec=wi_asc_spec, wi_asc_cms=wi_asc_cms,
                       asc_amount_spec=asc_amt_spec, asc_amount_cms_wi=asc_amt_cms,
                       asc_total=asc_amt_spec + f_global, asc_total_cms_wi=asc_amt_cms + f_global,
                       patient_asc=0.2 * asc_amt_spec + 0.2 * f_global,
                       patient_asc_cms_wi=0.2 * asc_amt_cms + 0.2 * f_global)
        else:
            row.update(asc_total=None, patient_asc=None)
            if c in bb:
                row["asc_bb_note"] = f"BB {bb[c]['pi']} ${bb[c]['rate']} (only payable with a surgery; left blank)"

        # Hospital outpatient
        if b.get("si") in OPPS_PAID_SI:
            copay_nat = b["nat_copay"] if b["nat_copay"] is not None else b["min_copay"]
            opps_amt = opps_adj(b["rate"], wi_opps_cbsa)
            copay_adj = opps_adj(copay_nat, wi_opps_cbsa)
            copay_capped = min(copay_adj, ded)
            row.update(opps_national_rate=b["rate"], opps_nat_unadj_copay_raw=b["nat_copay_raw"],
                       opps_min_unadj_copay=b["min_copay"], opps_copay_national_used=copay_nat,
                       wi_opps=wi_opps_cbsa, opps_amount=opps_amt, opps_copay_wage_adj=copay_adj,
                       opps_copay_capped=copay_capped, opps_copay_cap_bit=copay_adj > ded,
                       hospital_total=opps_amt + prof_part,
                       patient_hospital=copay_capped + 0.2 * prof_part)
        elif b.get("si") == "A":  # 77067: paid under PFS
            tc_nf = row["pfs_tc_nonfac_capped"]
            row.update(hospital_total=tc_nf + row["pfs_26_fac"],
                       patient_hospital=0.2 * (tc_nf + row["pfs_26_fac"]),
                       note="OPPS SI A: hospital paid the PFS TC (non-facility); hospital = office (PFS). Screening mammography has no coinsurance by law; 20% shown per the rules")
        else:
            fail(f"{c}: unexpected SI {b.get('si')}")
        row["patient_office"] = None if office is None else 0.2 * office
        avail = [x for x in (row.get("office_total"), row.get("asc_total"), row.get("hospital_total")) if x is not None]
        row["cheapest_total"] = min(avail)
        row["ratio_hospital_to_cheapest"] = row["hospital_total"] / min(avail)
        if row.get("asc_total_cms_wi") is not None:
            avail2 = [x for x in (row.get("office_total"), row.get("asc_total_cms_wi"), row.get("hospital_total")) if x is not None]
            row["ratio_hospital_to_cheapest_cms_asc_wi"] = row["hospital_total"] / min(avail2)
            row["ratio_hospital_to_asc"] = row["hospital_total"] / row["asc_total"]
            row["ratio_hospital_to_asc_cms_wi"] = row["hospital_total"] / row["asc_total_cms_wi"]
        t1.append(row)

    cols = ["code", "group", "plain_name", "pfs_status", "glob_days", "nonfac_na", "opps_si", "opps_apc",
            "pfs_nonfac_global", "pfs_fac_global", "pfs_tc_nonfac", "pfs_tc_nonfac_capped", "pfs_26_fac", "pfs_26_nonfac",
            "pfs_nonfac_global_capped", "opps_cap_listed", "opps_cap_bit", "opps_cap_formula_tc", "opps_cap_formula_global",
            "pfs_prof_part_fac", "opps_national_rate", "opps_nat_unadj_copay_raw", "opps_min_unadj_copay",
            "opps_copay_national_used", "wi_opps", "opps_amount", "opps_copay_wage_adj", "opps_copay_capped", "opps_copay_cap_bit",
            "asc_pi", "asc_national_rate", "wi_asc_spec", "asc_amount_spec", "wi_asc_cms", "asc_amount_cms_wi",
            "clfs_rate", "office_total", "asc_total", "asc_total_cms_wi", "hospital_total", "cheapest_total",
            "patient_office", "patient_asc", "patient_asc_cms_wi", "patient_hospital", "patient_20pct_if_applied",
            "ratio_hospital_to_cheapest", "ratio_hospital_to_cheapest_cms_asc_wi", "ratio_hospital_to_asc", "ratio_hospital_to_asc_cms_wi", "cap_note", "asc_bb_note", "note"]
    with open(os.path.join(HERE, "medicare_by_setting.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in t1:
            w.writerow([f2(r[k]) if isinstance(r.get(k), float) else ("" if r.get(k) is None else r.get(k)) for k in cols])

    # ------------------------------------------------------------ Table 2
    T1 = {r["code"]: r for r in t1}
    hosp = {}
    with open(F_HOSP, newline="") as f:
        for r in csv.DictReader(f):
            hosp[r["name"]] = r
    pairs = []
    unmatched = set()
    with open(F_SUMMARY, newline="") as f:
        for r in csv.DictReader(f):
            if r["code_type"] != "CPT" or r["code"] not in CODES or not r["commercial_median"].strip():
                continue
            h = hosp.get(r["hospital"])
            if h is None:
                unmatched.add(r["hospital"])
                continue
            pairs.append((r, h))
    if unmatched:
        fail(f"unmatched hospitals: {sorted(unmatched)}")

    def wi_for(ccn):
        if ccn in t2:
            return t2[ccn]["wi"], "FY2026 IPPS Table 2 (CMS-1833-F), 'FY 2026 Wage Index With Cap'"
        return wi_opps_cbsa, "not in Table 2 -> CBSA 38060 FY2026 Table 3 wage index (fallback)"

    t2rows = []
    for r, h in pairs:
        c = r["code"]
        ccn = h["ccn"]
        grp = GROUP_OF[c]
        wi, src = wi_for(ccn)
        b = addb[c]
        if grp == "labs":
            mc = clfs[c]["rate"]
            basis = "CLFS 2026 Q4"
        elif b["si"] == "A":
            mc = T1[c]["pfs_tc_nonfac_capped"]
            basis = "PFS TC non-facility, AZ 03102/00"
        else:
            mc = opps_adj(b["rate"], wi)
            basis = f"OPPS SI {b['si']} APC {b['apc']} x (0.6*WI+0.4)"
        cm = float(r["commercial_median"])
        flags = []
        if ccn == PEDIATRIC_CCN:
            flags.append("pediatric")
        t2rows.append(dict(ccn=ccn, hospital=r["hospital"], system=r["system"], code=c, group=grp,
                           commercial_median=cm, wi_used=wi if grp not in ("labs",) and b["si"] != "A" else None,
                           wi_source=src if grp not in ("labs",) and b["si"] != "A" else "n/a",
                           medicare_basis=basis, medicare_facility=mc, multiple=cm / mc,
                           multiple_with_340b_offset=(cm / (mc * 0.9951)) if b["si"] in OPPS_PAID_SI else cm / mc,
                           excluded="pediatric" if flags else "",
                           hospital_note=("critical access hospital (CCN 13xx): Medicare pays it at cost, not OPPS" if ccn[2:4] == "13" else
                                          ("no CCN (ADHS id); WI fallback" if not ccn[:2].isdigit() else ""))))
    t2rows.sort(key=lambda x: (x["hospital"], CODES.index(x["code"])))
    c2 = ["ccn", "hospital", "system", "code", "group", "commercial_median", "wi_used", "wi_source", "medicare_basis",
          "medicare_facility", "multiple", "multiple_with_340b_offset", "excluded", "hospital_note"]
    with open(os.path.join(HERE, "commercial_vs_medicare.csv"), "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(c2)
        for r in t2rows:
            w.writerow([f2(r[k]) if isinstance(r.get(k), float) else ("" if r.get(k) is None else r[k]) for k in c2])

    inc = [r for r in t2rows if not r["excluded"]]
    ped = [r for r in t2rows if r["excluded"]]

    def by(key, rows):
        out = {}
        for r in rows:
            out.setdefault(r[key], []).append(r["multiple"])
        return out

    overall = med([r["multiple"] for r in inc])
    overall_340b = med([r["multiple_with_340b_offset"] for r in inc])
    per_group = {k: med(v) for k, v in by("group", inc).items()}
    per_code = {k: med(v) for k, v in by("code", inc).items()}
    per_hosp = {k: (med(v), len(v)) for k, v in by("hospital", inc).items()}
    per_sys = {k: (med(v), len(v)) for k, v in by("system", inc).items()}
    below1 = [r for r in inc if r["multiple"] < 1.0]
    no_wick = [r["multiple"] for r in inc if r["ccn"] != "031300"]

    # ------------------------------------------------------------ summary.md
    L = []
    p = L.append
    p("# Independent check — Medicare by setting, commercial ÷ Medicare\n")
    p("Built only from the rules in RULES.md ('Inputs', 'Codes', 'The rules'); none of the main pipeline's code read "
      "(`src/`, `out/`, `public/`, `tests/`). After `python3 -I src/fetch.py` and `python3 -I verify/fetch.py`: "
      "`python3 -I verify/verify.py`.\n")
    p("## Headline (Table 2, Phoenix Children's excluded)\n")
    p(f"- Pairs: {len(inc)} included (+{len(ped)} pediatric excluded) across {len(per_hosp)} hospitals")
    p(f"- **Median multiple overall: {overall:.4f}×** (with the 0.9951 340B-remedy offset on OPPS rates: {overall_340b:.4f}×; "
      f"without Wickenburg CAH: {med(no_wick):.4f}×)")
    p(f"- Pairs below 1.0×: **{len(below1)}** of {len(inc)}")
    for r in sorted(below1, key=lambda x: x["multiple"]):
        p(f"  - {r['hospital']} {r['code']}: {r['commercial_median']:.2f} / {r['medicare_facility']:.4f} = {r['multiple']:.4f}×")
    p("\n### Median multiple per group\n")
    for k in GROUPS:
        p(f"- {k}: {per_group[k]:.4f}×")
    p("\n### Median multiple per code\n")
    p("| code | group | n | median | Medicare facility (WI 1.0741 / CLFS / PFS TC) |\n|---|---|---|---|---|")
    bc = by("code", inc)
    for c in CODES:
        mc = next(r["medicare_facility"] for r in inc if r["code"] == c)
        p(f"| {c} | {GROUP_OF[c]} | {len(bc[c])} | {per_code[c]:.4f} | {mc:.4f} |")
    p("\n### Hospitals by median multiple (high → low)\n")
    p("| hospital | n | median |\n|---|---|---|")
    for k, (m, n) in sorted(per_hosp.items(), key=lambda x: -x[1][0]):
        p(f"| {k} | {n} | {m:.4f} |")
    pm = med([r["multiple"] for r in ped])
    p(f"\nExcluded: Phoenix Children's Hospital (033302), n={len(ped)}, median {pm:.4f}× (not in any headline).\n")
    p("### Per system\n")
    hs = {}
    for r in inc:
        hs.setdefault(r["system"], set()).add(r["hospital"])
    p("| system | hospitals | pairs | median of pairs | median of hospital medians |\n|---|---|---|---|---|")
    for k, (m, n) in sorted(per_sys.items(), key=lambda x: -x[1][0]):
        mh = med([per_hosp[h][0] for h in hs[k]])
        p(f"| {k} | {len(hs[k])} | {n} | {m:.4f} | {mh:.4f} |")
    p("\nAlternative group medians (median of the group's per-code medians): " +
      ", ".join(f"{gname} {med([per_code[c] for c in GROUPS[gname]]):.4f}×" for gname in GROUPS))
    p(f"Alternative overall (median of hospital medians): {med([v[0] for v in per_hosp.values()]):.4f}×\n")

    p("\n## Table 1 — Medicare in Phoenix by setting (WI = CBSA 38060)\n")
    p(f"Totals = facility/office payment + doctor (PFS). ASC shown with the rules' WI (Table 3, {wi_asc_spec}) and with "
      f"Table 3's pre-floor WI ({wi_asc_cms}); CMS's own CY2026 ASC wage index for Phoenix is 1.0117 (note 1).\n")
    p("| code | office | ASC (rules' WI) | ASC (pre-floor WI) | hospital | ratio hosp÷cheapest (rules' / pre-floor ASC WI) | patient office | patient ASC (rules' / pre-floor) | patient hospital |\n|---|---|---|---|---|---|---|---|---|")

    def d0(x):
        return "—" if x is None else f"{x:.2f}"
    for r in t1:
        if r["group"] == "labs":
            p(f"| {r['code']} | {r['clfs_rate']:.2f} (CLFS, all settings) | | | | 1.00 | $0 (no lab coinsurance; 20% would be {r['patient_20pct_if_applied']:.2f}) | | |")
            continue
        p(f"| {r['code']} | {d0(r.get('office_total'))} | {d0(r.get('asc_total'))} | {d0(r.get('asc_total_cms_wi'))} | {d0(r['hospital_total'])} | "
          f"{r['ratio_hospital_to_cheapest']:.4f} / {r.get('ratio_hospital_to_cheapest_cms_asc_wi', r['ratio_hospital_to_cheapest']):.4f} | "
          f"{d0(r.get('patient_office'))} | {d0(r.get('patient_asc'))} / {d0(r.get('patient_asc_cms_wi'))} | {d0(r['patient_hospital'])} |")
    p("\nComponents (full precision) are in `medicare_by_setting.csv`.\n")
    p("Imaging cap: " + "; ".join(f"{r['code']}: {r['cap_note']}" for r in t1 if r.get("cap_note")) + "\n")
    p(f"Copay cap: Part A deductible ${ded:,.0f}; bit for: {[r['code'] for r in t1 if r.get('opps_copay_cap_bit')] or 'none'} "
      f"(largest wage-adjusted copay {max(r.get('opps_copay_wage_adj') or 0 for r in t1):.2f}).\n")

    p("## Inputs used\n")
    p(f"- CF {cf} (PPRRVU2026_Oct_nonQPP.csv CONV FACTOR column, asserted on all 16 codes' rows)")
    p(f"- AZ GPCIs (GPCI2026.csv, MAC 03102 loc 00 '{g['name']}'): work {g['pw']}, PE {g['pe']}, MP {g['mp']}")
    p(f"- OPPS / metro WI: CBSA 38060 FY2026 IPPS Table 3 'Wage Index' = {t3['wi']} (Reclassified WI {t3['rwi']}; rural-floor eligible '{t3['rural_floor_eligible']}')")
    p(f"- ASC WI, pre-floor (the checker's reading of CMS's ASC method; CMS's own CY2026 ASC wage index file says 1.0117, note 1): "
      f"Table 3 'Pre-Frontier/Pre-Rural Floor/Pre-Imputed Floor Wage Index' = {t3['pre_floor']}; "
      f"FY2025 (CMS-1808 CN Table 3) pre-floor {t3_25['pre_floor']} → 5% cap floor {asc_cap_floor:.4f}; cap bites: {asc_cap_bites}")
    wis = sorted({t2[h['ccn']]['wi'] for _, h in pairs if h['ccn'] in t2})
    p(f"- Hospital WIs (FY2026 Table 2, 'FY 2026 Wage Index With Cap'): distinct values among published hospitals {wis}")
    for name, h in sorted({(r['hospital'], h['ccn']) for r, h in pairs}):
        if h not in t2:
            p(f"  - {name} ({h}): not in Table 2 → CBSA fallback {wi_opps_cbsa}")
    p(f"- 2026 Part A inpatient deductible ${ded:,.0f} (CMS fact sheet '2026 Medicare Parts A & B Premiums and Deductibles')")
    p("- CLFS 2026 Q4 (PUF_CLFS_CY2026_Q4V1.csv): " + ", ".join(f"{c} ${clfs[c]['rate']:.2f} (eff {clfs[c]['eff']})" for c in GROUPS["labs"]))
    p("- OPPS Addendum B Oct 2026: " + ", ".join(f"{c} {addb[c]['si']} {('$%.2f' % addb[c]['rate']) if addb[c]['rate'] else ''}" for c in CODES))
    p("- ASC AA Oct 2026: " + ", ".join(f"{c} {aa[c]['pi']} ${aa[c]['rate']:.2f}" for c in GROUPS['scopes'] + GROUPS['surgery']))
    p("\n## Files and sources\n")
    p("| file | sha256 (first 16 hex digits) | source |\n|---|---|---|")
    srcs = [
        (F_RVU, "https://www.cms.gov/files/zip/rvu26d-updated-08-26-2026.zip (downloaded by src/fetch.py)"),
        (F_GPCI, "same zip"), (F_CAP, "same zip"),
        (F_ADDB, "https://www.cms.gov/files/zip/October-2026-OPPS-Addendum-B.zip (downloaded by src/fetch.py)"),
        (F_AA, "https://www.cms.gov/files/zip/october-2026-asc-approved-hcpcs-code-payment-rates.zip (downloaded by src/fetch.py)"),
        (os.path.join(RAW, "clfs", "26clabq4.zip"), "https://www.cms.gov/files/zip/26clabq4.zip (downloaded by src/fetch.py)"),
        (os.path.join(RAW, "wage", "fy2026-ipps-fr-tables-2-3-4a-4b.zip"), "https://www.cms.gov/files/zip/fy2026-ipps-fr-tables-2-3-4a-4b.zip (downloaded by src/fetch.py; no FY2026 correction-notice tables posted as of 2026-12-25)"),
        (os.path.join(VRAW, "ipps25", "fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip"), "https://www.cms.gov/files/zip/fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip (downloaded by verify/fetch.py; for the ASC 5% cap check only)"),
        (F_PARTA, "https://www.cms.gov/newsroom/fact-sheets/2026-medicare-parts-b-premiums-deductibles (downloaded by src/fetch.py)"),
        (F_SUMMARY, "hospital page summary, frozen 2026-12-25 (inputs/SOURCE.md)"),
        (F_HOSP, "hospital story, frozen 2026-12-25 (inputs/SOURCE.md)"),
    ]
    for path, src in srcs:
        p(f"| {os.path.relpath(path, STORY)} | {sha(path)[:16]}… | {src} |")
    p("\n## Checks\n")
    for c in checks:
        p(f"- {c}")
    p(NOTES)
    with open(os.path.join(HERE, "summary.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
