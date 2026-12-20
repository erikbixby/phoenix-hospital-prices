"""Draw the hand spot-check sample: 20 rows of out/prices.csv, seed fixed.
16 random (at most one per hospital, facility rows without modifiers, with a dollar price), plus 4 forced
rows behind the page's sharpest claims as drafted on 2026-12-19 (their labels are kept as written; REPORT.md says
how each was resolved). With --only CCN: N random rows from that hospital and no forced rows.
Refuses to overwrite an existing --out file (the committed samples are filled in by hand); --force overrides.
Run from the repo root: python3 spotcheck/sample.py [--only CCN] [--n N] [--out FILE] [--force]"""
import csv, os, random, argparse, sys
ap = argparse.ArgumentParser(); ap.add_argument('--only'); ap.add_argument('--n', type=int, default=16)
ap.add_argument('--out', default='spotcheck/sample.csv'); ap.add_argument('--seed', type=int, default=20261219)
ap.add_argument('--force', action='store_true', help='overwrite --out if it exists')
a = ap.parse_args()
if os.path.exists(a.out) and not a.force:
    sys.exit(f'{a.out} exists (it holds hand-recorded results); pass --out NEW_FILE, or --force to overwrite it')
rows = [r for r in csv.DictReader(open('out/prices.csv')) if r['billing_class'].lower() in ('facility', '') and not r['modifiers']
        and (r['negotiated_dollar'] or r['discounted_cash'])
        and not r['hospital'].startswith('Abrazo Surprise')]  # left out of the page (copy of Arrowhead's list)
if a.only: rows = [r for r in rows if r['ccn'] == a.only]
rnd = random.Random(a.seed)
by = {}
for r in rows: by.setdefault(r['hospital'], []).append(r)
pick = []
if a.only:
    pick = rnd.sample(rows, min(a.n, len(rows)))
else:
    for h in rnd.sample(sorted(by), min(a.n, len(by))): pick.append(('random', rnd.choice(by[h])))
    def first(f):
        c = [r for r in rows if f(r)]; return rnd.choice(c) if c else None
    forced = [
        ('claim: Abrazo head CT cash ~50x commercial', first(lambda r: r['system'].startswith('Abrazo') and r['code'] == '70450' and r['discounted_cash'])),
        ('claim: Abrazo metabolic panel cash vs $9.50', first(lambda r: r['system'].startswith('Abrazo') and r['code'] == '80053' and r['discounted_cash'])),
        ("claim: St. Joseph's C-section highest (DRG 788)", first(lambda r: r['hospital'].startswith("St. Joseph") and r['code'] == '788' and r['negotiated_dollar'])),
        ("claim: Phoenix Children's lab panel top ($254)", first(lambda r: r['hospital'].startswith('Phoenix Children') and r['code'] in ('80053', '80048') and r['negotiated_dollar'])),
    ]
    pick += [f for f in forced if f[1]]
    pick = [(w, r) for w, r in pick]
if a.only: pick = [('random', r) for r in pick]
cols = ['id', 'why', 'ccn', 'hospital', 'code_type', 'code', 'description_in_file', 'setting', 'payer_name', 'plan_name',
        'negotiated_dollar', 'gross_charge', 'discounted_cash', 'file_last_updated', 'source_file', 'source_locator']
with open(a.out, 'w', newline='') as f:
    w = csv.DictWriter(f, cols + ['raw_file_result', 'estimator_result', 'notes'], extrasaction='ignore'); w.writeheader()
    for i, (why, r) in enumerate(pick, 1): w.writerow({**r, 'id': i, 'why': why})
print(len(pick), 'rows ->', a.out)
