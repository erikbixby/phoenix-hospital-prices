#!/usr/bin/env python3
"""Independent check of out/prices.csv, recomputed straight from the raw CMS price-transparency files.

Written without reading src/ or tests/ (the extractor's code). Parsers follow the CMS v3 templates
(tall CSV, wide CSV, JSON) and what the files themselves contain.

Usage (run with -I; the raw files are untrusted data):
    python3 -I verify/verify.py                 # extract every hospital whose file is present (cached), then diff
    python3 -I verify/verify.py --only 030103   # (re)extract one hospital (e.g. after re-downloading its file), then diff all
    python3 -I verify/verify.py --force         # re-extract everything
    python3 -I verify/verify.py --diff-only     # just redo the diff from verify/extract/
Heavy runs: systemd-run --user --scope -p MemoryMax=4G -p MemorySwapMax=0 nice -n 19 ionice -c3 python3 -I ...

Only the standard library is used: JSON files are streamed item by item with json.JSONDecoder.raw_decode
(numbers kept as their literal text), CSVs with the csv module. Nothing is loaded whole.
"""
import argparse
import collections
import csv
import hashlib
import json
import os
import re
import sys
import time
from decimal import Decimal, InvalidOperation
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXTRACT_DIR = os.path.join(HERE, 'extract')
csv.field_size_limit(2**31 - 1)

REC_FIELDS = ['ccn', 'proc_code_type', 'code', 'file_code_type', 'file_code', 'description', 'setting',
              'billing_class', 'modifiers', 'payer_name', 'plan_name', 'methodology', 'negotiated_dollar',
              'negotiated_percentage', 'negotiated_algorithm', 'median_amount', 'p10', 'p90', 'count',
              'gross_charge', 'discounted_cash', 'min_negotiated', 'max_negotiated', 'locator']

# file code-type labels accepted for each procedures.csv code_type. CPT codes are HCPCS Level I, and several
# files label CPT codes "HCPCS", so both labels count for a CPT procedure. Every match records the label used.
ACCEPT = {'CPT': {'CPT', 'HCPCS'}, 'HCPCS': {'HCPCS', 'CPT'}, 'MS-DRG': {'MS-DRG'}}


def norm_code(code_type, code):
    c = (code or '').strip()
    if code_type == 'MS-DRG':
        c = c.lstrip('0') or c
    return c.upper()


def load_procedures():
    procs = []
    with open(os.path.join(ROOT, 'procedures.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            procs.append((r['code_type'].strip(), r['code'].strip()))
    return procs


def build_matcher(procs):
    by_code = collections.defaultdict(list)  # normalized code -> [(proc_type, proc_code)]
    for t, c in procs:
        by_code[norm_code(t, c)].append((t, c))
    cpts = '|'.join(c for t, c in procs if t != 'MS-DRG')
    drgs = '|'.join(c for t, c in procs if t == 'MS-DRG')
    # a code we did NOT count that is our code exactly (any type label), or our CPT with a modifier glued on
    near_re = re.compile(r'^(?:(?:%s)(?:[-\s]?[A-Z0-9]{2})?|0*(?:%s))$' % (cpts, drgs), re.I)
    return by_code, near_re


class Matcher:
    def __init__(self, procs):
        self.by_code, self.near_re = build_matcher(procs)
        self.near = collections.Counter()   # (file_type, file_code, reason) -> n

    def match(self, codes):
        """codes: list of (code, type) from one row/item. Returns {(proc_type, proc_code): (file_type, file_code)}."""
        out = {}
        miss = []
        for code, typ in codes:
            code = (code or '').strip()
            typ_u = (typ or '').strip().upper()
            if not code:
                continue
            hit = False
            for cand_type in ('MS-DRG', 'CPT'):
                for pt, pc in self.by_code.get(norm_code(cand_type, code), ()):
                    if typ_u in ACCEPT[pt]:
                        out.setdefault((pt, pc), (typ_u, code))
                        hit = True
            if not hit and self.near_re.match(code):
                miss.append((typ_u, code))
        if not out:  # only rows/items that matched nothing: log candidates for the report
            for m in miss:
                self.near[m] += 1
        return out


# ----------------------------------------------------------------------------------------------- CSV (tall/wide)
def norm_header(h):
    h = (h or '').strip().lstrip('﻿').strip().lower()
    return re.sub(r'\s*\|\s*', '|', h)


def parse_csv(path, ccn, matcher, writer, stats):
    with open(path, newline='', encoding='utf-8-sig', errors='surrogateescape') as f:
        rd = csv.reader(f)
        meta_h = next(rd)
        meta_v = next(rd)
        meta = {norm_header(k): v for k, v in zip(meta_h, meta_v) if k.strip()}
        stats['last_updated_on'] = meta.get('last_updated_on', '')
        stats['version'] = meta.get('version', '')
        stats['hospital_name'] = meta.get('hospital_name', '')
        stats['location_name'] = meta.get('location_name', '')
        raw_header = next(rd)
        header = [norm_header(h) for h in raw_header]
        idx = {h: i for i, h in enumerate(header) if h}
        # payer and plan names in a wide header keep the file's own letter case (only the field keywords are matched
        # case-insensitively); lowercasing them would make every Wickenburg row a false mismatch
        keep_case = lambda i: re.sub(r'\s*\|\s*', '|', (raw_header[i] or '').strip().lstrip('\ufeff').strip()).split('|')
        code_slots = []
        n = 1
        while f'code|{n}' in idx:
            code_slots.append((idx[f'code|{n}'], idx.get(f'code|{n}|type')))
            n += 1
        wide_cols = collections.defaultdict(dict)  # (payer, plan) -> {field: col}
        for h, i in idx.items():
            parts = h.split('|')
            kc = keep_case(i)
            if len(kc) == len(parts):
                parts = [parts[0]] + kc[1:3] + parts[3:]
            if parts[0] in ('standard_charge', 'estimated_amount', 'median_amount', '10th_percentile',
                            '90th_percentile', 'count', 'additional_payer_notes') and len(parts) >= 3 \
                    and h not in ('standard_charge|negotiated_dollar',):
                if parts[0] == 'standard_charge' and len(parts) == 4:
                    wide_cols[(parts[1], parts[2])][parts[3]] = i
                elif parts[0] != 'standard_charge' and len(parts) == 3:
                    wide_cols[(parts[1], parts[2])][parts[0]] = i
        wide = bool(wide_cols) and 'payer_name' not in idx
        stats['layout'] = 'wide' if wide else 'tall'
        stats['code_slots'] = len(code_slots)
        stats['header'] = header

        def g(row, name):
            i = idx.get(name)
            return row[i].strip() if i is not None and i < len(row) else ''

        prev_line = rd.line_num
        rows = payer_rows = 0
        for row in rd:
            start = prev_line + 1
            prev_line = rd.line_num
            if not row or (len(row) == 1 and not row[0].strip()):
                continue
            rows += 1
            if not wide and g(row, 'payer_name'):
                payer_rows += 1
            codes = [(row[ci] if ci < len(row) else '', row[ti] if ti is not None and ti < len(row) else '')
                     for ci, ti in code_slots]
            hits = matcher.match(codes)
            if not hits:
                continue
            base = dict(description=g(row, 'description'), setting=g(row, 'setting'),
                        billing_class=g(row, 'billing_class'), modifiers=g(row, 'modifiers'),
                        gross_charge=g(row, 'standard_charge|gross'),
                        discounted_cash=g(row, 'standard_charge|discounted_cash'),
                        min_negotiated=g(row, 'standard_charge|min'), max_negotiated=g(row, 'standard_charge|max'))
            recs = []
            if not wide:
                recs.append(dict(base, payer_name=g(row, 'payer_name'), plan_name=g(row, 'plan_name'),
                                 methodology=g(row, 'standard_charge|methodology'),
                                 negotiated_dollar=g(row, 'standard_charge|negotiated_dollar'),
                                 negotiated_percentage=g(row, 'standard_charge|negotiated_percentage'),
                                 negotiated_algorithm=g(row, 'standard_charge|negotiated_algorithm'),
                                 median_amount=g(row, 'median_amount'), p10=g(row, '10th_percentile'),
                                 p90=g(row, '90th_percentile'), count=g(row, 'count'), locator=f'line {start}'))
            else:
                for (payer, plan), cols in wide_cols.items():
                    v = {k: (row[i].strip() if i < len(row) else '') for k, i in cols.items()}
                    if not any(v.get(k) for k in ('negotiated_dollar', 'negotiated_percentage', 'negotiated_algorithm')):
                        continue
                    recs.append(dict(base, payer_name=payer, plan_name=plan, methodology=v.get('methodology', ''),
                                     negotiated_dollar=v.get('negotiated_dollar', ''),
                                     negotiated_percentage=v.get('negotiated_percentage', ''),
                                     negotiated_algorithm=v.get('negotiated_algorithm', ''),
                                     median_amount=v.get('median_amount', ''), p10=v.get('10th_percentile', ''),
                                     p90=v.get('90th_percentile', ''), count=v.get('count', ''),
                                     locator=f'line {start} [{payer}|{plan}]'))
                if not recs:
                    recs.append(dict(base, payer_name='', plan_name='', methodology='', negotiated_dollar='',
                                     negotiated_percentage='', negotiated_algorithm='', median_amount='', p10='',
                                     p90='', count='', locator=f'line {start}'))
            for (pt, pc), (ft, fc) in hits.items():
                for r in recs:
                    writer.writerow(dict(r, ccn=ccn, proc_code_type=pt, code=pc, file_code_type=ft, file_code=fc))
                    stats['matched_records'] += 1
        stats['rows'] = rows
        stats['payer_entries'] = payer_rows


# ----------------------------------------------------------------------------------------------- JSON
def iter_json_array(path, key):
    """Yield (prefix_text, None) once, then (index, item) for each element of the top-level array `key`.
    Streams: keeps a rolling buffer, decodes one element at a time. Numbers stay literal strings."""
    dec = json.JSONDecoder(parse_float=str, parse_int=str)
    needle = '"%s"' % key
    with open(path, 'r', encoding='utf-8-sig', errors='surrogateescape') as f:
        buf = ''
        while needle not in buf:
            chunk = f.read(1 << 20)
            if not chunk:
                raise ValueError(f'{key} not found')
            buf += chunk
        k = buf.index(needle)
        yield buf[:k], None
        pos = k + len(needle)
        eof = False

        def need(p):
            nonlocal buf, eof
            while p >= len(buf) and not eof:
                c = f.read(1 << 20)
                if not c:
                    eof = True
                buf += c

        def skip_ws(p):
            while True:
                need(p)
                if p >= len(buf):
                    return p
                if buf[p] in ' \t\r\n':
                    p += 1
                else:
                    return p
        pos = skip_ws(pos)
        assert buf[pos] == ':', 'expected :'
        pos = skip_ws(pos + 1)
        assert buf[pos] == '[', 'expected ['
        pos += 1
        i = 0
        while True:
            pos = skip_ws(pos)
            if buf[pos] == ',':
                pos = skip_ws(pos + 1)
            if buf[pos] == ']':
                return
            while True:
                try:
                    item, end = dec.raw_decode(buf, pos)
                    # a number/str at the very end of the buffer might be truncated; objects are self-delimiting
                    break
                except json.JSONDecodeError:
                    if eof:
                        raise
                    c = f.read(1 << 22)
                    if not c:
                        eof = True
                    buf += c
            yield i, item
            i += 1
            pos = end
            if pos > (1 << 22):
                buf = buf[pos:]
                pos = 0


def s(v):
    if v is None:
        return ''
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, list):
        return '|'.join(s(x) for x in v)
    return str(v).strip()


def parse_json(path, ccn, matcher, writer, stats):
    seq = hashlib.sha256()
    items = payer_entries = 0
    keys_item, keys_sc, keys_p = collections.Counter(), collections.Counter(), collections.Counter()
    for i, item in iter_json_array(path, 'standard_charge_information'):
        if item is None:
            pre = i
            for fld in ('last_updated_on', 'version', 'hospital_name'):
                m = re.search(r'"%s"\s*:\s*"([^"]*)"' % fld, pre)
                stats[fld] = m.group(1) if m else ''
            m = re.search(r'"location_name"\s*:\s*(\[[^\]]*\]|"[^"]*")', pre)
            stats['location_name'] = m.group(1) if m else ''
            continue
        items += 1
        seq.update(json.dumps(item, sort_keys=True).encode('utf-8', 'surrogateescape'))
        keys_item.update(item.keys())
        codes = [(c.get('code'), c.get('type')) for c in item.get('code_information') or []]
        hits = matcher.match(codes)
        for j, sc in enumerate(item.get('standard_charges') or []):
            keys_sc.update(sc.keys())
            pis = sc.get('payers_information') or []
            payer_entries += len(pis)
            for p in pis:
                keys_p.update(p.keys())
            if not hits:
                continue
            base = dict(description=s(item.get('description')), setting=s(sc.get('setting')),
                        billing_class=s(sc.get('billing_class', item.get('billing_class'))),
                        modifiers=s(sc.get('modifier_code', sc.get('modifiers', item.get('modifier_code', item.get('modifiers'))))),
                        gross_charge=s(sc.get('gross_charge')), discounted_cash=s(sc.get('discounted_cash')),
                        min_negotiated=s(sc.get('minimum')), max_negotiated=s(sc.get('maximum')))
            recs = []
            for k, p in enumerate(pis):
                recs.append(dict(base, payer_name=s(p.get('payer_name')), plan_name=s(p.get('plan_name')),
                                 methodology=s(p.get('methodology')),
                                 negotiated_dollar=s(p.get('standard_charge_dollar')),
                                 negotiated_percentage=s(p.get('standard_charge_percentage')),
                                 negotiated_algorithm=s(p.get('standard_charge_algorithm')),
                                 median_amount=s(p.get('median_amount')), p10=s(p.get('10th_percentile')),
                                 p90=s(p.get('90th_percentile')), count=s(p.get('count')),
                                 locator=f'standard_charge_information[{i}].standard_charges[{j}].payers_information[{k}]'))
            if not pis:
                recs.append(dict(base, payer_name='', plan_name='', methodology='', negotiated_dollar='',
                                 negotiated_percentage='', negotiated_algorithm='', median_amount='', p10='', p90='',
                                 count='', locator=f'standard_charge_information[{i}].standard_charges[{j}]'))
            for (pt, pc), (ft, fc) in hits.items():
                for r in recs:
                    writer.writerow(dict(r, ccn=ccn, proc_code_type=pt, code=pc, file_code_type=ft, file_code=fc))
                    stats['matched_records'] += 1
    stats.update(rows=items, payer_entries=payer_entries, items_sha256=seq.hexdigest(), layout='json',
                 keys_item=dict(keys_item), keys_standard_charges=dict(keys_sc), keys_payers=dict(keys_p))


# ----------------------------------------------------------------------------------------------- driver
def hospital_files():
    """hospitals.csv (status ok) joined to raw/manifest.csv by URL."""
    man = {}
    with open(os.path.join(ROOT, 'raw', 'manifest.csv'), newline='') as f:
        for r in csv.DictReader(f):
            man[r['url'].strip()] = r
    out = []
    with open(os.path.join(ROOT, 'hospitals.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['status'].strip() != 'ok':
                continue
            m = man.get(r['mrf_url'].strip())
            out.append(dict(ccn=r['ccn'].strip(), name=r['name'].strip(), system=r['system'].strip(),
                            url=r['mrf_url'].strip(), path=os.path.join(ROOT, m['local_path']) if m else None,
                            sha256=m['sha256'] if m else '', bytes=m['bytes'] if m else ''))
    return out


def extract_one(h):
    ccn, path = h['ccn'], h['path']
    procs = load_procedures()
    matcher = Matcher(procs)
    stats = dict(ccn=ccn, name=h['name'], path=os.path.relpath(path, ROOT), sha256=h['sha256'],
                 bytes=os.path.getsize(path), matched_records=0)
    t0 = time.time()
    tmp = os.path.join(EXTRACT_DIR, f'{ccn}.csv.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8', errors='surrogateescape') as out:
        w = csv.DictWriter(out, fieldnames=REC_FIELDS)
        w.writeheader()
        with open(path, 'rb') as fb:
            head = fb.read(64).lstrip(b'\xef\xbb\xbf').lstrip()
        if head.startswith(b'{'):
            parse_json(path, ccn, matcher, w, stats)
        else:
            parse_csv(path, ccn, matcher, w, stats)
    stats['near_misses'] = {f'{t}:{c}': n for (t, c), n in matcher.near.most_common(200)}
    stats['seconds'] = round(time.time() - t0, 1)
    os.replace(tmp, os.path.join(EXTRACT_DIR, f'{ccn}.csv'))
    with open(os.path.join(EXTRACT_DIR, f'{ccn}.meta.json'), 'w') as f:
        json.dump(stats, f, indent=1, sort_keys=True)
    return ccn, stats['matched_records'], stats['seconds']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', nargs='*', default=None, help='CCNs to (re)extract')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--diff-only', action='store_true')
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--prices', default=os.path.join(ROOT, 'out', 'prices.csv'), help='prices.csv to check')
    ap.add_argument('--out-dir', default=HERE, help='where report.md and mismatches.csv go')
    a = ap.parse_args()
    os.makedirs(EXTRACT_DIR, exist_ok=True)
    hs = hospital_files()
    if not a.diff_only:
        todo = []
        for h in hs:
            if a.only is not None and h['ccn'] not in a.only:
                continue
            if not h['path'] or not os.path.exists(h['path']):
                print(f"skip {h['ccn']} {h['name']}: file not downloaded yet", file=sys.stderr)
                continue
            meta = os.path.join(EXTRACT_DIR, f"{h['ccn']}.meta.json")
            if a.only is None and not a.force and os.path.exists(meta):
                with open(meta) as f:
                    m = json.load(f)
                if m.get('sha256') == h['sha256'] and m.get('bytes') == os.path.getsize(h['path']):
                    continue
            todo.append(h)
        todo.sort(key=lambda h: -os.path.getsize(h['path']))
        with Pool(max(1, min(a.jobs, len(todo) or 1))) as pool:
            for ccn, n, secs in pool.imap_unordered(extract_one, todo):
                print(f'extracted {ccn}: {n} records in {secs}s', file=sys.stderr)
    run_diff(hs, a.prices, a.out_dir)


# ----------------------------------------------------------------------------------------------- diff
CMP = ['payer_name', 'plan_name', 'negotiated_dollar', 'negotiated_percentage', 'gross_charge', 'discounted_cash',
       'min_negotiated', 'max_negotiated', 'setting', 'billing_class', 'modifiers']
NUMERIC = {'negotiated_dollar', 'negotiated_percentage', 'gross_charge', 'discounted_cash', 'min_negotiated',
           'max_negotiated', 'median_amount', 'p10', 'p90', 'count'}
# every field checked value-for-value at the row's own source_locator (prices.csv name -> our name)
LOCATOR_FIELDS = [('description_in_file', 'description'), ('setting', 'setting'), ('billing_class', 'billing_class'),
                  ('modifiers', 'modifiers'), ('payer_name', 'payer_name'), ('plan_name', 'plan_name'),
                  ('methodology', 'methodology'), ('negotiated_dollar', 'negotiated_dollar'),
                  ('negotiated_percentage', 'negotiated_percentage'), ('negotiated_algorithm', 'negotiated_algorithm'),
                  ('median_amount', 'median_amount'), ('p10', 'p10'), ('p90', 'p90'), ('count', 'count'),
                  ('gross_charge', 'gross_charge'), ('discounted_cash', 'discounted_cash'),
                  ('min_negotiated', 'min_negotiated'), ('max_negotiated', 'max_negotiated')]


def dec_eq(a, b):
    """Exact decimal equality (no rounding): '1.0' == '1', '540077' == '540077.00'; '1.01' != '1.0'."""
    try:
        return Decimal(a) == Decimal(b)
    except (InvalidOperation, ValueError):
        return False


def norm_loc(loc):
    loc = (loc or '').strip()
    # prices.csv writes a wide-CSV cell as 'line:N;payer_plan:PAYER|PLAN'; ours is 'line N [PAYER|PLAN]'
    loc = re.sub(r'^(line\s*:?\s*\d+);payer_plan:(.*)$', r'\1 [\2]', loc)
    m = re.match(r'^line\s*:?\s*(\d+)(.*)$', loc)
    return f'line {m.group(1)}{m.group(2).strip() and " " + m.group(2).strip()}' if m else loc


def load_ours(hs):
    ours, metas = [], {}
    for h in hs:
        fp = os.path.join(EXTRACT_DIR, f"{h['ccn']}.csv")
        if not os.path.exists(fp):
            continue
        with open(os.path.join(EXTRACT_DIR, f"{h['ccn']}.meta.json")) as f:
            metas[h['ccn']] = json.load(f)
        with open(fp, newline='', encoding='utf-8', errors='surrogateescape') as f:
            ours.extend(csv.DictReader(f))
    return ours, metas


def run_diff(hs, prices_path, out_dir):
    by_ccn = {h['ccn']: h for h in hs}
    path2ccn = {os.path.relpath(h['path'], ROOT): h['ccn'] for h in hs if h['path']}
    ours, metas = load_ours(hs)
    with open(prices_path, newline='', encoding='utf-8', errors='surrogateescape') as f:
        theirs = list(csv.DictReader(f))
    mism = []  # dict(ccn, hospital, code_type, code, kind, field, prices_value, raw_value, locator, detail)

    def add(ccn, ct, code, kind, field='', pv='', rv='', loc='', detail=''):
        mism.append(dict(ccn=ccn, hospital=by_ccn.get(ccn, {}).get('name', ''), code_type=ct, code=code, kind=kind,
                         field=field, prices_value=pv, raw_value=rv, locator=loc, detail=detail))

    unmapped = collections.Counter()
    for r in theirs:
        r['_ccn'] = path2ccn.get(r['source_file'].strip())
        if r['_ccn'] is None:
            unmapped[(r['ccn'], r['source_file'])] += 1
    for (c, sf), n in unmapped.items():
        add(c, '', '', 'prices_row_file_unknown', 'source_file', sf, '', '', f'{n} rows whose source_file is not a current ok hospital file')
    stale_ccn = collections.Counter((r['ccn'], r['_ccn']) for r in theirs if r['_ccn'] and r['ccn'] != r['_ccn'])

    # --- 1/2: counts and multisets per (hospital, code)
    def tup(r, numeric):
        out = []
        for k in CMP:
            v = (r.get(k) or '').strip()
            if numeric and k in NUMERIC and v:
                try:
                    v = format(Decimal(v).normalize(), 'f') if Decimal(v) != 0 else '0'
                except InvalidOperation:
                    pass
            out.append(v)
        return tuple(out)

    O = collections.defaultdict(list)
    T = collections.defaultdict(list)
    for r in ours:
        O[(r['ccn'], r['proc_code_type'], r['code'])].append(r)
    for r in theirs:
        if r['_ccn']:
            T[(r['_ccn'], r['code_type'].strip(), r['code'].strip())].append(r)
    extracted = set(metas)
    summary = {}  # ccn -> counters
    for key in sorted(set(O) | set(T)):
        ccn, ct, code = key
        if ccn not in extracted:
            continue
        S = summary.setdefault(ccn, collections.Counter())
        o, t_ = O.get(key, []), T.get(key, [])
        S['ours'] += len(o)
        S['theirs'] += len(t_)
        S['codes'] += 1
        if len(o) != len(t_):
            add(ccn, ct, code, 'row_count', '', str(len(t_)), str(len(o)), '', 'prices.csv rows vs raw records')
            S['count_mismatch_codes'] += 1
        mo, mt = collections.Counter(tup(r, False) for r in o), collections.Counter(tup(r, False) for r in t_)
        if mo == mt:
            S['exact_codes'] += 1
            S['exact_rows'] += len(o)
            continue
        no, nt = collections.Counter(tup(r, True) for r in o), collections.Counter(tup(r, True) for r in t_)
        if no == nt:
            S['decimal_only_codes'] += 1
            S['decimal_rows'] += len(o)
            add(ccn, ct, code, 'number_format_only', '', '', '', '', 'multisets equal as decimals, differ as strings')
            continue
        S['multiset_mismatch_codes'] += 1
        # report the exact strings of the records that differ (after decimal-equal ones are paired off)
        extra_t = nt - no
        extra_o = no - nt
        for rows_, extra, kind in ((t_, extra_t, 'in_prices_not_raw'), (o, extra_o, 'in_raw_not_prices')):
            left = collections.Counter(extra)
            for r in rows_:
                k_ = tup(r, True)
                if left[k_] > 0:
                    left[k_] -= 1
                    loc_ = r.get('source_locator') or r.get('locator') or ''
                    add(ccn, ct, code, kind, '|'.join(CMP),
                        ' | '.join(tup(r, False)) if kind == 'in_prices_not_raw' else '',
                        ' | '.join(tup(r, False)) if kind == 'in_raw_not_prices' else '', loc_)

    # --- 3: every prices.csv row checked value-for-value at its own source_locator
    L = {}
    for r in ours:
        L[(r['ccn'], r['proc_code_type'], r['code'], norm_loc(r['locator']))] = r
    loc_ok = loc_bad = loc_missing = 0
    for r in theirs:
        if not r['_ccn'] or r['_ccn'] not in extracted:
            continue
        k = (r['_ccn'], r['code_type'].strip(), r['code'].strip(), norm_loc(r['source_locator']))
        o = L.get(k)
        if o is None:
            loc_missing += 1
            add(r['_ccn'], k[1], k[2], 'locator_not_found', 'source_locator', r['source_locator'], '', r['source_locator'],
                'no raw record for this code at this locator')
            continue
        bad = False
        for tf, of in LOCATOR_FIELDS:
            tv, ov = (r.get(tf) or '').strip(), (o.get(of) or '').strip()
            if tv == ov:
                continue
            if tf in NUMERIC and tv and ov and dec_eq(tv, ov):
                continue  # same number, different spelling; counted separately below
            bad = True
            add(r['_ccn'], k[1], k[2], 'value_not_in_raw_at_locator', tf, tv, ov, r['source_locator'])
        if (r.get('file_last_updated') or '').strip() != metas[r['_ccn']].get('last_updated_on', '').strip():
            summary[r['_ccn']]['file_date_diff'] += 1
        loc_bad += bad
        loc_ok += not bad
    fmt = collections.Counter()
    for r in theirs:
        if not r['_ccn'] or r['_ccn'] not in extracted:
            continue
        o = L.get((r['_ccn'], r['code_type'].strip(), r['code'].strip(), norm_loc(r['source_locator'])))
        if o:
            for tf, of in LOCATOR_FIELDS:
                tv, ov = (r.get(tf) or '').strip(), (o.get(of) or '').strip()
                if tv != ov and tf in NUMERIC and tv and ov and dec_eq(tv, ov):
                    fmt[(r['_ccn'], tf)] += 1

    # --- write mismatches.csv
    cols = ['ccn', 'hospital', 'code_type', 'code', 'kind', 'field', 'prices_value', 'raw_value', 'locator', 'detail']
    with open(os.path.join(out_dir, 'mismatches.csv'), 'w', newline='', encoding='utf-8', errors='surrogateescape') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(mism)

    write_report(hs, by_ccn, metas, ours, theirs, summary, mism, dict(loc_ok=loc_ok, loc_bad=loc_bad,
                 loc_missing=loc_missing), fmt, stale_ccn, out_dir)
    print(f'diff: ours={len(ours)} prices={len(theirs)} mismatches={len(mism)} locator ok={loc_ok} bad={loc_bad} '
          f'missing={loc_missing}', file=sys.stderr)


# ----------------------------------------------------------------------------------------------- odd files
def json_item_diff(path_a, path_b, limit=5):
    """Stream two JSON files side by side; compare top-level headers and items one by one."""
    ia, ib = iter_json_array(path_a, 'standard_charge_information'), iter_json_array(path_b, 'standard_charge_information')
    pa, pb = next(ia)[0], next(ib)[0]
    na = nb = same = same_sorted = 0
    diffs = []

    def canon(item):
        x = json.loads(json.dumps(item))
        for sc in x.get('standard_charges') or []:
            if isinstance(sc.get('payers_information'), list):
                sc['payers_information'].sort(key=lambda p: json.dumps(p, sort_keys=True))
        return x
    paths = collections.Counter()   # generalized leaf path -> number of differing leaves
    num_dir = collections.Counter()  # for numeric leaves: which file is higher

    def walk(x, y, path, out):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in sorted(set(x) | set(y)):
                walk(x.get(k), y.get(k), f'{path}.{k}', out)
        elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
            for i, (u, v) in enumerate(zip(x, y)):
                walk(u, v, f'{path}[{i}]', out)
        elif x != y:
            out.append((path, x, y))

    while True:
        a = next(ia, None)
        b = next(ib, None)
        if a is None and b is None:
            break
        na += a is not None
        nb += b is not None
        if a is not None and b is not None and a[1] == b[1]:
            same += 1
            continue
        if a is None or b is None:
            continue
        if canon(a[1]) == canon(b[1]):
            same_sorted += 1
        out = []
        walk(a[1], b[1], '', out)
        for pth, x, y in out:
            g = re.sub(r'\[\d+\]', '[*]', pth)
            paths[g] += 1
            try:
                num_dir[(g, 'A>B' if Decimal(x) > Decimal(y) else 'A<B')] += 1
            except (InvalidOperation, TypeError, ValueError):
                pass
        if len(diffs) < limit:
            diffs.append((a[0], a[1].get('description'), [(pth, str(x)[:80], str(y)[:80]) for pth, x, y in out[:3]]))
    ha = {k: v for k, v in re.findall(r'"(\w+)"\s*:\s*("[^"]*"|\[[^\]]*\])', pa)}
    hb = {k: v for k, v in re.findall(r'"(\w+)"\s*:\s*("[^"]*"|\[[^\]]*\])', pb)}
    hdiff = {k: (ha.get(k), hb.get(k)) for k in sorted(set(ha) | set(hb)) if ha.get(k) != hb.get(k)
             and k not in ('attestation', 'attester_name')}
    return dict(items_a=na, items_b=nb, identical_items=same, same_sorted=same_sorted, header_diff=hdiff, item_diffs=diffs,
                paths=paths.most_common(12), num_dir=dict(num_dir))


def rate_kinds(ours):
    """Per hospital, payer records for our procedures by what the rate is expressed as."""
    k = collections.defaultdict(collections.Counter)
    for r in ours:
        if not r['payer_name']:
            k[r['ccn']]['no_payer (gross/cash only)'] += 1
            continue
        d, p, a = r['negotiated_dollar'], r['negotiated_percentage'], r['negotiated_algorithm']
        if d:
            k[r['ccn']]['dollar'] += 1
        elif p:
            k[r['ccn']]['percent_only'] += 1
        elif a:
            k[r['ccn']]['algorithm_only'] += 1
        else:
            k[r['ccn']]['no_rate'] += 1
        k[r['ccn']]['payer_total'] += 1
    return k


def pct(n, d):
    return f'{100 * n / d:.1f}%' if d else '-'


ANALYST_NOTES = """## Analyst notes (hand-written in verify.py; re-check them whenever the numbers above change)

Revised 2026-12-20 for the final run above (generated 2026-12-19 21:09): `out/prices.csv` with 63,488 rows and all
34 raw files, Mayo (030103) and Wickenburg (031300) included. 33 hospitals are compared; the 34th file, Abrazo
Scottsdale's (030083), has no rows for our procedures (see "Odd files").

### Method
- Standard library only: `csv` for the CMS v3 tall and wide layouts (Wickenburg's file is wide; the rest of the CSVs
  are tall) and a streaming `json.JSONDecoder.raw_decode` loop over `standard_charge_information`, which keeps every
  number as its literal text. One record per tall CSV row; one record per payer/plan column group in a wide CSV row;
  one record per JSON `payers_information` entry (a `standard_charges` entry with no payers gives one gross/cash-only
  record).
- Code match: every `code|N` / `code|N|type` pair (CSV) or `code_information` entry (JSON). A CPT procedure matches
  type `CPT` or `HCPCS` (several files label CPT codes `HCPCS`: all HonorHealth files, Valleywise and Phoenix
  Children's). The MS-DRG procedures (470, 807, 788) match type `MS-DRG` only, ignoring leading zeros. A row counts
  once per procedure even if it carries the code twice.
- Comparisons: (1) row counts per (hospital, code); (2) exact-string multisets of (payer, plan, dollar, %, gross,
  cash, min, max, setting, billing_class, modifiers) per (hospital, code), with a decimal-equal fallback that was
  never needed; (3) every prices.csv row looked up at its own `source_locator` and checked on 18 fields;
  (4) records missing on either side.
- Third method, `verify/crosscheck_grep.py`: a regex over the raw lines or bytes (no CSV or JSON parser) that counts
  the rows and items carrying one of our codes with a CPT/HCPCS/MS-DRG label. It agreed with the parsed counts for
  all 34 files (`verify/crosscheck.log`).
- Detection check: run on a planted-error copy of prices.csv (`--prices`, `--out-dir`), the diff flagged an invented
  dollar value, a dropped row and a fake-payer row, and classified a re-spelled number (`1928.15` vs `1928.150`) as
  `number_format_only`.
- Mayo's 21.5 GB file was checked with `--only 030103`: 28,762 records, the same as prices.csv's 28,762 Mayo rows.
  Its CSV header writes `standard_charge | methodology` with spaces and pads the metadata row; the parser handles
  both.

### Result
**Full agreement.** All 636 (hospital, code) groups are identical as exact-string multisets. All 63,488 prices.csv
rows match the raw file value-for-value at their `source_locator`. No prices.csv value is missing from the raw files,
and no raw record is missing from prices.csv. Neither side is wrong for any hospital compared.

What agreement does **not** prove: both parsers made the same scoping choices, so a wrong choice would be wrong in
both. These choices are worth a human look:
- **Rows that neither side counts** (those carrying one of our code values are in "near misses" above):
  - one `TRIS-DRG` row per DRG code (470, 807, 788) in nine of the ten Banner files: TRICARE's DRG table, payer
    TriWest/Tricare, the rate given as an algorithm ("100% of the TRICARE Maximum Allowed DRG rate") with no dollar
    amount;
  - `APR-DRG 470-1..4` rows at Valleywise and Phoenix Children's (APR-DRG is a different grouper from MS-DRG);
  - revenue-code `RC 470`/`0470` lines (an audiology revenue code);
  - Mayo `LOCAL 00470` (CPT anesthesia code 00470, not the DRG).

  Leaving all of these out is right.
- **Setting is not filtered here.** An outpatient CPT priced with setting `inpatient` or `both` is kept, on both
  sides. The analysis (`analysis/first_look.py`) drops rows posted explicitly as inpatient for outpatient procedures.
- **Professional fees sit alongside facility fees** at Valleywise (`Professional`, "PF ..." descriptions; 781 of its
  1,696 rows) and at Mayo (`professional`, "PR ..." descriptions; 18,428 of its 28,762 rows). A "colonoscopy price"
  must split on billing_class, or it compares a doctor's fee with a facility fee; the analysis keeps facility rows
  only.

### Odd files
- **Abrazo Arrowhead (030094) vs Abrazo Surprise (ADHS-MED8731): not byte-identical, but the same price list.** The
  hashes differ only because the headers differ (name, address, license H0175 vs H10402, internal pid/rid). All 24,986
  items match: 16,508 exactly, and the other 8,478 differ only in the order of their `payers_information` entries. For
  our procedures, the 502 records are identical as multisets. Both files are published under VHS of Arrowhead, Inc.
  (EIN 621811285). Abrazo Arizona Heart (ADHS-MED4487) has the same EIN but a genuinely different file: 22,741 items,
  only 25 of them identical or reordered. So Surprise's prices are Arrowhead's, not a second data point. The analysis
  leaves Surprise out of every cross-hospital comparison, and the page lists it in its scorecard with that reason.
- **Arizona General Laveen (030136) vs Mesa (030139): same negotiated rates, different cash prices.** The 13,027 items
  line up one-to-one. 7,829 are identical. In the other 5,198, the **only** field that differs is
  `standard_charges[].discounted_cash`, and Mesa's is higher every time (e.g. 254.11 vs 308.25). Payer rates, gross
  charges, min and max are identical. For our procedures, 296 of the 624 records differ, all on discounted cash, for
  the lab and imaging codes. The payer counts match because the payer lists are identical.
- **Abrazo Scottsdale (030083): only gross charges and cash prices.** All 9,473 items have `standard_charges` =
  {gross_charge, discounted_cash, setting, billing_class}, and there is no `payers_information` key anywhere. Every
  item carries a CDM code and a revenue code, and 6,395 also carry HCPCS. There are **no CPT or MS-DRG codes at all**,
  so none of our procedure codes appears. The JSON is complete: the array closes properly, so it isn't a truncated
  download. Its `last_updated_on` is 2026-04-06, older than the other Abrazo files (2026-07-23 / 2026-08-27). Cave
  Creek (ADHS-MED9481) is published under the same entity (VHS Acquisition Subsidiary Number 1, EIN 621861138) and
  does have full payer data. Scottsdale's file breaks the payer-specific-rate requirement. The page keeps it in its
  scorecard, noted as having no insurer rates for these procedures, rather than dropping it silently.

### Percentage-only and algorithm-only rates (our procedures; table above)
- Banner: about 1% algorithm-only, no percentage-only.
- HonorHealth: 20-25% algorithm-only and about 1% percentage-only. All 8 HonorHealth files also have 12
  gross/cash-only records (rows with no payer).
- Dignity / Arizona General: 3-8% percentage-only ("percent of total billed charges", count 0, note "No services
  performed during 12-month lookback period"), and no algorithm-only.
- Abrazo: 42 percentage-only records per hospital (8-9.5%), and no algorithm-only.
- Valleywise: 11.3% algorithm-only. Phoenix Children's: 5.4% algorithm-only. Mayo: 0.5% percentage-only.
- Wickenburg: 69.4% percentage-only (a share of billed charges with no dollar amount), so few of its rates can be
  compared in dollars.
- Every record has at least one of dollar, percentage or algorithm.

### Data-quality flags for the story (in the hospitals' own files; both sides carry them faithfully)
- **$1.00 negotiated rates at every Abrazo hospital.** Each Abrazo file has 71-103 records for our procedures with
  `standard_charge_dollar` at or below 1.00 (Oscar HIX, UnitedHealthcare plans, Aetna Commercial), across 19 of the
  21 procedure codes (all but MS-DRG 470 and 788). Examples: Arrowhead's C-section 59510 for Oscar HIX is listed at
  $3,781.65 **and** at $1.00 in the same item, and colonoscopy 45378 for UHC Commercial is a $1.00 "case rate". The
  files' own `minimum` is then 1.0. These look like placeholders, not prices; left in, they would put Abrazo's lowest
  C-section price at $1. The analysis drops every negotiated rate of $1.00 or less as a placeholder, and the page says
  so and counts them per hospital in its scorecard.
- **The same payer and plan often appear more than once for one code, with different dollar amounts** (per hospital:
  Banner 20-40 such keys, HonorHealth 81-117, Abrazo 73-80, Dignity 4-52). Usually these are several chargemaster
  lines for one CPT, or the Abrazo $1.00 duplicates. The analysis keeps one number per (hospital, code, payer, plan),
  the median of that pair's dollar rows, and the page states that rule.
"""


def write_report(hs, by_ccn, metas, ours, theirs, summary, mism, loc, fmt, stale_ccn, out_dir):
    L = []
    w = L.append
    tot_o = sum(s['ours'] for s in summary.values())
    tot_t = sum(s['theirs'] for s in summary.values())
    tot_exact = sum(s['exact_rows'] for s in summary.values())
    codes = sum(s['codes'] for s in summary.values())
    codes_exact = sum(s['exact_codes'] for s in summary.values())
    kinds = collections.Counter(m['kind'] for m in mism)
    w('# Independent verification of `out/prices.csv`')
    w('')
    w(f'Generated by `verify/verify.py` on {time.strftime("%Y-%m-%d %H:%M %Z")}. Parser written from the CMS v3 '
      'templates and the files themselves, without reading `src/` or `tests/`.')
    w('')
    w('## Headline')
    w('')
    not_compared = [f"{h['ccn']} {h['name']}" for h in hs if h['ccn'] not in metas]
    w(f'- Hospitals compared: **{len(summary)}** (files present and extracted).'
      + (' Not compared: ' + ', '.join(not_compared) + '.' if not_compared else ''))
    w(f'- Records: raw (ours) **{tot_o}**, prices.csv **{tot_t}** (for compared hospitals).')
    w(f'- (hospital, code) groups: **{codes_exact}/{codes}** identical as exact-string multisets '
      f'({pct(codes_exact, codes)}); rows in identical groups: {tot_exact}/{tot_o} ({pct(tot_exact, tot_o)}).')
    w(f"- prices.csv rows checked value-for-value at their own `source_locator` (18 fields): **{loc['loc_ok']} match**, "
      f"{loc['loc_bad']} with a differing value, {loc['loc_missing']} whose locator has no raw record for that code.")
    w(f'- Mismatch rows written to `verify/mismatches.csv`: {len(mism)} ' + (str(dict(kinds)) if kinds else ''))
    w(f"- prices.csv `file_last_updated` differing from the raw file's `last_updated_on`: "
      f"{sum(s_['file_date_diff'] for s_ in summary.values())} rows")
    w('- Third method (`verify/crosscheck_grep.py`, regex over raw text, no CSV/JSON parser): run it separately; '
      'it compares raw-text occurrences of each code with the rows/items parsed here.')
    if fmt:
        w(f'- Same number, different spelling (decimal-equal, string-different) at locator: {sum(fmt.values())} values, '
          + ', '.join(f'{c}:{f}={n}' for (c, f), n in sorted(fmt.items())[:20]))
    if stale_ccn:
        w('- prices.csv `ccn` column differs from the current `hospitals.csv` key for the same file: '
          + ', '.join(f'{a}→{b} ({n} rows)' for (a, b), n in sorted(stale_ccn.items())))
    w('')
    w('## Per-hospital match table')
    w('')
    w('| ccn | hospital | file | fmt | file date | raw recs | prices rows | codes | codes exact | count-mismatch codes | multiset-mismatch codes |')
    w('|---|---|---|---|---|---|---|---|---|---|---|')
    for h in hs:
        c = h['ccn']
        if c not in metas:
            w(f"| {c} | {h['name']} | (not downloaded) | | | | | | | | |")
            continue
        m, s_ = metas[c], summary.get(c, collections.Counter())
        w(f"| {c} | {h['name']} | `{os.path.basename(m['path'])}` | {m['layout']} | {m.get('last_updated_on', '')} | "
          f"{s_['ours']} | {s_['theirs']} | {s_['codes']} | {s_['exact_codes']} | {s_['count_mismatch_codes']} | "
          f"{s_['multiset_mismatch_codes']} |")
    w('')
    if mism:
        w('## Mismatch samples (first 5 per kind and hospital)')
        w('')
        seen = collections.Counter()
        for m in mism:
            k = (m['kind'], m['ccn'])
            seen[k] += 1
            if seen[k] <= 5:
                w(f"- `{m['kind']}` {m['ccn']} {m['hospital']} {m['code_type']} {m['code']} field=`{m['field']}` "
                  f"prices=`{m['prices_value']}` raw=`{m['raw_value']}` loc=`{m['locator']}` {m['detail']}")
        w('')
    # rate kinds
    rk = rate_kinds(ours)
    w('## How rates are expressed (payer records for our procedure codes, from the raw files)')
    w('')
    w('| ccn | hospital | payer records | dollar | percent only | algorithm only | no rate at all | gross/cash-only records |')
    w('|---|---|---|---|---|---|---|---|')
    for h in hs:
        c = h['ccn']
        if c not in metas:
            continue
        k = rk.get(c, collections.Counter())
        n = k['payer_total']
        w(f"| {c} | {h['name']} | {n} | {k['dollar']} ({pct(k['dollar'], n)}) | {k['percent_only']} "
          f"({pct(k['percent_only'], n)}) | {k['algorithm_only']} ({pct(k['algorithm_only'], n)}) | {k['no_rate']} | "
          f"{k['no_payer (gross/cash only)']} |")
    w('')
    # tiny dollar rates and duplicate payer/plan keys
    w('## Rates of $1.00 or less, and payer/plan pairs listed more than once (our procedures)')
    w('')
    w('| ccn | hospital | records with negotiated_dollar <= 1.00 | codes affected | payers | (payer, plan, code, setting, billing_class, modifiers) keys with >1 record | of which with different dollar amounts |')
    w('|---|---|---|---|---|---|---|')
    for h in hs:
        c = h['ccn']
        if c not in metas:
            continue
        rr = [r for r in ours if r['ccn'] == c]
        tiny = [r for r in rr if r['negotiated_dollar'] and Decimal(r['negotiated_dollar']) <= 1]
        groups = collections.defaultdict(list)
        for r in rr:
            if r['payer_name']:
                groups[(r['payer_name'], r['plan_name'], r['code'], r['setting'], r['billing_class'], r['modifiers'])].append(r)
        dup = [g for g in groups.values() if len(g) > 1]
        dup_diff = [g for g in dup if len({x['negotiated_dollar'] for x in g}) > 1]
        if tiny or dup:
            w(f"| {c} | {h['name']} | {len(tiny)} | {', '.join(sorted({r['code'] for r in tiny}))} | "
              f"{'; '.join(sorted({r['payer_name'] for r in tiny}))} | {len(dup)} | {len(dup_diff)} |")
    w('')
    # code-type labels and near misses
    w('## Code-type labels matched, and near misses not counted')
    w('')
    lab = collections.defaultdict(collections.Counter)
    for r in ours:
        lab[r['ccn']][f"{r['proc_code_type']}←{r['file_code_type']}"] += 1
    for h in hs:
        c = h['ccn']
        if c in metas:
            nm = metas[c].get('near_misses') or {}
            w(f"- {c}: matched as {dict(lab.get(c, {}))}" + (f"; near misses (not counted): {nm}" if nm else ''))
    w('')
    # odd files
    w('## Odd files')
    w('')
    pairs = [('030094', 'ADHS-MED8731', 'Abrazo Arrowhead vs Abrazo Surprise'),
             ('030094', 'ADHS-MED4487', 'Abrazo Arrowhead vs Abrazo Arizona Heart'),
             ('030136', '030139', 'Arizona General Laveen vs Mesa')]
    for a, b, label in pairs:
        if a in metas and b in metas:
            d = json_item_diff(os.path.join(ROOT, metas[a]['path']), os.path.join(ROOT, metas[b]['path']))
            w(f"### {label}")
            w('')
            w(f"- sha256: `{metas[a]['sha256'][:16]}…` vs `{metas[b]['sha256'][:16]}…`; bytes {metas[a]['bytes']} vs {metas[b]['bytes']}")
            w(f"- items: {d['items_a']} vs {d['items_b']}; identical item-for-item (same position, same content): "
              f"**{d['identical_items']}**; payer entries {metas[a]['payer_entries']} vs {metas[b]['payer_entries']}")
            w(f"- items that differ only in the ORDER of their payers_information entries: **{d['same_sorted']}** "
              f"(so identical-or-reordered: {d['identical_items'] + d['same_sorted']} of {d['items_a']})")
            w(f"- header fields that differ: {d['header_diff']}")
            w(f"- where the differing items differ (leaf path: count): {d['paths']}")
            w(f"- numeric direction of those differences: {d['num_dir']}")
            for x in d['item_diffs']:
                w(f"  - item #{x[0]} `{x[1]}`: " + '; '.join(f'`{p_}` A={a_} B={b_}' for p_, a_, b_ in x[2]))
            ra = collections.Counter(tuple(r[k] for k in REC_FIELDS[1:-1]) for r in ours if r['ccn'] == a)
            rb = collections.Counter(tuple(r[k] for k in REC_FIELDS[1:-1]) for r in ours if r['ccn'] == b)
            w(f"- our-procedure records (all fields but locator): {sum(ra.values())} vs {sum(rb.values())}; "
              f"identical as multisets: **{ra == rb}**; in A only {sum((ra - rb).values())}, in B only {sum((rb - ra).values())}")
            diffk = collections.Counter()
            for tpl in (ra - rb):
                diffk[tpl[1]] += 1
            if diffk:
                w(f"  - codes with differing records (A-only count): {dict(diffk)}")
            w('')
    if '030083' in metas:
        m = metas['030083']
        w('### Abrazo Scottsdale (030083)')
        w('')
        w(f"- {m['bytes']} bytes, last_updated_on {m.get('last_updated_on')}, {m['rows']} items, payer entries "
          f"{m['payer_entries']}. Keys present in standard_charges: {m.get('keys_standard_charges')}; item keys: "
          f"{m.get('keys_item')}; payer keys: {m.get('keys_payers')}. Records for our procedures: {m['matched_records']}.")
        w('')
    w(ANALYST_NOTES)
    with open(os.path.join(out_dir, 'report.md'), 'w') as f:
        f.write('\n'.join(L) + '\n')


if __name__ == '__main__':
    main()
