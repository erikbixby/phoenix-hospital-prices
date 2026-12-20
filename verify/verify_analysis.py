"""Independent check of the analysis layer.

Written from the stated rules only (the docstring of analysis/first_look.py plus the method details below); the
code of first_look.py was not read or imported. Recomputes:
  - analysis/hospital_procedure_summary.csv  (com_median, cash, gross per hospital x code)
  - analysis/implausible.csv                 (gross_bad / neg_bad_a / neg_bad_b / placeholder counts)
  - analysis/mayo_planmix.csv                (all columns)
compares them with the committed files, runs named spot assertions on real rows, and exits non-zero on any
mismatch or failed assertion.

Method details beyond the first_look.py docstring:
  - plan_kind and payer_family come from payers_crosswalk.csv, joined on (payer_name, plan_name), first row per
    pair; prices.csv's own payer_family column is ignored. Abrazo Surprise rows are dropped entirely.
  - commercial median per (hospital, code): for each commercial payer+plan pair, the median of its usable dollar
    rows, then the median across pairs. Usable = negotiated_dollar > 1, payer set, not per diem, not implausible
    (rule a or b).
  - cash and gross per (hospital, code): median of values > 0 on lines not flagged by rule a.
  - Mayo plan mix: per code, Mayo's commercial pairs, how many have payer_family "Other commercial (TPA /
    out-of-state)", and the median with and without them.

Run from the repo root:  python3 -I verify/verify_analysis.py
Deterministic, no network, reads only out/prices.csv, payers_crosswalk.csv, procedures.csv and the three outputs.
"""
import math
import os
import sys
import time

import numpy as np
import pandas as pd

T0 = time.time()
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOL = 0.005
SURPRISE = "Abrazo Surprise Hospital"
TPA = "Other commercial (TPA / out-of-state)"
FAILS = []


def fail(msg):
    FAILS.append(msg)


# ---------------------------------------------------------------- load
p = pd.read_csv(os.path.join(B, "out/prices.csv"), dtype=str, keep_default_na=False)
xw = pd.read_csv(os.path.join(B, "payers_crosswalk.csv"), dtype=str, keep_default_na=False)
procs = pd.read_csv(os.path.join(B, "procedures.csv"), dtype=str, keep_default_na=False)
N_RAW = len(p)

p = p.drop(columns=["payer_family"])
xw1 = xw.drop_duplicates(["payer_name", "plan_name"], keep="first")[
    ["payer_name", "plan_name", "plan_kind", "payer_family"]]
p = p.merge(xw1, how="left", on=["payer_name", "plan_name"], validate="many_to_one")
assert len(p) == N_RAW
p["row_id"] = np.arange(len(p))

for c in ("setting", "billing_class", "methodology"):
    p[c + "_n"] = p[c].str.strip().str.lower()
for c in ("negotiated_dollar", "gross_charge", "discounted_cash"):
    p[c + "_v"] = pd.to_numeric(p[c].replace("", np.nan), errors="raise")

proc_setting = dict(zip(procs["code"], procs["setting"].str.lower()))
proc_name = dict(zip(procs["code"], procs["plain_name"]))


def short_name(h):
    """Shortened hospital name as used in the summary's `h` column."""
    s = h.replace("Dignity Health - ", "").replace("HonorHealth ", "HH ")
    s = s.replace("Medical Center", "MC")
    return s


# ---------------------------------------------------------------- filter
def keep_row(df):
    m = df["hospital"] != SURPRISE
    m &= df["billing_class_n"].isin(["facility", ""])
    m &= df["modifiers"].str.strip() == ""
    m &= df["code"].isin(proc_setting.keys())
    is_op = df["code"].map(proc_setting) == "outpatient"
    m &= ~(is_op & (df["setting_n"] == "inpatient"))
    return m


f = p[keep_row(p)].copy()

# a "line" = one posted charge line: same hospital/code/description/setting/class/modifiers and the same
# gross + cash. In JSON and wide CSV files this is exactly one source line (payers hang off it); in tall CSV
# files it regroups the per-payer rows of that line.
LINE_KEY = ["hospital", "code_type", "code", "description_in_file", "setting", "billing_class", "modifiers",
            "gross_charge", "discounted_cash"]
f["line_id"] = f.groupby(LINE_KEY, sort=False, dropna=False).ngroup()

neg = f["negotiated_dollar_v"]
has_payer = f["payer_name"].str.strip() != ""
f["per_diem"] = f["methodology_n"] == "per diem"
f["placeholder"] = has_payer & neg.notna() & (neg <= 1.0)
f["is_com"] = f["plan_kind"] == "commercial"


def med(s):
    s = s.dropna()
    return float(s.median()) if len(s) else np.nan


# ---- rule a: peer gross = median across hospitals of each hospital's median gross (gross > 0)
# GROSS_UNIT: what one gross/cash observation is. The stated rules don't say, so each reading is selectable.
#   'loc'  = one value per source line (source_file + locator without the payer part)  <- default; matches
#   'row'  = every price row (a JSON line with 30 payers counts 30 times); also matches all 610 rows
#   'line' = one value per LINE_KEY group (identical tall-CSV lines collapse); 8 HonorHealth 85025 mismatches
GROSS_UNIT = os.environ.get("GROSS_UNIT", "loc")
f["loc_id"] = f["source_file"] + "|" + f["source_locator"].str.replace(r";payer_plan:.*", "", regex=True) \
    .str.replace(r"\.payers_information\[\d+\]", "", regex=True)


def gross_values(df, col):
    d = df[df[col] > 0]
    if GROSS_UNIT == "line":
        d = d.drop_duplicates("line_id")
    elif GROSS_UNIT == "loc":
        d = d.drop_duplicates("loc_id")
    return d


gv = gross_values(f, "gross_charge_v")
hosp_med_gross = gv.groupby(["hospital", "code"])["gross_charge_v"].median()
peer_gross = hosp_med_gross.groupby(level="code").median()
f["peer_gross"] = f["code"].map(peer_gross)

# RULE_A_LINE: which rows are "the same line" for the 3x contract test. 'key' = LINE_KEY group
# (default), 'loc' = same source line. Both give identical flags on this data (rule a only fires on JSON files).
RULE_A_LINE = {"key": "line_id", "loc": "loc_id"}[os.environ.get("RULE_A_LINE", "key")]
line_max_neg = f.groupby(RULE_A_LINE)["negotiated_dollar_v"].max()
f["line_max_neg"] = f[RULE_A_LINE].map(line_max_neg)
g = f["gross_charge_v"]
f["gross_bad"] = (g > 0) & (g < 0.05 * f["peer_gross"]) & (f["line_max_neg"] > 3 * g)
f["neg_bad_a"] = f["gross_bad"] & neg.notna() & (neg <= g) & ~f["placeholder"]

# ---- commercial medians
def usable_mask(df, use_b):
    m = df["negotiated_dollar_v"] > 1.0
    m &= df["payer_name"].str.strip() != ""
    m &= ~df["per_diem"]
    m &= ~df["neg_bad_a"]
    if use_b:
        m &= ~df["neg_bad_b"]
    return m


def com_medians(df, mask, by):
    d = df[mask & df["is_com"]]
    pair = d.groupby(by + ["payer_name", "plan_name"])["negotiated_dollar_v"].median()
    return pair, pair.groupby(level=list(range(len(by)))).median()


_, hosp_com_a = com_medians(f, usable_mask(f, use_b=False), ["hospital", "code"])
peer_com = hosp_com_a.groupby(level="code").median()
f["peer_com"] = f["code"].map(peer_com)
f["neg_bad_b"] = neg.notna() & (neg < 0.05 * f["peer_com"]) & ~f["placeholder"] & has_payer

usable = usable_mask(f, use_b=True)
pair_med, hosp_com = com_medians(f, usable, ["hospital", "code"])

# ---- cash / gross: rule-a lines out
ok_a = ~f["gross_bad"]
cv = gross_values(f[ok_a], "discounted_cash_v")
cash = cv.groupby(["hospital", "code"])["discounted_cash_v"].median()
gv2 = gross_values(f[ok_a], "gross_charge_v")
gross = gv2.groupby(["hospital", "code"])["gross_charge_v"].median()

# ---------------------------------------------------------------- summary comparison
# summary rows = (hospital, code) pairs that have a commercial median. The stated rules could also be read as "pairs
# with any row"; that reading adds 4 pairs (Mayo 29881/47562/49505/66984), which have no commercial price, no cash
# and no gross, so "has a commercial median" and "has any of the three values" both reproduce the 610 rows.
idx = hosp_com.dropna().index
mine = pd.DataFrame(index=idx).reset_index()
mine["h"] = mine["hospital"].map(short_name)
mine["com_median"] = [hosp_com.get(k, np.nan) for k in idx]
mine["cash"] = [cash.get(k, np.nan) for k in idx]
mine["gross"] = [gross.get(k, np.nan) for k in idx]

theirs = pd.read_csv(os.path.join(B, "analysis/hospital_procedure_summary.csv"), dtype={"code": str})


def close(a, b):
    if (a is None or (isinstance(a, float) and math.isnan(a))) and (b is None or (isinstance(b, float) and math.isnan(b))):
        return True
    if a is None or b is None or (isinstance(a, float) and math.isnan(a)) or (isinstance(b, float) and math.isnan(b)):
        return False
    return abs(float(a) - float(b)) <= TOL


print("== summary (hospital_procedure_summary.csv) ==")
j = theirs.merge(mine, how="outer", on=["h", "code"], suffixes=("_t", "_m"), indicator=True)
only_t = j[j["_merge"] == "left_only"]
only_m = j[j["_merge"] == "right_only"]
print(f"rows: theirs {len(theirs)}, mine {len(mine)}, joined {int((j['_merge'] == 'both').sum())}, "
      f"only theirs {len(only_t)}, only mine {len(only_m)}")
if len(only_t) or len(only_m):
    fail(f"summary row sets differ: {len(only_t)} only in theirs, {len(only_m)} only in mine")
    for lab, d in (("only theirs", only_t), ("only mine", only_m)):
        if len(d):
            print(f"  {lab}: " + ", ".join(f"{a} {b}" for a, b in zip(d["h"], d["code"]))[:600])
both = j[j["_merge"] == "both"]
SUMMARY_MISMATCH = {}
for col in ("com_median", "cash", "gross"):
    bad = both[[not close(a, b) for a, b in zip(both[col + "_t"], both[col + "_m"])]]
    SUMMARY_MISMATCH[col] = bad
    print(f"  {col}: {len(both) - len(bad)}/{len(both)} match")
    if len(bad):
        fail(f"summary {col}: {len(bad)} mismatches")
        print(bad[["h", "code", col + "_t", col + "_m"]].head(8).to_string())

# ---------------------------------------------------------------- implausible comparison
print("\n== implausible.csv flag counts ==")
FLAGS = ["gross_bad", "neg_bad_a", "neg_bad_b", "placeholder"]
imp_t = pd.read_csv(os.path.join(B, "analysis/implausible.csv"), dtype={"code": str})
# their file holds one row per flagged price row; mine = rows with any flag
flagged = f[f[FLAGS].any(axis=1)]
cnt_t = imp_t.groupby("hospital")[FLAGS].sum().astype(int)
cnt_m = flagged.groupby("hospital")[FLAGS].sum().astype(int)
cnt = cnt_t.join(cnt_m, how="outer", lsuffix="_t", rsuffix="_m").fillna(0).astype(int)
tot_t = imp_t[FLAGS].sum().astype(int)
tot_m = flagged[FLAGS].sum().astype(int)
print(f"  rows: theirs {len(imp_t)}, mine {len(flagged)}")
for fl in FLAGS:
    print(f"  overall {fl}: theirs {tot_t[fl]}, mine {tot_m[fl]} {'OK' if tot_t[fl] == tot_m[fl] else 'MISMATCH'}")
    if tot_t[fl] != tot_m[fl]:
        fail(f"implausible overall {fl}: {tot_t[fl]} vs {tot_m[fl]}")
n_h_ok = 0
for h, r in cnt.iterrows():
    diffs = [fl for fl in FLAGS if r[fl + "_t"] != r[fl + "_m"]]
    if diffs:
        fail(f"implausible {h}: " + ", ".join(f"{fl} {r[fl + '_t']} vs {r[fl + '_m']}" for fl in diffs))
        print(f"  MISMATCH {h}: " + ", ".join(f"{fl} theirs {r[fl + '_t']} mine {r[fl + '_m']}" for fl in diffs))
    else:
        n_h_ok += 1
print(f"  per hospital: {n_h_ok}/{len(cnt)} hospitals match on all four flags")
# row-level identity on (hospital, source_locator, payer, plan): a stricter cross-check, reported not gated
kt = set(zip(imp_t["hospital"], imp_t["source_locator"], imp_t["payer_name"].fillna(""), imp_t["plan_name"].fillna("")))
km = set(zip(flagged["hospital"], flagged["source_locator"], flagged["payer_name"], flagged["plan_name"]))
print(f"  row identity: {len(kt & km)} shared, {len(kt - km)} only theirs, {len(km - kt)} only mine")
if kt != km:
    fail(f"implausible row sets differ ({len(kt - km)} only theirs, {len(km - kt)} only mine)")

# ---------------------------------------------------------------- Mayo plan mix
print("\n== mayo_planmix.csv ==")
mayo = f[(f["system"] == "Mayo Clinic") & usable & f["is_com"]]
mp = mayo.groupby(["code", "payer_name", "plan_name"]).agg(
    v=("negotiated_dollar_v", "median"), fam=("payer_family", "first")).reset_index()
rows = []
for code, d in mp.groupby("code"):
    nt = d[d["fam"] != TPA]
    rows.append({"code": code, "plain_name": proc_name[code], "plans": float(len(d)),
                 "tpa_plans": float((d["fam"] == TPA).sum()), "median_all": med(d["v"]),
                 "median_without_tpa": med(nt["v"])})
mm = pd.DataFrame(rows)
mt = pd.read_csv(os.path.join(B, "analysis/mayo_planmix.csv"), dtype={"code": str})
jm = mt.merge(mm, how="outer", on="code", suffixes=("_t", "_m"), indicator=True)
extra_m = jm[jm["_merge"] == "right_only"]
miss_m = jm[jm["_merge"] == "left_only"]
print(f"  codes: theirs {len(mt)}, mine {len(mm)}, only theirs {list(miss_m['code'])}, "
      f"only mine {list(extra_m['code'])}")
if len(miss_m) or len(extra_m):
    fail("mayo code sets differ")
    if len(extra_m):
        print(extra_m[["code", "plans_m", "tpa_plans_m", "median_all_m", "median_without_tpa_m"]].to_string())
jb = jm[jm["_merge"] == "both"]
for col in ("plain_name", "plans", "tpa_plans", "median_all", "median_without_tpa"):
    if col == "plain_name":
        bad = jb[jb["plain_name_t"] != jb["plain_name_m"]]
    else:
        bad = jb[[not close(a, b) for a, b in zip(jb[col + "_t"], jb[col + "_m"])]]
    print(f"  {col}: {len(jb) - len(bad)}/{len(jb)} match")
    if len(bad):
        fail(f"mayo {col}: {len(bad)} mismatches")
        print(bad[["code", col + "_t", col + "_m"]].to_string())

# ---------------------------------------------------------------- spot assertions
print("\n== spot assertions ==")
SPOT = []


def spot(name, ok, detail):
    SPOT.append((name, bool(ok)))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    if not ok:
        fail(f"spot: {name}")


# 1. per diem
sj = f[(f["hospital"] == "St. Joseph's Hospital and Medical Center") & (f["code"] == "788") & f["is_com"]]
pdm = sj[sj["per_diem"] & sj["negotiated_dollar_v"].between(5700, 5900)]
spot("per diem St. Joseph's DRG 788 not used as a price",
     len(pdm) > 0 and not usable[pdm.index].any()
     and hosp_com.get(("St. Joseph's Hospital and Medical Center", "788"), 0) > 20000,
     f"{len(pdm)} per-diem row(s) at ${', '.join(sorted(set(pdm['negotiated_dollar'])))}, usable={bool(usable[pdm.index].any())}; "
     f"commercial median ${hosp_com.get(("St. Joseph's Hospital and Medical Center", "788"), np.nan):,.2f}")

# 2. cheap-but-real lab line stays (Mercy Gilbert ~$17 panel, all contracts <= charge)
mg = f[(f["hospital"] == "Mercy Gilbert Medical Center") & f["gross_charge_v"].between(15, 20)]
mg_lines = mg.groupby("line_id").agg(code=("code", "first"), gross=("gross_charge_v", "first"),
                                     maxneg=("negotiated_dollar_v", "max"), bad=("gross_bad", "any"),
                                     peer=("peer_gross", "first"))
mg_lines = mg_lines[mg_lines["maxneg"] <= mg_lines["gross"]]
ok2 = len(mg_lines) > 0 and not mg_lines["bad"].any()
if ok2:
    r = mg_lines.iloc[0]
    k = ("Mercy Gilbert Medical Center", r["code"])
    ok2 = ok2 and not math.isnan(gross.get(k, np.nan))
    det = (f"{len(mg_lines)} line(s), e.g. CPT {r['code']} gross ${r['gross']:.2f} (peer ${r['peer']:,.0f}), "
           f"max contract ${r['maxneg']:.2f}; not flagged; summary gross ${gross.get(k, np.nan):.2f}")
else:
    det = "no such line found / flagged"
spot("cheap real lab line at Mercy Gilbert stays", ok2, det)

# 3. Chandler outpatient imaging lines flagged rule a
ch = f[(f["hospital"] == "Chandler Regional Medical Center") & f["code"].isin(["70450", "72148", "74177", "76700"])
       & (f["gross_charge_v"] < 50)]
chl = ch.groupby(["code", "line_id"]).agg(gross=("gross_charge_v", "first"), maxneg=("negotiated_dollar_v", "max"),
                                          bad=("gross_bad", "all")).reset_index()
mri = chl[chl["code"] == "72148"]
spot("Chandler cheap imaging lines flagged rule a",
     len(chl) == 4 and chl["bad"].all() and len(mri) == 1 and 25 < mri["gross"].iloc[0] < 35,
     "; ".join(f"{r.code} gross ${r.gross:.2f} max contract ${r.maxneg:,.0f} flagged={r.bad}" for r in chl.itertuples()))

# 4. unmapped plans excluded (Plotkin Health was mapped commercial by hand, so test every unmapped pair)
um = f[(f["plan_kind"] == "unmapped") & f["payer_name"].notna()]
in_pairs = pair_med.reset_index().merge(um[["hospital", "payer_name", "plan_name"]].drop_duplicates(),
                                        on=["hospital", "payer_name", "plan_name"])
pk_b = f[(f["system"] == "Banner Health") & f["payer_name"].str.contains("Plotkin", case=False, na=False)]
spot("unmapped plans excluded from commercial medians; Plotkin Health at Banner now counts as commercial",
     len(um) > 0 and len(in_pairs) == 0 and len(pk_b) > 0 and (pk_b["plan_kind"] == "commercial").all(),
     f"{len(um)} unmapped rows, pairs in medians: {len(in_pairs)}; Banner Plotkin rows {len(pk_b)}, "
     f"plan_kind {sorted(pk_b['plan_kind'].dropna().unique())}")

# 5. explicit inpatient row for outpatient CPT excluded (Chandler head CT 70450)
ip = p[(p["hospital"] == "Chandler Regional Medical Center") & (p["code"] == "70450") & (p["setting_n"] == "inpatient")
       & p["billing_class_n"].isin(["facility", ""]) & (p["modifiers"].str.strip() == "")]
spot("inpatient row of outpatient CPT (Chandler 70450) excluded",
     len(ip) > 0 and not ip["row_id"].isin(f["row_id"]).any(),
     f"{len(ip)} facility/no-modifier inpatient rows in prices.csv, {int(ip['row_id'].isin(f['row_id']).sum())} kept")

# 6. manual crosswalk decisions
anti = f[(f["hospital"] == "Phoenix Children's Hospital")
         & (f["payer_name"].str.contains("ANTIDOTE", case=False) | f["plan_name"].str.contains("ANTIDOTE", case=False))]
anti_pairs = pair_med.reset_index()
anti_pairs = anti_pairs[(anti_pairs["hospital"] == "Phoenix Children's Hospital")
                        & (anti_pairs["payer_name"].str.contains("ANTIDOTE", case=False)
                           | anti_pairs["plan_name"].str.contains("ANTIDOTE", case=False))]
spot("manual crosswalk: ANTIDOTE at Phoenix Children's counts as commercial",
     len(anti) > 0 and (anti["plan_kind"] == "commercial").all() and len(anti_pairs) > 0,
     f"{len(anti)} rows, plan_kind {sorted(anti['plan_kind'].dropna().unique())}, in {len(anti_pairs)} commercial pair medians")
uhp = f[f["payer_name"].str.contains("University Health Plan", case=False)
        | f["plan_name"].str.contains("University Health Plan|University Family Plan", case=False)]
uhp_pairs = pair_med.reset_index()
uhp_pairs = uhp_pairs[uhp_pairs["payer_name"].str.contains("University Health Plan", case=False)
                      | uhp_pairs["plan_name"].str.contains("University Health Plan|University Family Plan", case=False)]
spot("manual crosswalk: Banner University Health Plan / University Family Plan is not commercial",
     len(uhp) > 0 and (uhp["plan_kind"] != "commercial").all() and len(uhp_pairs) == 0,
     f"{len(uhp)} rows ({uhp[['payer_name', 'plan_name']].drop_duplicates().shape[0]} pairs), plan_kind "
     f"{sorted(uhp['plan_kind'].dropna().unique())}, in commercial pair medians: {len(uhp_pairs)}")

# ---------------------------------------------------------------- verdict
print(f"\nrows read {N_RAW}, kept after filters {len(f)}; GROSS_UNIT={GROSS_UNIT}; RULE_A_LINE={RULE_A_LINE}; "
      f"spot {sum(o for _, o in SPOT)}/{len(SPOT)} PASS; run time {time.time() - T0:.1f}s")
if FAILS:
    print(f"FAIL: {len(FAILS)} problem(s)")
    for m_ in FAILS:
        print("  - " + m_)
    sys.exit(1)
print("ALL MATCH")
