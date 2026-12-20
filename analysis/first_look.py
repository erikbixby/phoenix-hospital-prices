"""First look: what jumps out. Reads out/prices.csv + payers_crosswalk.csv + procedures.csv.
Rules (stated so the page can repeat them):
  - facility rows only (billing_class facility or blank; professional fees dropped); no modifiers
  - setting: procedures that procedures.csv marks outpatient (the CPT shoppable services)
    keep rows posted as outpatient or both and drop rows posted explicitly as inpatient; MS-DRGs are inpatient
  - commercial = payers_crosswalk.csv plan_kind == commercial; unmapped plans (not identifiable as commercial)
    are left out, like Medicare, Medicaid and Medicare Advantage
  - negotiated dollars <= $1.00 are treated as placeholders and dropped
  - per-diem rates are dropped as prices: a per diem is a price per day, not per procedure, so it can't be compared
    with case rates or fee schedules (found in the hand spot-check: St. Joseph's DRG 788 $5,813 was a per diem beside
    case rates of $27K-$30K). The line's gross charge and cash price still count.
  - "posted, implausible" (shown on the scorecard, never used as a price):
      a. a line whose gross charge is under 5% of the peer gross for that code (peer = median across hospitals
         of each hospital's median gross) AND that the hospital's own contracts contradict: some negotiated rate
         on the same line is more than 3x the gross (contracts pay at or below charges, so the charge is not
         real). That line's gross and cash are implausible, and so is any negotiated rate on it that is at or
         below the broken gross (it is the charge cap, not a contract price). A cheap line the contracts agree
         with (e.g. a $17 lab panel whose rates are all <= $17) is a real low price and stays.
      b. any negotiated dollar under 5% of the peer commercial price for that code (median across hospitals of
         each hospital's commercial median, computed after rule a).
  - one number per (hospital, code, payer, plan): the median of that pair's dollar rows
  - Abrazo Surprise publishes Arrowhead's price list (verify/report.md) -> left out of cross-hospital spreads
  - childbirth is shown by MS-DRG 807 (vaginal) and 788 (cesarean), both without complications; CPT 59400/59510
    are global obstetric codes that several hospitals price identically, so they are not used for the story
Writes analysis/hospital_procedure_summary.csv, analysis/implausible.csv, analysis/mayo_planmix.csv and
analysis/pch_lab_plans.csv, and prints a summary.
"""
import pandas as pd
import os
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/'
FRAC = 0.05
d = pd.read_csv(B + 'out/prices.csv', dtype=str)
cw = pd.read_csv(B + 'payers_crosswalk.csv', dtype=str)[['payer_name', 'plan_name', 'plan_kind']] \
    .drop_duplicates(['payer_name', 'plan_name'])
pr = pd.read_csv(B + 'procedures.csv', dtype=str)[['code', 'plain_name', 'setting']] \
    .rename(columns={'setting': 'proc_setting'})
d = d.merge(cw, on=['payer_name', 'plan_name'], how='left').merge(pr, on='code', how='left')
d['bc'] = d.billing_class.str.lower().fillna('')
d = d[d.bc.isin(['facility', '']) & d.modifiers.isna()]
d = d[~((d.proc_setting == 'outpatient') & d.setting.fillna('').str.lower().eq('inpatient'))]
for c in ['negotiated_dollar', 'discounted_cash', 'gross_charge']:
    d[c] = pd.to_numeric(d[c], errors='coerce')
d = d[~d.hospital.str.contains('Surprise')].copy()
d.loc[d.methodology.fillna('').str.lower().eq('per diem'), 'negotiated_dollar'] = float('nan')
short = lambda s: s.replace('Medical Center', 'MC').replace('HonorHealth ', 'HH ') \
    .replace('Dignity Health - ', '')[:32]
d['h'] = d.hospital.map(short)

# --- implausibility rule a: broken gross charge on the line
hg = d[d.gross_charge > 0].groupby(['code', 'h']).gross_charge.median()
peer_gross = hg.groupby('code').median()
d['peer_gross'] = d.code.map(peer_gross)
line_max = d.groupby(['ccn', 'code', 'setting', 'description_in_file', 'gross_charge'], dropna=False) \
    .negotiated_dollar.transform('max')
bad_line = (d.gross_charge < FRAC * d.peer_gross) & (line_max > 3 * d.gross_charge)
d['gross_bad'] = bad_line
d['cash_bad'] = bad_line & d.discounted_cash.notna()
d['neg_bad_a'] = bad_line & (d.negotiated_dollar <= d.gross_charge)
# --- rule b: negotiated dollar far under the peer commercial price
ok = d[(d.negotiated_dollar > 1) & d.payer_name.notna() & ~d.neg_bad_a]
hc0 = ok[ok.plan_kind == 'commercial'].groupby(['code', 'h', 'payer_name', 'plan_name']).negotiated_dollar.median() \
    .groupby(['code', 'h']).median()
peer_com = hc0.groupby('code').median()
d['peer_com'] = d.code.map(peer_com)
d['neg_bad_b'] = (d.negotiated_dollar > 1) & (d.negotiated_dollar < FRAC * d.peer_com)
d['neg_bad'] = d.neg_bad_a | d.neg_bad_b
d['placeholder'] = d.negotiated_dollar <= 1

flag = d[d.gross_bad | d.neg_bad | d.placeholder]
flag[['ccn', 'hospital', 'code', 'plain_name', 'setting', 'payer_name', 'plan_name', 'plan_kind', 'gross_charge',
      'discounted_cash', 'negotiated_dollar', 'peer_gross', 'peer_com', 'gross_bad', 'neg_bad_a', 'neg_bad_b',
      'placeholder', 'source_locator']].to_csv(B + 'analysis/implausible.csv', index=False)

pd.set_option('display.width', 220); pd.set_option('display.max_rows', 300)
print(f'== Q implausible / placeholder (rule: under {FRAC:.0%} of peers) ==')
q = d.groupby('hospital').agg(rows=('code', 'size'), gross_bad=('gross_bad', 'sum'), neg_bad_a=('neg_bad_a', 'sum'),
                              neg_bad_b=('neg_bad_b', 'sum'), placeholder=('placeholder', 'sum'))
print(q[(q.iloc[:, 1:] > 0).any(axis=1)].to_string())
print(flag[flag.gross_bad].groupby(['hospital', 'code', 'plain_name', 'setting'])
      .agg(gross=('gross_charge', 'median'), peer=('peer_gross', 'first')).round(2).to_string())
print(flag[flag.neg_bad_b].groupby(['hospital', 'code', 'plain_name', 'plan_kind'])
      .agg(n=('negotiated_dollar', 'size'), neg=('negotiated_dollar', 'median'), peer=('peer_com', 'first'))
      .round(0).to_string())

# --- clean prices
neg = d[(d.negotiated_dollar > 1) & d.payer_name.notna() & ~d.neg_bad]
pp = neg.groupby(['h', 'system', 'code', 'plain_name', 'payer_family', 'plan_kind', 'payer_name', 'plan_name']) \
    .negotiated_dollar.median().reset_index()
com = pp[pp.plan_kind == 'commercial']
hc = com.groupby(['h', 'system', 'code', 'plain_name']).negotiated_dollar.median().rename('com_median').reset_index()
cash = d[(d.discounted_cash > 0) & ~d.cash_bad].groupby(['h', 'code']).discounted_cash.median().rename('cash').reset_index()
gross = d[(d.gross_charge > 0) & ~d.gross_bad].groupby(['h', 'code']).gross_charge.median().rename('gross').reset_index()
t = hc.merge(cash, on=['h', 'code'], how='left').merge(gross, on=['h', 'code'], how='left')
STORY = ~t.code.isin(['59400', '59510'])
ts = t[STORY]

print('\n== F1 commercial median across hospitals, per procedure ==')
g = ts.groupby('plain_name').agg(n=('h', 'count'), lo=('com_median', 'min'), med=('com_median', 'median'),
                                 hi=('com_median', 'max'))
g['x'] = (g.hi / g.lo).round(1); print(g.round(0).sort_values('x', ascending=False).to_string())
print('\n== F1b cash price across hospitals ==')
g = ts.dropna(subset=['cash']).groupby('plain_name').agg(n=('h', 'count'), lo=('cash', 'min'), med=('cash', 'median'),
                                                       hi=('cash', 'max'))
g['x'] = (g.hi / g.lo).round(1); print(g.round(0).sort_values('x', ascending=False).to_string())
print("\n== F3 cash below the same hospital's commercial median ==")
t2 = ts.dropna(subset=['cash']); t2 = t2.assign(cheaper=t2.cash < t2.com_median)
print(f"{t2.cheaper.mean():.0%} of {len(t2)} hospital-procedure pairs")
print(t2.groupby('plain_name').cheaper.mean().round(2).sort_values().to_string())
print(t2.groupby('system').agg(share=('cheaper', 'mean'), pairs=('cheaper', 'size')).round(2).to_string())
print('\n== F2 same insurer family, commercial: spread across hospitals (family median per hospital) ==')
fm = com[~com.code.isin(['59400', '59510'])].groupby(['payer_family', 'code', 'plain_name', 'h']) \
    .negotiated_dollar.median().reset_index()
s = fm.groupby(['payer_family', 'plain_name']).agg(n=('h', 'count'), lo=('negotiated_dollar', 'min'),
                                                   hi=('negotiated_dollar', 'max'))
s = s[s.n >= 8]; s['x'] = (s.hi / s.lo).round(1)
print(s.round(0).sort_values('x', ascending=False).head(15).to_string())
print('\n== F4 within one system, same payer+plan, campus spread (commercial) ==')
w = com.groupby(['system', 'payer_name', 'plan_name', 'plain_name']).negotiated_dollar.agg(['count', 'min', 'max']) \
    .reset_index()
w = w[w['count'] >= 3]; w['x'] = (w['max'] / w['min']).round(2)
print(w.groupby('system').x.describe()[['count', '50%', 'max']].round(2).to_string())
print(w.sort_values('x', ascending=False).head(8).round(0).to_string())
print('\n== F5 childbirth, commercial median by hospital (MS-DRG 807 vaginal / 788 cesarean) ==')
cb = t[t.code.isin(['807', '788'])].pivot_table(index=['system', 'h'], columns='code', values='com_median')
print(cb.round(0).sort_values('807').to_string())
t.to_csv(B + 'analysis/hospital_procedure_summary.csv', index=False)

# --- Mayo plan mix: how much of Mayo's commercial median is TPA / out-of-state contracts
TPA = 'Other commercial (TPA / out-of-state)'
cwf = pd.read_csv(B + 'payers_crosswalk.csv', dtype=str).drop_duplicates(['payer_name', 'plan_name']) \
    .set_index(['payer_name', 'plan_name']).payer_family      # the crosswalk's family (prices.csv's is extract-time)
mc = com[com.system == 'Mayo Clinic'].copy()
mc['payer_family'] = [cwf.get((a, b)) for a, b in zip(mc.payer_name, mc.plan_name)]
mix = mc.groupby(['code', 'plain_name']).apply(lambda g: pd.Series({
    'plans': len(g), 'tpa_plans': int((g.payer_family == TPA).sum()),
    'median_all': g.negotiated_dollar.median(),
    'median_without_tpa': g[g.payer_family != TPA].negotiated_dollar.median()})).reset_index()
mix.to_csv(B + 'analysis/mayo_planmix.csv', index=False)
print('\n== Mayo commercial plan mix (TPA / out-of-state share) ==')
print(mix.round(2).to_string(index=False))

# --- plan medians behind Phoenix Children's lab panels: the page's "plan mix" sentence is gated on these
LABS = ['80048', '80053', '80061', '85025']
pch = com[(com.system == "Phoenix Children's") & com.code.isin(LABS)] \
    [['code', 'plain_name', 'payer_name', 'plan_name', 'negotiated_dollar']].sort_values(['code', 'negotiated_dollar'])
pch.to_csv(B + 'analysis/pch_lab_plans.csv', index=False)
print("\n== Phoenix Children's lab panels: commercial plan medians ==")
print(pch.groupby('code').negotiated_dollar.describe().round(2).to_string())
