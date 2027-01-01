"""Build the public hospital-prices page: analysis CSVs -> chart data, downloads and a filled-in index.html.

Run from the repo root:  python3 -I public/build.py   (it finds its inputs relative to its own location)

Reads (paths relative to the repo root):
  analysis/hospital_procedure_summary.csv  one row per hospital x procedure (from analysis/first_look.py)
  analysis/implausible.csv                 rows set aside as placeholders or implausible (scorecard counts)
  analysis/first_look.py                   only to read the implausibility rule's constants, so the page states them
  out/quality.csv                          one row per hospital file: dates, coverage, notes (the scorecard)
  out/prices.csv                           the full extract (offered as a download)
  hospitals.csv                            hospital list: each file's public URL, and hospitals whose file link is dead
  procedures.csv                           code types and the CMS-list / MS-DRG split
  spotcheck/*.csv, verify/report.md        how many figures were hand-checked; whether the verifier is current
Writes (public/):
  hospital-prices/index.html               the page (template.html with every {{PLACEHOLDER}} filled)
  hospital-prices/data/prices.json         what the charts draw
  hospital-prices/data/hospital-prices-summary.csv   download: one row per hospital x procedure
  hospital-prices/data/hospital-prices-extract.zip   download: out/prices.csv + README.txt
  og-hospital-prices.png                   1200x630 share image
It prints every placeholder and its value. Rerunning on the same inputs gives byte-identical output.

  python3 -I public/build.py --claim   also writes the "checked every month" strip under the byline and the update
                                       log at the end of the article, from refresh/runlog.jsonl (one record per run
                                       of the monthly refresh job, refresh/refresh.py). Off by default: nothing is
                                       claimed until the job has run once end to end. Without --claim the page is
                                       exactly what it was before the flag existed.

The prose makes a few qualitative claims ("childbirth varies least", "Abrazo's cash price is a flat cut off list").
Each one is checked here; if the data stops supporting it, the build stops and says which sentence to rewrite.
"""
import csv
import html
import io
import json
import re
import sys
import zipfile
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pandas as pd

PUB = Path(__file__).resolve().parent
B = PUB.parent
OUT = PUB / 'hospital-prices'
DATA = OUT / 'data'
SITE = 'https://erikbixby.com'
URL = SITE + '/hospital-prices/'

# Set to an ISO date ('YYYY-MM-DD') when the page goes live; it then appears in the byline and the Article's
# datePublished. Left as None, the byline says "Draft" so a stray preview can't pass for the published page.
PUBLISHED = "2026-12-20"

# Short display names per code. A new code with no short name stops the build.
SHORT = {'80048': 'Basic metabolic panel', '80053': 'Comprehensive metabolic panel', '80061': 'Lipid panel',
         '85025': 'Blood count (CBC)', '70450': 'Head CT', '72148': 'Lower-back MRI', '74177': 'Abdomen & pelvis CT',
         '76700': 'Abdominal ultrasound', '77067': 'Screening mammogram', '43239': 'Upper GI endoscopy',
         '45378': 'Colonoscopy', '45380': 'Colonoscopy with biopsy', '47562': 'Gallbladder removal',
         '49505': 'Hernia repair', '29881': 'Knee arthroscopy', '66984': 'Cataract surgery',
         '470': 'Hip or knee replacement', '807': 'Vaginal birth', '788': 'C-section'}
DROP = ['59400', '59510']          # global obstetric CPTs; childbirth is shown by MS-DRG 807/788 instead
CHILDBIRTH = ['807', '788']
# Fixed legend order = fixed color slot (fixed palette order, checked on the site's light and dark surfaces).
SYSTEMS = ['Banner Health', 'HonorHealth', 'Dignity Health (CommonSpirit)', 'Abrazo (Tenet)', 'Valleywise Health',
           "Phoenix Children's", 'independent', 'Mayo Clinic']
SYSNAME = {'Banner Health': 'Banner', 'HonorHealth': 'HonorHealth', 'Dignity Health (CommonSpirit)': 'Dignity',
           'Abrazo (Tenet)': 'Abrazo', 'Valleywise Health': 'Valleywise', "Phoenix Children's": "Phoenix Children's",
           'independent': 'Wickenburg', 'Mayo Clinic': 'Mayo Clinic'}
PEDIATRIC = "Phoenix Children's"   # system name of the pediatric hospital
NUM_WORD = {1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six', 7: 'seven', 8: 'eight', 9: 'nine'}

P = {}                              # placeholder -> value (plain text; escaped on fill unless the name ends _HTML)


class CopyCheck(Exception):
    pass


def claim(ok, sentence):
    if not ok:
        raise CopyCheck('The data no longer supports this sentence; rewrite it in template.html/build.py: ' + sentence)


# ---------- formatting (half-up on the exact float, the same as JavaScript's toFixed in the charts) ----------
def rhu(x, nd=0):
    q = Decimal(1).scaleb(-nd)
    return Decimal(float(x)).quantize(q, rounding=ROUND_HALF_UP)


def money(v):
    v = float(v)
    return '$' + (f'{rhu(v):,}' if v >= 100 else f'{rhu(v, 2):,}')


def times(x):
    """Ratio label: one decimal under 10 (trailing .0 dropped), whole number from 10 up."""
    r1 = rhu(x, 1)
    if r1 >= 10:
        return f'{rhu(r1):,}'
    s = f'{r1}'
    return s[:-2] if s.endswith('.0') else s


def pct(n, d):
    return int(rhu(100 * n / d)) if d else 0


def nice_date(iso):
    d = date.fromisoformat(iso)
    return f'{d.strftime("%B")} {d.day}, {d.year}'


def num_word(n):
    return NUM_WORD.get(n, str(n))


def join_and(items):
    items = list(items)
    if len(items) <= 2:
        return ' and '.join(items)
    return ', '.join(items[:-1]) + ', and ' + items[-1]


def short_name(s):  # analysis/first_look.py's hospital key
    return s.replace('Medical Center', 'MC').replace('HonorHealth ', 'HH ').replace('Dignity Health - ', '')[:32]


def label(full):
    """Display name for chart rows: drop the repetitive tail, keep it recognisable."""
    special = {'Banner - University Medical Center Phoenix': 'Banner University Medical Center Phoenix',
               "St. Joseph's Hospital and Medical Center": "St. Joseph's Hospital"}
    if full in special:
        return special[full]
    s = full.replace('Dignity Health - ', '')
    for tail in (' Medical Center',):
        if s.endswith(tail) and len(s) > len(tail) + 8:
            s = s[: -len(tail)]
    return s


def r2(v):
    return None if pd.isna(v) else float(rhu(v, 2))


def sig2(v):
    return float(f'{v:.2g}')


# ---------- inputs ----------
def load():
    t = pd.read_csv(B / 'analysis/hospital_procedure_summary.csv', dtype={'code': str})
    t = t[~t.code.isin(DROP)].copy()
    missing = sorted(set(t.code) - set(SHORT))
    if missing:
        sys.exit(f'New procedure code(s) {missing}: add a short name to SHORT in build.py')
    q = pd.read_csv(B / 'out/quality.csv', dtype=str)
    hosp = pd.read_csv(B / 'hospitals.csv', dtype=str)
    procs = pd.read_csv(B / 'procedures.csv', dtype=str)
    imp = pd.read_csv(B / 'analysis/implausible.csv', dtype=str)
    # "Rates in dollars" over the page's procedures only (quality.csv's share_dollar also counts the DROP codes);
    # same definition as extract.py: share of insurer rows (payer_name set) that carry a dollar amount
    pr = pd.read_csv(B / 'out/prices.csv', dtype=str, usecols=['ccn', 'code', 'payer_name', 'negotiated_dollar'])
    pr = pr[pr.payer_name.notna() & ~pr.code.isin(DROP)]
    q['share_dollar'] = q.ccn.map(pr.negotiated_dollar.notna().groupby(pr.ccn).mean())
    return t, q, hosp, procs, imp


def build(with_claim=False):
    t, q, hosp, procs, imp = load()

    # full names: first_look.py keys hospitals by a shortened name; map back through quality.csv
    full = {}
    for name in q.hospital:
        full.setdefault(short_name(name), name)
    t['hospital'] = t.h.map(lambda h: full.get(h, h))
    t['short'] = t.code.map(SHORT)
    t['commercial'] = t.com_median
    ctype = dict(zip(procs.code, procs.code_type))
    pname = dict(zip(procs.code, procs.plain_name))

    sys_order = SYSTEMS + sorted(set(t.system) - set(SYSTEMS))
    sidx = {s: i for i, s in enumerate(sys_order)}
    hospitals = (t[['hospital', 'system']].drop_duplicates('hospital')
                 .assign(o=lambda d: d.system.map(sidx)).sort_values(['o', 'hospital']))
    N_H = len(hospitals)
    proc_list = sorted(t.short.unique())
    code_of = {SHORT[c]: c for c in t.code.unique()}
    N_P = len(proc_list)

    # ---- relative to the typical (median) hospital, per procedure ----
    rows, pmeta = [], []
    for p in proc_list:
        g = t[t.short == p]
        cm = g.commercial[g.commercial > 0].median()
        km = g.cash[g.cash > 0].median()
        c = code_of[p]
        pmeta.append({'short': p, 'name': pname.get(c, p), 'code': c, 'code_type': ctype.get(c, ''),
                      'commercial_median': r2(cm), 'cash_median': r2(km)})
        for r in g.itertuples():
            com, cash = r.commercial, r.cash
            rows.append({'p': p, 'h': r.hospital,
                         'c': r2(com), 'k': r2(cash), 'g': r2(r.gross),
                         'cx': sig2(com / cm) if com > 0 and cm > 0 else None,
                         'kx': sig2(cash / km) if cash > 0 and km > 0 else None})
    rel = pd.DataFrame(rows)
    hlist = []
    for r in hospitals.itertuples():
        g = rel[rel.h == r.hospital]
        cx, kx = g.cx.dropna(), g.kx.dropna()
        hlist.append({'name': r.hospital, 'label': label(r.hospital), 'system': r.system,
                      'typical_c': sig2(cx.median()) if len(cx) else None,
                      'typical_k': sig2(kx.median()) if len(kx) else None})

    # ---- spread per procedure ----
    spread = []
    for p in proc_list:
        g = t[(t.short == p) & (t.commercial > 0)].sort_values(['commercial', 'hospital'])
        lo, hi = g.iloc[0], g.iloc[-1]
        x = hi.commercial / lo.commercial
        spread.append({'procedure': p, 'hospitals': len(g), 'low': r2(lo.commercial), 'low_hospital': label(lo.hospital),
                       'high': r2(hi.commercial), 'high_hospital': label(hi.hospital),
                       'median': r2(g.commercial.median()), 'ratio': float(rhu(x, 1)), 'ratio_label': times(x),
                       '_x': x, '_lo_sys': lo.system, '_hi_sys': hi.system})
    spread.sort(key=lambda d: (-d['_x'], d['procedure']))

    # ---- cash below the same hospital's commercial median, by system ----
    pairs = t[(t.cash > 0) & (t.commercial > 0)]
    cash_share = []
    for s, g in pairs.groupby('system'):
        ch = int((g.cash < g.commercial).sum())
        cash_share.append({'system': s, 'name': SYSNAME.get(s, s), 'pairs': len(g), 'cash_cheaper': ch,
                           'share': pct(ch, len(g))})
    cash_share.sort(key=lambda d: (-d['share'], sidx[d['system']]))
    no_cash = [s for s in sys_order if s in set(t.system) and s not in set(pairs.system)]

    # ================= prose numbers =================
    P['N_HOSPITALS'] = str(N_H)
    P['N_PROCEDURES'] = str(N_P)
    cms_codes = [c for c in t.code.unique() if c not in CHILDBIRTH]
    P['N_CMS_PROCEDURES'] = str(len(cms_codes))

    # file dates (each file's own last-updated date), for the hospitals compared
    q['d'] = pd.to_datetime(q.file_last_updated, format='mixed', errors='coerce').dt.strftime('%Y-%m-%d')
    q['in_story'] = q.hospital.isin(set(t.hospital))
    dates = sorted(q[q.in_story].d.dropna())
    claim(len(dates) == N_H, 'every compared hospital has a file date (byline date range)')
    P['DATE_OLDEST'], P['DATE_NEWEST'] = nice_date(dates[0]), nice_date(dates[-1])
    P['DATE_OLDEST_ISO'], P['DATE_NEWEST_ISO'] = dates[0], dates[-1]
    P['PUBLISHED_LINE'] = f'Published {nice_date(PUBLISHED)}' if PUBLISHED else 'Draft, not yet published'

    sp = {d['procedure']: d for d in spread}
    ct = sp['Head CT']
    P['CT_LO'], P['CT_LO_H'] = money(ct['low']), ct['low_hospital']
    P['CT_HI'], P['CT_HI_H'] = money(ct['high']), ct['high_hospital']
    P['CT_X'] = times(ct['_x'])
    mri = sp['Lower-back MRI']
    P['MRI_LO'], P['MRI_HI'], P['MRI_X'] = money(mri['low']), money(mri['high']), times(mri['_x'])
    n3 = sum(1 for d in spread if d['_x'] >= 3)
    P['N_GE3'] = str(n3)
    claim(ct['_x'] >= 5, 'head CT is the example of a big spread (takeaway and finding 1)')

    # the pediatric hospital tops many procedures: say how many, and what head CT looks like without it
    ped_top = sum(1 for d in spread if d['_hi_sys'] == PEDIATRIC)
    P['PED_TOP'] = str(ped_top)
    g = t[(t.short == 'Head CT') & (t.commercial > 0) & (t.system != PEDIATRIC)].sort_values('commercial')
    P['CT_NOPED_HI'], P['CT_NOPED_HI_H'] = money(g.commercial.iloc[-1]), label(g.hospital.iloc[-1])
    P['CT_NOPED_X'] = times(g.commercial.iloc[-1] / g.commercial.iloc[0])
    if ped_top:
        P['PED_SENTENCE'] = (f"Phoenix Children's Hospital, a pediatric hospital, posts the highest rate on {ped_top} "
                             f"of the {N_P} procedures; leave it out and a head CT still runs {P['CT_LO']} to "
                             f"{P['CT_NOPED_HI']} ({P['CT_NOPED_HI_H']}), {P['CT_NOPED_X']} times as much.")
    else:
        P['PED_SENTENCE'] = ''

    # widest gap once the pediatric hospital is left out
    np_ = t[(t.commercial > 0) & (t.system != PEDIATRIC)]
    wx = np_.groupby('short').commercial.agg(lambda v: v.max() / v.min()).sort_values()
    wp = wx.index[-1]
    claim(wp == 'Comprehensive metabolic panel' and wx.iloc[-1] > wx.drop(wp).max(),
          'without the pediatric hospital, the widest gap is the comprehensive metabolic panel (finding 1)')
    claim(P['PED_SENTENCE'] != '', 'the widest-gap sentence follows the pediatric sentence ("Without it")')
    w = np_[np_.short == wp].sort_values('commercial')
    P['WIDE_SENTENCE'] = (f"Without it, the widest gap of all is a routine blood test: a comprehensive metabolic panel "
                          f"runs from {money(w.commercial.iloc[0])} at {w.hospital.iloc[0]} to "
                          f"{money(w.commercial.iloc[-1])} at {w.hospital.iloc[-1]}, "
                          f"{times(w.commercial.iloc[-1] / w.commercial.iloc[0])} times as much.")

    # Phoenix Children's lab panels: plan-mix caution (figures from analysis/pch_lab_plans.csv)
    pl = pd.read_csv(B / 'analysis/pch_lab_plans.csv', dtype={'code': str})
    v = pl[pl.code == '80053'].negotiated_dollar.sort_values()
    claim((v < 0.25 * v.max()).sum() >= 3 and (v > 0.5 * v.max()).sum() >= 3,
          "Phoenix Children's CMP plans split into a low and a high group (caveats)")
    med = float(v.median())
    pch_cmp = t[(t.code == '80053') & (t.system == PEDIATRIC)].commercial
    cut = 100.0
    claim(len(pch_cmp) == 1 and abs(float(pch_cmp.iloc[0]) - med) < 0.01 and med >= cut,
          "PCH's CMP median is the chart's figure and falls in the upper group (caveats)")
    claim(v[v < cut].max() < 0.25 * v.max() and v[v >= cut].min() > 0.4 * v.max(),
          f"${cut:.0f} separates PCH's low and high CMP plan groups (caveats)")
    P['PCH_CMP_N'], P['PCH_CMP_N_LO'] = num_word(len(v)), num_word(int((v < cut).sum()))
    P['PCH_CMP_LO'], P['PCH_CMP_HI'], P['PCH_CMP_MED'] = money(v.iloc[0]), money(v.iloc[-1]), money(med)
    P['PCH_CMP_CUT'] = money(cut)

    # childbirth
    vb, cs = sp['Vaginal birth'], sp['C-section']
    P['VB_LO'], P['VB_HI'], P['VB_X'] = money(vb['low']), money(vb['high']), times(vb['_x'])
    P['CS_LO'], P['CS_HI'], P['CS_X'] = money(cs['low']), money(cs['high']), times(cs['_x'])
    ranked = [d['procedure'] for d in sorted(spread, key=lambda d: d['_x'])]
    claim(set(ranked[:2]) == {'Vaginal birth', 'C-section'},
          'childbirth has "the two narrowest spreads" of all the procedures (finding 2)')
    claim(max(vb['_x'], cs['_x']) < 3, 'childbirth varies "about 2 times" (finding 2)')
    P['NEXT_NARROWEST'] = ranked[2]
    P['NEXT_NARROWEST_X'] = times(sp[ranked[2]]['_x'])

    # cash vs insurance
    most = [d for d in cash_share if d['share'] >= 50]
    some = [d for d in cash_share if 0 < d['share'] < 50]
    never = [d for d in cash_share if d['share'] == 0]
    fmt = lambda d: f"{d['name']} ({d['share']}% of {d['pairs']})"
    claim(most and never, 'cash beats insurance "most of the time" at some systems and "never" at others')
    parts = [f"at {join_and(fmt(d) for d in most)}, the posted cash price is below the hospital's own typical "
             f"commercial rate most of the time"]
    if some:
        parts.append(f"at {join_and(fmt(d) for d in some)}, some of the time")
    parts.append(f"at {join_and(d['name'] + ' (0 of ' + str(d['pairs']) + ')' for d in never)}, never")
    s = '; '.join(parts) + '.'
    P['CASH_SENTENCE'] = s[0].upper() + s[1:]
    P['CASH_NONE_SENTENCE'] = (f"{join_and(SYSNAME.get(s, s) for s in no_cash)} "
                               f"post{'s' if len(no_cash) == 1 else ''} no cash price for these procedures."
                               if no_cash else '')
    P['CASH_PAIRS'] = str(len(pairs))
    P['CASH_OVERALL'] = str(pct(int((pairs.cash < pairs.commercial).sum()), len(pairs)))

    # Abrazo
    ab = t[t.system == 'Abrazo (Tenet)']
    ab_low = sum(1 for d in spread if d['_lo_sys'] == 'Abrazo (Tenet)')
    P['ABZ_LOWEST'] = str(ab_low)
    claim(ab_low > N_P / 2, 'Abrazo has the lowest commercial rate on most procedures (finding 4)')
    both = ab[(ab.cash > 0) & (ab.gross > 0)]
    ratios = sorted(set(round(v, 3) for v in both.cash / both.gross))
    claim(len(ratios) == 1, "Abrazo's cash price is the same fixed share of its list price on every line (finding 4)")
    P['ABZ_PCT_OFF'] = f'{pct(1 - ratios[0], 1)}%'
    P['ABZ_LINES'] = str(len(both))

    def abz(code):
        g = ab[(ab.code == code) & (ab.cash > 0) & (ab.commercial > 0)].sort_values('hospital')
        claim(len(g) > 0 and g.cash.nunique() == 1 and g.commercial.nunique() == 1,
              f'the Abrazo hospitals that post a cash price for {SHORT[code]} all post the same one (finding 4)')
        return g, float(g.cash.iloc[0]), float(g.commercial.iloc[0])

    g, cash, com = abz('70450')
    P['ABZ_CT_WHO'] = (f"{join_and(g.hospital)}, the {num_word(len(g))} Abrazo hospitals that post one" if len(g) > 1
                       else f"{g.hospital.iloc[0]}, the only Abrazo hospital that posts one")
    P['ABZ_CT_CASH'], P['ABZ_CT_COM'], P['ABZ_CT_X'] = money(cash), money(com), times(cash / com)
    g, cash, com = abz('80053')
    P['ABZ_CMP_CASH'], P['ABZ_CMP_COM'], P['ABZ_CMP_X'] = money(cash), money(com), times(cash / com)

    # ---- setting rule and Mayo plan mix; figures from analysis/first_look.py
    psetting = dict(zip(procs.code, procs.setting))
    P['N_OUTPATIENT'] = num_word(sum(psetting.get(c) == 'outpatient' for c in t.code.unique()))
    mix = pd.read_csv(B / 'analysis/mayo_planmix.csv', dtype={'code': str}).set_index('code')
    mct = mix.loc['70450']
    claim(0 < mct.tpa_plans < mct.plans and mct.median_without_tpa < mct.median_all,
          "Mayo's head-CT figure includes TPA / out-of-state contracts, and is lower without them (Mayo caveat)")
    claim(abs(float(mct.median_all) - float(t[(t.code == '70450') & (t.system == 'Mayo Clinic')].commercial.iloc[0])) < 0.01,
          "the Mayo caveat's head-CT figure is the one the charts show")
    P['MAYO_TPA_N'], P['MAYO_PLANS_N'] = f'{int(mct.tpa_plans):,}', f'{int(mct.plans):,}'
    P['MAYO_CT_ALL'], P['MAYO_CT_NOTPA'] = money(float(mct.median_all)), money(float(mct.median_without_tpa))
    # the "aren't included" list in How it was made
    xt = set(hosp[hosp.status == 'excluded'].hospital_type)
    claim(xt == {'psychiatric', 'rehab', 'ltac', 'surgical_specialty', 'cancer_specialty', 'federal_va', 'federal_ihs',
                 'freestanding_er', 'general_acute', 'childrens'},
          "the excluded hospital types are the ones How it was made lists")
    micro = hosp[(hosp.status == 'excluded') & (hosp.hospital_type == 'general_acute')].note.fillna('')
    claim(micro.str.contains('micro-hospital').sum() == 2 and micro.str.contains('Duplicate').sum() == 2,
          "the excluded general acute-care rows are two micro-hospitals and two duplicate listings")

    # ================= scorecard (static HTML, from quality.csv + implausible.csv) ======
    f = imp.copy()
    for c in ['gross_bad', 'neg_bad_a', 'neg_bad_b', 'placeholder']:
        f[c] = f[c] == 'True'
    f['neg_bad'] = f.neg_bad_a | f.neg_bad_b
    agg = f.groupby('ccn').agg(placeholder_rates=('placeholder', 'sum'), implausible_rates=('neg_bad', 'sum'),
                               implausible_charges=('gross_bad', 'sum')).reset_index()
    sc = q.merge(agg, on='ccn', how='left')
    for c in ['placeholder_rates', 'implausible_rates', 'implausible_charges']:
        sc[c] = sc[c].fillna(0).astype(int)
    url = dict(zip(hosp.ccn, hosp.mrf_url))
    note = sc.note.fillna('')
    note = note.where(~sc.hospital.str.contains('Surprise'), "Publishes Abrazo Arrowhead's price list; left out of comparisons")
    note = note.where(~note.str.contains('identical to'), 'Abrazo Surprise publishes this same list')
    note = note.where(~note.str.contains('no payer-specific'), 'No insurer rates in the file for these procedures; not compared')
    note = note.where(~note.str.contains('no downloaded file'), 'File still downloading; not yet included')
    ped = sc.system == PEDIATRIC
    note = note.where(~ped | (note != ''), 'Pediatric hospital')
    sc['note2'] = note
    sc['o'] = sc.system.map(lambda s: sidx.get(s, 99))
    sc = sc.sort_values(['o', 'hospital'])
    trs = []
    for r in sc.itertuples():
        e = html.escape
        share = pd.to_numeric(r.share_dollar, errors='coerce')
        u = url.get(r.ccn, '') or ''
        datecell = e(r.d) if isinstance(r.d, str) else '—'
        if isinstance(r.d, str) and u.startswith('https://'):
            datecell = (f'<a href="{e(u, quote=True)}" rel="nofollow noopener" '
                        f'title="Open this hospital\'s price file (can be very large)">{e(r.d)}</a>')
        # count only the page's procedures (quality.csv's totals include the DROP codes)
        miss = [c for c in str(r.procedures_missing).split() if c not in DROP and c != 'nan']
        found = f'{N_P - len(miss)} of {N_P}' if str(r.procedures_found) not in ('nan', '') else '—'
        if str(r.procedures_found) not in ('nan', '') and int(r.procedures_found) == 0:
            found = f'0 of {N_P}'
        cls = lambda v, k: f' class="num {k}"' if v else ' class="num"'
        trs.append(
            '<tr>'
            f'<th scope="row"><i class="sw" style="background:var(--sys-{sidx.get(r.system, 0) + 1})"></i>{e(r.hospital)}</th>'
            f'<td>{e("Independent" if r.system == "independent" else SYSNAME.get(r.system, r.system))}</td>'
            f'<td class="num">{datecell}</td>'
            f'<td class="num">{found}</td>'
            f'<td{cls(pd.notna(share) and share < 0.5, "warn")}>{"—" if pd.isna(share) else (str(pct(share, 1)) if share < 0.99 or share == 1 else str(min(float(f'{share * 100:.1f}'), 99.9))) + "%"}</td>'
            f'<td{cls(r.placeholder_rates, "warn")}>{r.placeholder_rates}</td>'
            f'<td{cls(r.implausible_rates, "flag")}>{r.implausible_rates}</td>'
            f'<td{cls(r.implausible_charges, "flag")}>{r.implausible_charges}</td>'
            f'<td class="note">{e(r.note2)}</td>'
            '</tr>')
    P['SCORECARD_ROWS_HTML'] = '\n'.join(trs)
    P['N_FILES'] = str(int(q.source_file.notna().sum()))
    P['N_FORMATS'] = str(q.file_format.dropna().nunique())
    P['N_PLACEHOLDER'] = f"{int(f.placeholder.sum()):,}"
    P['N_IMPL_RATES'] = f"{int(f.neg_bad.sum()):,}"
    P['N_IMPL_CHARGES'] = f"{int(f.gross_bad.sum()):,}"
    ph_sys = sorted(set(f[f.placeholder].ccn.map(dict(zip(q.ccn, q.system)))) - {None})
    P['PLACEHOLDER_WHERE'] = ('all of them in Abrazo files' if ph_sys == ['Abrazo (Tenet)']
                              else 'in ' + join_and(SYSNAME.get(s, s) for s in ph_sys) + ' files')

    # the implausibility rule's constants, read from the script that applies it
    fl = (B / 'analysis/first_look.py').read_text()
    m = re.search(r'^FRAC\s*=\s*([0-9.]+)', fl, re.M)
    m3 = re.search(r'line_max > (\d+) \* d\.gross_charge', fl)
    claim(m and m3, 'the implausible-price rule (5% of peers; contract more than 3x list) as stated on the page')
    P['RULE_PCT'] = f'{pct(float(m.group(1)), 1)}%'
    P['RULE_X'] = num_word(int(m3.group(1)))

    # dead links among hospitals in scope
    dead = hosp[hosp.status == 'dead_link'].name.tolist()
    P['DEAD_ITEM_HTML'] = ''.join(
        f'    <li><strong>{html.escape(n)} isn\u2019t included.</strong> The link to its price file was dead when '
        f'checked.</li>' for n in dead)

    # hand checks
    spot_total = spot_match = 0
    for pth in sorted((B / 'spotcheck').glob('*.csv')):
        with open(pth, newline='') as fh:
            rd = csv.DictReader(fh)
            if 'raw_file_result' not in (rd.fieldnames or []):
                continue
            for r in rd:
                spot_total += 1
                spot_match += r['raw_file_result'].strip().lower().startswith('match')
    P['N_SPOT'] = str(spot_total)
    P['N_SPOT_MATCH'] = str(spot_match)
    warnings = []
    if spot_match < spot_total:
        warnings.append(f'hand checks: {spot_match} of {spot_total} recorded as a match; the page says how many matched')
    rep = (B / 'verify/report.md').read_text() if (B / 'verify/report.md').exists() else ''
    mm = re.search(r'Not compared: ([^\n]*)', rep)
    if not rep or (mm and mm.group(1).strip(' .')):
        warnings.append('verify/report.md does not cover every hospital (' + (mm.group(1)[:90] if mm else 'missing')
                        + '): rerun verify/verify.py before publishing; the page says every row was re-derived')
    # count the verifier's per-hospital table (one row per file), not its 'Hospitals compared' headline, which skips a
    # file with no rows for these procedures (Abrazo Scottsdale)
    sec = rep.split('## Per-hospital match table')[1].split('\n## ')[0] if '## Per-hospital match table' in rep else ''
    n_ver = sum(1 for l in sec.splitlines() if re.match(r'^\| [0-9A-Z]', l) and not l.startswith('| ccn'))
    if n_ver < int(P['N_FILES']):
        warnings.append(f'verify/report.md covers {n_ver} files; there are {P["N_FILES"]} now')

    # ================= data files =================
    DATA.mkdir(parents=True, exist_ok=True)
    clean = lambda d: {k: v for k, v in d.items() if not k.startswith('_')}
    chart = {
        'note': 'Built by build.py from the hospitals\' machine-readable price files. Prices in US dollars. '
                'c = commercial (median across commercial plans), k = discounted cash price, g = gross (list) charge, '
                'cx/kx = price divided by the median hospital\'s price for that procedure.',
        'file_dates': [dates[0], dates[-1]],
        'systems': [{'system': s, 'name': SYSNAME.get(s, s), 'slot': sidx[s] + 1} for s in sys_order],
        'procedures': pmeta,
        'hospitals': hlist,
        'rows': rows,
        'spread': [clean(d) for d in spread],
        'cash_share': cash_share,
    }
    (DATA / 'prices.json').write_text(json.dumps(chart, ensure_ascii=False, separators=(',', ':')) + '\n')

    summ = t.assign(procedure_full=t.code.map(lambda c: pname.get(c, '')), code_type=t.code.map(lambda c: ctype.get(c, '')))
    summ = summ[['short', 'procedure_full', 'code_type', 'code', 'hospital', 'system', 'commercial', 'cash', 'gross']] \
        .rename(columns={'short': 'procedure', 'commercial': 'commercial_median', 'cash': 'cash_price',
                         'gross': 'list_price'}).sort_values(['procedure', 'hospital'])
    for c in ['commercial_median', 'cash_price', 'list_price']:
        summ[c] = summ[c].map(lambda v: '' if pd.isna(v) else f'{rhu(v, 2)}')
    buf = io.StringIO()
    summ.to_csv(buf, index=False, lineterminator='\n')
    sum_path = DATA / 'hospital-prices-summary.csv'
    sum_path.write_text(buf.getvalue())

    raw = (B / 'out/prices.csv').read_bytes()
    n_extract = raw.count(b'\n') - 1
    readme = f"""Phoenix-area hospital prices: full extract
{URL}

prices.csv holds every price line pulled from the hospitals' machine-readable price files for the procedures on
the page ({n_extract:,} rows). It is the raw extract: it still includes professional-fee rows, rows with modifiers,
non-commercial plans, $1.00 placeholder rates, per-diem rates, implausible values, Abrazo Surprise Hospital
(a copy of Abrazo Arrowhead Campus's list), and the global childbirth codes CPT 59400 and 59510, which the page
replaces with diagnosis groups MS-DRG 807 and 788. The page's rules for which rows count are under
"What these numbers are, and aren't" and "How it was made".

Columns follow the CMS hospital price transparency template: negotiated_dollar / negotiated_percentage /
negotiated_algorithm are the payer-specific rate; gross_charge is the list price; discounted_cash is the cash
price; source_file and source_locator point to the line in the hospital's own file. file_last_updated is the
date the hospital's file gives for itself.

Hospital files dated {dates[0]} to {dates[-1]}. Compiled by Erik Bixby, erikbixby.com.

License: Creative Commons Attribution 4.0 (CC BY 4.0), https://creativecommons.org/licenses/by/4.0/
Use it for anything, commercial included; credit "Erik Bixby, erikbixby.com".
"""
    zpath = DATA / 'hospital-prices-extract.zip'
    stamp = tuple(int(x) for x in dates[-1].split('-')) + (0, 0, 0)
    with zipfile.ZipFile(zpath, 'w') as z:
        for name, data in (('README.txt', readme.encode()), ('prices.csv', raw)):
            zi = zipfile.ZipInfo(name, date_time=stamp)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data, compresslevel=9)
    P['SUMMARY_KB'] = f'{rhu(sum_path.stat().st_size / 1024):,} KB'
    P['SUMMARY_ROWS'] = f'{len(summ):,}'
    P['EXTRACT_MB'] = f'{rhu(zpath.stat().st_size / 1e6, 1)} MB'
    P['EXTRACT_ROWS'] = f'{n_extract:,}'

    # ================= share image =================
    og_ok = make_og(t, sidx, N_H)

    # ================= head: description + JSON-LD =================
    P['META_DESCRIPTION'] = (f"{N_H} Phoenix-area hospitals' own price files, compared: insurers' rate for the same "
                             f"head CT runs {P['CT_LO']} to {P['CT_HI']}, and whether cash beats insurance depends on "
                             f"the hospital system. Interactive charts and the data.")
    P['OG_DESCRIPTION'] = (f"The same head CT: {P['CT_LO']} at one Phoenix-area hospital, {P['CT_HI']} at another. "
                           f"{N_H} hospitals, {N_P} procedures, from their own price files.")
    P['OG_IMAGE'] = SITE + '/og-hospital-prices.png' if og_ok else SITE + '/og.png'
    person = {'@type': 'Person', '@id': SITE + '/#erik', 'name': 'Erik Bixby', 'url': SITE + '/'}
    article = {'@type': 'Article', '@id': URL + '#article', 'headline': HEADLINE, 'description': P['META_DESCRIPTION'],
               'url': URL, 'mainEntityOfPage': URL, 'image': P['OG_IMAGE'], 'inLanguage': 'en-US',
               'author': person, 'publisher': {'@id': SITE + '/#business', '@type': 'ProfessionalService',
                                               'name': 'Erik Bixby', 'url': SITE + '/'},
               'isPartOf': {'@id': SITE + '/#site'}, 'about': {'@id': URL + '#dataset'}}
    if PUBLISHED:
        article['datePublished'] = PUBLISHED + 'T00:00:00-07:00'   # Google wants a time and zone (Phoenix, no DST)
        modified = max([PUBLISHED] + [d for d, _ in CORRECTIONS])
        article['dateModified'] = modified + 'T00:00:00-07:00'
    dataset = {'@type': 'Dataset', '@id': URL + '#dataset',
               'name': 'Phoenix-area hospital prices for common procedures',
               'description': (f"Commercial negotiated rates (median across each hospital's commercial plans), "
                               f"discounted cash prices and list prices for {N_P} procedures at {N_H} hospitals in "
                               f"Maricopa County, Arizona, taken from each hospital's machine-readable price file "
                               f"under the federal hospital price transparency rule."),
               'url': URL, 'creator': person, 'temporalCoverage': f'{dates[0]}/{dates[-1]}', 'dateModified': dates[-1],
               'spatialCoverage': {'@type': 'Place', 'name': 'Maricopa County, Arizona'},
               'keywords': ['hospital prices', 'price transparency', 'Phoenix', 'Arizona', 'negotiated rates',
                            'cash prices'],
               'isAccessibleForFree': True,
               'license': 'https://creativecommons.org/licenses/by/4.0/',
               'distribution': [
                   {'@type': 'DataDownload', 'encodingFormat': 'text/csv', 'name': 'Summary: one row per hospital and procedure',
                    'contentUrl': URL + 'data/hospital-prices-summary.csv'},
                   {'@type': 'DataDownload', 'encodingFormat': 'application/zip', 'name': 'Full extract (CSV in a zip)',
                    'contentUrl': URL + 'data/hospital-prices-extract.zip'}]}
    P['JSONLD_HTML'] = json.dumps({'@context': 'https://schema.org', '@graph': [article, dataset]},
                                  ensure_ascii=False, indent=1).replace('</', '<\\/')
    P['HEADLINE'] = HEADLINE

    # ================= fill the template =================
    tpl = (PUB / 'template.html').read_text()
    used = set(re.findall(r'\{\{([A-Z0-9_]+)\}\}', tpl))
    unknown = used - set(P)
    if unknown:
        sys.exit(f'template.html uses placeholders build.py does not set: {sorted(unknown)}')

    def fill(mo):
        k = mo.group(1)
        return P[k] if k.endswith('_HTML') else html.escape(P[k], quote=True)

    page = re.sub(r'\{\{([A-Z0-9_]+)\}\}', fill, tpl)
    assert '{{' not in page
    js = (PUB / 'charts.js').read_text()
    assert '</script' not in js.lower() and page.count('/*CHARTS*/') == 1
    page = page.replace('/*CHARTS*/', js.rstrip('\n'))
    if with_claim:
        page = add_refresh_claim(page)
    OUT.mkdir(exist_ok=True)
    (OUT / 'index.html').write_text(page)

    # ================= report =================
    print(f'{"placeholder":<22} value')
    print('-' * 100)
    for k in sorted(used):
        v = P[k]
        if k.endswith('_HTML'):
            v = f'<{len(v):,} chars of generated HTML>'
        print(f'{k:<22} {v}')
    print('-' * 100)
    print(f'wrote {OUT / "index.html"}, {DATA}/ (prices.json, summary csv, extract zip)'
          + (', og-hospital-prices.png' if og_ok else ''))
    for w in warnings:
        print('WARNING (publish gate):', w)


HEADLINE = 'Same procedure, different Phoenix hospital, very different price'

# ---------- --claim: the "checked every month" strip and the update log ----------
RUNLOG = B / 'refresh' / 'runlog.jsonl'
# The only outcomes the page shows, each a fixed sentence: a no-change month (the job commits it by itself) and a
# change Erik published. Failed, waiting, auto-held and Erik-held runs never reach the page (a Hold changes nothing
# public).
OUTCOME_TEXT = {
    'no_change': 'no prices changed.',
    'published': 'the new prices were re-checked and published {published}.',
}


# Corrections to figures already published, shown in the update log (--claim) among the run lines, newest first.
# Fixed historical text: its figures were checked against the before and after summaries when it was written, and a
# later price change must not rewrite what a correction said, so they are not re-derived here.
CORRECTIONS = [
    ('2026-12-25', 'corrected. One UnitedHealthcare Medicaid plan at the five Abrazo hospitals had been counted as '
                   'commercial; the typical insurer price for the three scopes there rose 5\u201322%. No headline '
                   'figure changed.'),
]


def read_runlog(path=RUNLOG):
    """Run records of the monthly refresh job, oldest first (dry runs are never written here)."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def files_phrase(names):
    n = len(names)
    word = 'file' if n == 1 else 'files'
    if n == 0:
        return ''
    if n <= 3:
        return f'{num_word(n)} {word} changed ({join_and(names)})'
    return f'{num_word(n)} {word} changed'


def runlog_line(r):
    """One plain-English line per run."""
    when = f'<time datetime="{html.escape(r["checked_on"])}">{nice_date(r["checked_on"])}</time>'
    n = int(r['files_checked'])
    text = f'checked {n} hospital price files; '
    changed = r.get('files_changed') or []
    if changed:
        text += files_phrase(changed) + '; '
    text += OUTCOME_TEXT[r['outcome']].format(published=nice_date(r['published_on']) if r.get('published_on') else '')
    gone = r.get('files_unavailable') or []
    if gone:
        text += (f' {num_word(len(gone)).capitalize()} file{"" if len(gone) == 1 else "s"} couldn\u2019t be fetched '
                 f'({join_and(gone)}); the page keeps the last good data.')
    return f'{when}: {html.escape(text, quote=False)}'


def add_refresh_claim(page, records=None):
    """Insert the strip after the byline and the update log before the end of the article."""
    records = [r for r in (read_runlog() if records is None else records) if r['outcome'] in OUTCOME_TEXT]
    claim(records, 'the page says when it was last checked (--claim needs at least one completed run)')
    last = max(r['checked_on'] for r in records)
    # "prices last changed" moves when a published run or correction moved a figure (not for a downloads-only refresh)
    pub = [r['published_on'] for r in records if r['outcome'] == 'published' and r.get('published_on')
           and r.get('figures_moved', True)]
    corr_dates = [d for d, _ in CORRECTIONS]
    changed = max(pub + corr_dates) if (pub or corr_dates) else PUBLISHED
    claim(changed, 'the page says when its prices last changed (needs PUBLISHED or a published run)')
    strip = ('<p class="byline" id="checked"><span>Checked every month by a scheduled job</span>'
             f'<span>Last checked <time datetime="{last}">{nice_date(last)}</time></span>'
             f'<span>Prices last changed <time datetime="{changed}">{nice_date(changed)}</time></span>'
             '<span><a href="#updates">What changed</a></span></p>')
    entries = [(r['checked_on'], runlog_line(r)) for r in records]
    entries += [(d, f'<time datetime="{d}">{nice_date(d)}</time>: {html.escape(t, quote=False)}') for d, t in CORRECTIONS]
    items = '\n'.join(f'    <li>{e}</li>' for _, e in sorted(entries, key=lambda e: e[0], reverse=True))
    log = ('  <h2 class="section" id="updates">Update log</h2>\n'
           '  <p>A scheduled job re-checks every hospital\u2019s price file once a month. When a file changes, its '
           'prices are extracted twice, re-verified against the raw file, and published only after a person reviews '
           'what moved.</p>\n'
           f'  <ul>\n{items}\n  </ul>\n')
    assert page.count('<p class="byline">') == 1 and page.count('  </article>') == 1
    i = page.index('</p>', page.index('<p class="byline">')) + len('</p>')
    page = page[:i] + '\n  ' + strip + page[i:]
    return page.replace('  </article>', log + '  </article>')


def make_og(t, sidx, n_h):
    """1200x630 share card: the headline and one strip of head CT dots (log scale), in the site's colors."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return False
    fonts = Path('/usr/share/fonts/truetype/liberation')
    try:
        serif = ImageFont.truetype(str(fonts / 'LiberationSerif-Bold.ttf'), 58)
        sans = ImageFont.truetype(str(fonts / 'LiberationSans-Regular.ttf'), 28)
        sans_b = ImageFont.truetype(str(fonts / 'LiberationSans-Bold.ttf'), 28)
        small = ImageFont.truetype(str(fonts / 'LiberationSans-Regular.ttf'), 22)
    except OSError:
        return False
    import math
    W, H = 1200, 630
    bg, ink, muted, rule, accent = '#f6f1e7', '#1c211f', '#5d6661', '#d9d1c0', '#1f5c50'
    colors = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
    im = Image.new('RGB', (W, H), bg)
    d = ImageDraw.Draw(im)
    x0 = 72
    d.text((x0, 64), 'Erik Bixby', font=sans_b, fill=ink)
    d.text((x0, 112), 'Same procedure,', font=serif, fill=ink)
    d.text((x0, 178), 'different Phoenix hospital,', font=serif, fill=ink)
    d.text((x0, 244), 'very different price.', font=serif, fill=ink)
    g = t[(t.short == 'Head CT') & (t.commercial > 0)].sort_values(['commercial', 'hospital'])
    lo, hi = g.commercial.min(), g.commercial.max()
    a, b = math.log(lo / 1.15), math.log(hi * 1.15)
    L, R, Y, rad, step = x0 + 12, W - x0 - 12, 488, 8, 16
    X = lambda v: L + (math.log(v) - a) / (b - a) * (R - L)
    d.text((x0, 314), f"Head CT, what insurers pay each of {len(g)} hospitals: {money(lo)} to {money(hi)}",
           font=sans, fill=muted)
    d.line([(L, Y + rad + 4), (R, Y + rad + 4)], fill=rule, width=2)
    for v in [100, 200, 500, 1000, 2000]:
        if lo / 1.15 < v < hi * 1.15:
            d.line([(X(v), Y + rad + 4), (X(v), Y + rad + 12)], fill=rule, width=2)
            lab = f'${v:,}'
            w = d.textlength(lab, font=small)
            d.text((X(v) - w / 2, Y + rad + 16), lab, font=small, fill=muted)
    lanes = []                      # one-sided beeswarm: a dot goes up a lane until it clears its neighbours
    for r in g.itertuples():
        cx = X(r.commercial)
        k = 0
        while k < len(lanes) and cx - lanes[k] < 2 * rad + 1:
            k += 1
        if k == len(lanes):
            lanes.append(-1e9)
        lanes[k] = cx
        c = colors[sidx.get(r.system, 0) % len(colors)]
        cy = Y - k * step
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=c, outline=bg, width=2)
    d.line([(x0, 548), (W - x0, 548)], fill=rule, width=2)
    d.text((x0, 566), 'erikbixby.com/hospital-prices', font=sans_b, fill=accent)
    tail = 'From the hospitals’ own price files'
    d.text((W - x0 - d.textlength(tail, font=sans), 566), tail, font=sans, fill=muted)
    im.save(PUB / 'og-hospital-prices.png', optimize=True)
    return True


if __name__ == '__main__':
    try:
        build(with_claim='--claim' in sys.argv[1:])
    except CopyCheck as e:
        sys.exit('STOPPED: ' + str(e))
