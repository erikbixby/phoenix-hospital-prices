#!/usr/bin/env python3
"""Third, parser-free cross-check: count raw-text occurrences of each procedure code with a CPT/HCPCS/MS-DRG
type label, per file, by regex over physical lines (CSV) or the raw byte stream (JSON), and compare with the
number of distinct source rows/items verify.py matched. Different method, same question: did both parsers see
every row that carries one of our codes? Usage: python3 -I verify/crosscheck_grep.py"""
import collections
import csv
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
procs = [(r['code_type'], r['code']) for r in csv.DictReader(open(os.path.join(ROOT, 'procedures.csv')))]
cpt = '|'.join(c for t, c in procs if t != 'MS-DRG')
drg = '|'.join(c for t, c in procs if t == 'MS-DRG')
# CSV: a code field followed directly by its type field (the v3 code|N, code|N|type pairs are adjacent)
csv_re = re.compile(r'(?:^|,)"?\s*(%s)\s*"?,"?\s*(CPT|HCPCS)\s*"?(?=,|$)|(?:^|,)"?0*(%s)"?,"?MS-DRG"?(?=,|$)' % (cpt, drg), re.I)
json_re = re.compile(r'\{\s*"code"\s*:\s*"\s*(%s)\s*"\s*,\s*"type"\s*:\s*"(CPT|HCPCS)"\s*\}|\{\s*"code"\s*:\s*"0*(%s)"\s*,\s*"type"\s*:\s*"MS-DRG"\s*\}' % (cpt, drg), re.I)

bad = 0
for meta in sorted(f for f in os.listdir(os.path.join(HERE, 'extract')) if f.endswith('.meta.json')):
    m = json.load(open(os.path.join(HERE, 'extract', meta)))
    ccn, path = m['ccn'], os.path.join(ROOT, m['path'])
    ours = collections.defaultdict(set)
    for r in csv.DictReader(open(os.path.join(HERE, 'extract', ccn + '.csv'), newline='')):
        loc = r['locator']
        key = loc.split(' [')[0] if loc.startswith('line') else loc.split('.standard_charges')[0]
        ours[r['code']].add(key)
    raw = collections.Counter()
    if m['layout'] == 'json':
        with open(path, encoding='utf-8', errors='replace') as f:
            tail = ''
            while True:
                chunk = f.read(1 << 22)
                if not chunk:
                    break
                buf = tail + chunk
                cut = buf.rfind('}')  # code objects are flat; never split one
                for mm in json_re.finditer(buf, 0, cut + 1):
                    raw[mm.group(1) or mm.group(3)] += 1
                tail = buf[cut + 1:]
    else:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in f:
                codes = {mm.group(1) or mm.group(3) for mm in csv_re.finditer(line)}
                for c in codes:
                    raw[c] += 1
    diffs = {c: (raw.get(c, 0), len(ours.get(c, ()))) for c in set(raw) | set(ours) if raw.get(c, 0) != len(ours.get(c, ()))}
    bad += bool(diffs)
    print(f"{ccn:13s} {m['layout']:5s} raw-text rows/items with our codes={sum(raw.values()):6d} "
          f"parsed={sum(len(v) for v in ours.values()):6d} {'OK' if not diffs else 'DIFF ' + str(diffs)}")
print('files with differences:', bad)
