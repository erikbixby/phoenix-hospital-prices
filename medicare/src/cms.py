"""Parsers for the CMS files under raw/ and the payment formulas, shared by rates.py and multiples.py.

Every parser reads data only (csv / tab text / html text); nothing in raw/ is executed. Each one asserts the
header it expects, so a CMS layout change fails loudly instead of shifting columns.
"""
import csv
import datetime
import html
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.path.join(ROOT, "raw")
INPUTS = os.path.join(ROOT, "inputs")   # the hospital story's files, frozen 2026-12-25 (inputs/SOURCE.md)

P = {
    "pfs": os.path.join(RAW, "rvu", "PPRRVU2026_Oct_nonQPP.csv"),
    "gpci": os.path.join(RAW, "rvu", "GPCI2026.csv"),
    "oppscap": os.path.join(RAW, "rvu", "OPPSCAP_Oct.csv"),
    "addb": os.path.join(RAW, "oppsb", "508-compliant-version-2026_October_Web_Addendum_B.10.14.26.txt"),
    "asc_aa": os.path.join(RAW, "asc", "508-Version-Oct-2026-ASC-AA.csv"),
    "clfs": os.path.join(RAW, "clfs", "PUF_CLFS_CY2026_Q4V1.csv"),
    "table2": os.path.join(RAW, "wage", "CMS-1833-F Tables 2.txt"),
    "table3": os.path.join(RAW, "wage", "CMS-1833-F Tables 3.txt"),
    "opps_impact": os.path.join(RAW, "wage", "2026 NFRM OPPS Hospital Impact File.12.15.25.csv"),
    "asc_wi": os.path.join(RAW, "wage", "2026 NFRM ASC Wage Index.csv"),
    "deductible": os.path.join(RAW, "deductible", "cms-2026-parts-a-b-premiums-deductibles.html"),
    "summary": os.path.join(INPUTS, "hospital-prices-summary.csv"),
    "hospitals": os.path.join(INPUTS, "hospitals.csv"),
    "procedures": os.path.join(INPUTS, "procedures.csv"),
}

# Constants from the rules (RULES.md): Arizona PFS locality, the Phoenix CBSA, the conversion factor to assert
# against the file.
AZ_MAC, AZ_LOC = "03102", "00"
PHX_CBSA = "38060"
CF_EXPECTED = 33.4009

GROUPS = {
    "imaging": ["70450", "72148", "74177", "76700", "77067"],
    "labs": ["80048", "80053", "80061", "85025"],
    "scopes": ["43239", "45378", "45380"],
    "surgery": ["47562", "49505", "29881", "66984"],
}
CODES = [c for g in GROUPS.values() for c in g]
GROUP_OF = {c: g for g, cs in GROUPS.items() for c in cs}

# OPPS status indicators paid separately under OPPS (RULES.md: T, J1, S, V, and Q3 when billed alone).
OPPS_PAID_SI = {"T", "J1", "S", "V", "Q3"}


def money(s):
    """'$1,234.56' / '"$1,234.56 "' / '00008.46' -> float; '' or '.' -> None."""
    s = (s or "").strip().strip('"').strip()
    if s in ("", "."):
        return None
    return float(s.replace("$", "").replace(",", ""))


# ---------------------------------------------------------------- formulas
def pfs_amount(work, pe, mp, gpci, cf):
    """[(work RVU x work GPCI) + (PE RVU x PE GPCI) + (MP RVU x MP GPCI)] x CF  (RVU26D.pdf). Full precision."""
    gw, gpe, gmp = gpci
    return (work * gw + pe * gpe + mp * gmp) * cf


def opps_adjust(amount, wi):
    """OPPS wage adjustment: 60% labor-related share. amount x (0.60 x WI + 0.40)."""
    return amount * (0.60 * wi + 0.40)


def asc_adjust(amount, wi):
    """ASC wage adjustment: 50% labor-related share. amount x (0.50 x WI + 0.50)."""
    return amount * (0.50 * wi + 0.50)


def imaging_office(pfs_nonfac, cap_nonfac):
    """Office (non-facility) imaging payment after the DRA OPPS cap: the lesser of the PFS amount and the
    OPPSCAP file's amount for the locality, when the file lists the code; otherwise the PFS amount."""
    return pfs_nonfac if cap_nonfac is None else min(pfs_nonfac, cap_nonfac)


def capped_copay(copay, deductible):
    """An OPPS copay for one service can't exceed the year's Part A inpatient deductible."""
    return min(copay, deductible)


# ---------------------------------------------------------------- parsers
def file_dates():
    """Dates the CMS files carry in their own headers or names (the page's byline quotes them)."""
    rvu = open(P["pfs"], encoding="latin-1").read(2000)
    m = re.search(r"RELEASED (\d\d)/(\d\d)/(\d{4})", rvu)
    d_rvu = datetime.date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    m = re.search(r"Addendum_B\.(\d\d)\.(\d\d)\.(\d\d)", os.path.basename(P["addb"]))
    d_addb = datetime.date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
    asc_x = sorted(f for f in os.listdir(os.path.join(RAW, "asc")) if f.endswith(".xlsx"))
    assert len(asc_x) == 1, f"expected exactly one ASC addenda .xlsx in raw/asc/, found {asc_x}"
    m = re.search(r"(\d\d)\.(\d\d)\.(\d\d)\.xlsx$", asc_x[0])
    d_asc = datetime.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return {"PFS RVU26D released": d_rvu, "OPPS Addendum B": d_addb, "ASC addenda": d_asc}


def load_pfs(path=None):
    """RVU file -> {(hcpcs, mod): dict}. Asserts the column layout of the Oct 2026 nonQPP csv."""
    rows = list(csv.reader(open(path or P["pfs"], newline="", encoding="latin-1")))
    hdr = rows[9]
    assert hdr[:4] == ["HCPCS", "MOD", "DESCRIPTION", "CODE"], hdr[:4]
    assert rows[8][5] == "WORK" and rows[8][6] == "NON-FAC" and rows[8][8] == "FACILITY" and rows[8][10] == "MP", rows[8]
    assert rows[8][7] == "NA" and rows[8][9] == "NA" and hdr[7] == "INDICATOR", (rows[8][7], hdr[7])
    assert rows[8][25] == "CONV" and hdr[25] == "FACTOR", (rows[8][25], hdr[25])
    assert rows[7][29] == "FOR OPPS" and rows[5][29] == "NON-FACILITY" and rows[5][30] == "FACILITY", rows[5][29:31]
    assert rows[6][31] == "MP USED", rows[6][31]
    out = {}
    for r in rows[10:]:
        if not r or not r[0]:
            continue
        f = lambda i: float(r[i]) if r[i] else 0.0
        out[(r[0], r[1])] = {
            "desc": r[2], "status": r[3], "work": f(5), "pe_nf": f(6), "nf_na": r[7].strip(), "pe_f": f(8),
            "f_na": r[9].strip(), "mp": f(10), "pctc": r[13], "glob": r[14], "cf": f(25),
            "opps_pe_nf": f(29), "opps_pe_f": f(30), "opps_mp": f(31),
        }
    return out


def load_gpci(path=None, mac=AZ_MAC, loc=AZ_LOC):
    rows = list(csv.reader(open(path or P["gpci"], newline="", encoding="latin-1")))
    hdr = rows[2]
    assert hdr[0].startswith("Medicare Administrative Contractor") and "PW GPCI" in hdr[4] and "PE GPCI" in hdr[5] \
        and "MP GPCI" in hdr[6], hdr
    hits = [r for r in rows[3:] if r and r[0] == mac and r[2] == loc]
    assert len(hits) == 1, hits
    r = hits[0]
    return (float(r[4]), float(r[5]), float(r[6])), r[3].strip()


def load_oppscap(path=None, mac=AZ_MAC, loc=AZ_LOC):
    """OPPSCAP file -> {(hcpcs, mod): (facility_price, nonfacility_price)} for one locality."""
    rows = list(csv.reader(open(path or P["oppscap"], newline="", encoding="latin-1")))
    assert rows[0][:5] == ["HCPCS", "MOD", "PROCSTAT", "CARRIER", "LOCALITY"], rows[0]
    assert rows[0][5] == "FACILITY PRICE" and rows[0][6].startswith("NON-FACI"), rows[0]
    return {(r[0], r[1]): (float(r[5]), float(r[6])) for r in rows[1:] if r and r[3] == mac and r[4] == loc}


def load_addb(path=None):
    """Addendum B (tab-separated) -> {hcpcs: {si, apc, rate, nat_copay, min_copay}}."""
    lines = open(path or P["addb"], encoding="latin-1").read().splitlines()
    hi = next(i for i, l in enumerate(lines) if l.startswith("HCPCS Code\t"))
    hdr = [h.strip() for h in lines[hi].split("\t")]
    assert hdr[:8] == ["HCPCS Code", "Short Descriptor", "SI", "APC", "Relative Weight", "Payment Rate",
                       "National Unadjusted Copayment", "Minimum Unadjusted Copayment"], hdr[:8]
    out = {}
    for l in lines[hi + 1:]:
        c = next(csv.reader([l], delimiter="\t"))
        if not c or not c[0].strip():
            continue
        out[c[0].strip()] = {"desc": c[1], "si": c[2].strip(), "apc": c[3].strip(), "rate": money(c[5]),
                             "nat_copay": money(c[6]), "min_copay": money(c[7])}
    return out


def load_asc_aa(path=None):
    rows = list(csv.reader(open(path or P["asc_aa"], newline="", encoding="utf-8-sig")))
    hi = next(i for i, r in enumerate(rows) if r and r[0] == "HCPCS Code")
    hdr = [h.strip() for h in rows[hi]]
    assert "Payment Indicator" in hdr[4] and "Payment Rate" in hdr[6], hdr
    return {r[0].strip(): {"desc": r[2], "pi": r[4].strip(), "rate": money(r[6])} for r in rows[hi + 1:] if r and r[0]}


def load_clfs(path=None):
    """CLFS PUF -> {hcpcs: rate} for the no-modifier rows. Duplicate rows must agree."""
    rows = list(csv.reader(open(path or P["clfs"], newline="", encoding="latin-1")))
    hi = next(i for i, r in enumerate(rows) if r[:6] == ["YEAR", "HCPCS", "MOD", "EFF_DATE", "INDICATOR", "RATE"])
    out = {}
    for r in rows[hi + 1:]:
        if len(r) < 6 or r[2]:
            continue
        v = float(r[5])
        assert out.get(r[1], v) == v, (r[1], out[r[1]], v)
        out[r[1]] = v
    return out


def load_table3(path=None):
    """IPPS FY2026 Table 3 -> {cbsa: {wi, prefloor_wi, name}}."""
    rows = list(csv.reader(open(path or P["table3"], encoding="latin-1"), delimiter="\t"))
    hdr = rows[1]
    assert hdr[0] == "CBSA" and hdr[6] == "Wage Index" and "Pre-Rural Floor" in hdr[14], (hdr[0], hdr[6], hdr[14])
    return {r[0]: {"name": r[1], "wi": float(r[6]), "prefloor_wi": float(r[14]) if r[14] else None}
            for r in rows[2:] if r and r[0] and r[6].strip()}


def load_table2(path=None):
    """IPPS FY2026 Table 2 -> {ccn: {wi (FY2026 wage index with cap), geo_cbsa}}."""
    rows = list(csv.reader(open(path or P["table2"], encoding="latin-1"), delimiter="\t"))
    hdr = rows[1]
    assert hdr[0].endswith("CCN") and "FY 2026 Wage Index With Cap" in hdr[5] and hdr[11] == "Geographic CBSA", hdr[:12]
    return {r[0]: {"wi": float(r[5]), "geo_cbsa": r[11]} for r in rows[2:] if r and r[0] and r[5]}


def load_opps_impact(path=None):
    """CY2026 OPPS final-rule impact file -> {ccn: post-reclassification wage index OPPS applies}."""
    rows = list(csv.DictReader(open(path or P["opps_impact"], newline="", encoding="latin-1")))
    assert "Post Reclassification Wage Index" in rows[0] and "Provider Number" in rows[0], list(rows[0])
    return {r["Provider Number"]: {"wi": float(r["Post Reclassification Wage Index"]), "cbsa": r["CBSA Code"],
                                   "name": r["Provider Name"]} for r in rows}


def load_asc_wi(path=None):
    """CY2026 ASC wage index by CBSA (CMS-1834-FC file) -> {cbsa: wi}."""
    rows = list(csv.DictReader(open(path or P["asc_wi"], newline="", encoding="latin-1")))
    rows = [{k.lstrip("\ufeff\xef\xbb\xbf"): v for k, v in r.items()} for r in rows]
    assert list(rows[0])[:3] == ["CBSA", "CBSA Name", "WI26"], list(rows[0])
    return {r["CBSA"]: float(r["WI26"]) for r in rows}


def load_deductible(path=None):
    """The 2026 Part A inpatient deductible, read from CMS's fact sheet text."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", open(path or P["deductible"], encoding="utf-8").read()))
    m = re.findall(r"inpatient hospital deductible that beneficiaries pay if admitted to the hospital will be "
                   r"\$([\d,]+) in 2026", text)
    assert len(set(m)) == 1, m
    return float(m[0].replace(",", ""))


def load_procedures(path=None):
    rows = list(csv.DictReader(open(path or P["procedures"], newline="", encoding="utf-8")))
    names = {r["code"]: r["plain_name"] for r in rows if r["code_type"] == "CPT"}
    missing = [c for c in CODES if c not in names]
    assert not missing, missing
    return {c: names[c] for c in CODES}
