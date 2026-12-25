"""Fetch the CMS files this story reads into raw/ and record them in raw/manifest.csv.

Re-runnable: a file already present whose sha256 matches the manifest is skipped. A file present but not in
the manifest (one saved by hand, say) is hashed and recorded as-is.
Downloads are untrusted data: nothing under raw/ is ever executed or imported; zips are unpacked by bare file name
only (no paths, no traversal), a member named like one of the downloads is refused, and the unpacked total is capped.
One request at a time, at most one per second, with a User-Agent that says what it is (cms.gov refuses bare
clients).

Run:  python3 -I src/fetch.py
"""
import csv
import datetime
import hashlib
import io
import os
import sys
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.path.join(ROOT, "raw")
MANIFEST = os.path.join(RAW, "manifest.csv")
UA = "Mozilla/5.0 (X11; Linux x86_64) price-transparency-research/1.0"   # the hospital story's downloader's
UNPACK_MAX_BYTES = 500_000_000   # per downloaded zip, nested zips included (the largest here unpacks to about 17 MB)

# (local path under raw/, source URL, what it is, members to unpack from a zip or None)
FILES = [
    ("rvu/rvu26d.zip", "https://www.cms.gov/files/zip/rvu26d-updated-08-26-2026.zip",
     "PFS RVU26D (Oct 2026 release): RVUs, GPCIs, OPPS imaging cap", "*"),
    ("oppsb/oct2026-addb.zip", "https://www.cms.gov/files/zip/October-2026-OPPS-Addendum-B.zip",
     "OPPS Addendum B, October 2026", "*"),
    ("asc/oct2026-asc.zip", "https://www.cms.gov/files/zip/october-2026-asc-approved-hcpcs-code-payment-rates.zip",
     "ASC Addenda AA/BB, October 2026", "*"),
    ("clfs/26clabq4.zip", "https://www.cms.gov/files/zip/26clabq4.zip",
     "Clinical Laboratory Fee Schedule CY2026 Q4 (October 2026) release", "*"),
    ("wage/fy2026-ipps-fr-tables-2-3-4a-4b.zip", "https://www.cms.gov/files/zip/fy2026-ipps-fr-tables-2-3-4a-4b.zip",
     "FY2026 IPPS final rule Tables 2 (wage index by CCN) and 3 (wage index by CBSA)", "*"),
    ("wage/2026-nfrm-opps-facility-specific-impacts.zip",
     "https://www.cms.gov/files/zip/2026-nfrm-opps-facility-specific-impacts.zip",
     "CY2026 OPPS final rule (CMS-1834-FC) facility-specific impact file: the wage index OPPS applies per CCN", "*"),
    ("wage/asc-fy2026-pre-reclass-wage-index.zip",
     "https://www.cms.gov/files/zip/fy-2026-pre-reclass-wage-index-use-calculating-payments-effective-services-furnished-beginning.zip-0",
     "CY2026 ASC final rule (CMS-1834-FC): FY2026 pre-reclass wage index used to pay ASCs, by CBSA", "*"),
    ("spotcheck/noridian-asc-38060-oct2026.xlsx",
     "https://med.noridianmedicare.com/documents/d/jfb/jf-arizona-cbsa-38060-october-2026-medicare-part-b-asc-fee-schedule-excel-file",
     "Noridian (Arizona's MAC) ASC fee schedule, CBSA 38060, Oct 2026 quarterly changes (spot-check only)", None),
    ("spotcheck/noridian-asc-38060-jan2026.xlsx",
     "https://med.noridianmedicare.com/documents/d/jfb/jf-arizona-cbsa-38060-january-2026-medicare-part-b-asc-fee-schedule-excel-file",
     "Noridian (Arizona's MAC) ASC fee schedule, CBSA 38060, Jan 2026 (spot-check only)", None),
    ("spotcheck/noridian-pfs-az00-oct2026.xlsx",
     "https://med.noridianmedicare.com/documents/d/jfb/arizona-area-00-october-2026-medicare-part-b-physician-fee-schedule-excel-file",
     "Noridian (Arizona's MAC) physician fee schedule, Arizona locality 00, Oct 2026 (spot-check only)", None),
    ("spotcheck/noridian-pfs-az00-jan2026.xlsx",
     "https://med.noridianmedicare.com/documents/d/jfb/arizona-area-00-january-2026-medicare-part-b-fee-schedule-excel-file",
     "Noridian (Arizona's MAC) physician fee schedule, Arizona locality 00, Jan 2026 (spot-check only)", None),
    ("spotcheck/pfs-lookup-indicators-45378.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/430f2f7d-6a0e-5169-98b9-b80fc61ac03d?conditions%5B0%5D%5Bproperty%5D=hcpc&conditions%5B0%5D%5Bvalue%5D=45378&limit=50",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Indicators for 2026', updated 2026-10-01): RVUs for 45378", None),
    ("spotcheck/pfs-lookup-indicators-43239.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/430f2f7d-6a0e-5169-98b9-b80fc61ac03d?conditions%5B0%5D%5Bproperty%5D=hcpc&conditions%5B0%5D%5Bvalue%5D=43239&limit=50",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Indicators for 2026', updated 2026-10-01): RVUs for 43239", None),
    ("spotcheck/pfs-lookup-indicators-70450.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/430f2f7d-6a0e-5169-98b9-b80fc61ac03d?conditions%5B0%5D%5Bproperty%5D=hcpc&conditions%5B0%5D%5Bvalue%5D=70450&limit=50",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Indicators for 2026', updated 2026-10-01): RVUs for 70450", None),
    ("spotcheck/pfs-lookup-indicators-72148.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/430f2f7d-6a0e-5169-98b9-b80fc61ac03d?conditions%5B0%5D%5Bproperty%5D=hcpc&conditions%5B0%5D%5Bvalue%5D=72148&limit=50",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Indicators for 2026', updated 2026-10-01): RVUs for 72148", None),
    ("spotcheck/pfs-lookup-indicators-66984.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/430f2f7d-6a0e-5169-98b9-b80fc61ac03d?conditions%5B0%5D%5Bproperty%5D=hcpc&conditions%5B0%5D%5Bvalue%5D=66984&limit=50",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Indicators for 2026', updated 2026-10-01): RVUs for 66984", None),
    ("spotcheck/pfs-lookup-indicators-74177.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/430f2f7d-6a0e-5169-98b9-b80fc61ac03d?conditions%5B0%5D%5Bproperty%5D=hcpc&conditions%5B0%5D%5Bvalue%5D=74177&limit=50",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Indicators for 2026', updated 2026-10-01): RVUs for 74177", None),
    ("spotcheck/pfs-lookup-localities-2026.json",
     "https://pfs.data.cms.gov/api/1/datastore/query/90340977-29ad-5c02-b4c8-cce009aff62f?limit=200",
     "CMS PFS Look-Up Tool backend (pfs.data.cms.gov 'Localities for 2026'): GPCIs", None),
    ("deductible/cms-2026-parts-a-b-premiums-deductibles.html",
     "https://www.cms.gov/newsroom/fact-sheets/2026-medicare-parts-b-premiums-deductibles",
     "CMS fact sheet: 2026 Medicare Parts A & B premiums and deductibles (Part A inpatient deductible)", None),
]

# a zip member with one of these names would overwrite a download (or the manifest): unpack() refuses it
DOWNLOAD_NAMES = {os.path.basename(rel) for rel, _, _, _ in FILES} | {os.path.basename(MANIFEST)}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_manifest():
    if not os.path.exists(MANIFEST):
        return {}
    with open(MANIFEST, newline="") as f:
        return {r["path"]: r for r in csv.DictReader(f)}


def write_manifest(rows):
    cols = ["path", "url", "sha256", "bytes", "fetched", "what"]
    with open(MANIFEST, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for k in sorted(rows):
            w.writerow({c: rows[k].get(c, "") for c in cols})


_last = [0.0]


def get(url):
    wait = 1.05 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    _last[0] = time.time()
    return data


def unpack(zpath, dest, budget=None):
    """Unpack every member of a zip into dest by bare file name (no directories, no traversal). Refuses a member
    named like one of the downloads (or the manifest), so a zip can't overwrite a file this script hashed, and stops
    if the unpacked total, nested zips included, would pass UNPACK_MAX_BYTES."""
    if budget is None:
        budget = [UNPACK_MAX_BYTES]
    with zipfile.ZipFile(zpath) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            name = os.path.basename(info.filename.replace("\\", "/"))
            if not name or name.startswith("."):
                continue
            if name in DOWNLOAD_NAMES:
                sys.exit(f"FAIL  {zpath}: member {info.filename!r} has the name of a download; not unpacking it")
            if info.file_size > budget[0]:
                sys.exit(f"FAIL  {zpath}: unpacking {info.filename!r} would pass {UNPACK_MAX_BYTES} bytes in all")
            data = z.read(info)                        # zipfile reads at most the declared file_size
            budget[0] -= len(data)
            if name.lower().endswith(".zip"):          # nested zip: unpack its members too
                inner = os.path.join(dest, name)
                with open(inner, "wb") as f:
                    f.write(data)
                unpack(inner, dest, budget)
                continue
            out = os.path.join(dest, name)
            if os.path.exists(out) and open(out, "rb").read() == data:
                continue
            with open(out, "wb") as f:
                f.write(data)


def main():
    man = read_manifest()
    today = datetime.date.today().isoformat()
    for rel, url, what, members in FILES:
        path = os.path.join(RAW, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        rec = man.get(rel)
        if os.path.exists(path):
            digest = sha256(path)
            if rec and rec["sha256"] == digest:
                print(f"skip  {rel} (sha256 matches manifest)")
            elif rec:
                sys.exit(f"FAIL  {rel}: on disk sha256 {digest} != manifest {rec['sha256']}")
            else:
                man[rel] = {"path": rel, "url": url, "sha256": digest, "bytes": os.path.getsize(path),
                            "fetched": "before " + today + " (already present when fetch.py first ran)",
                            "what": what}
                print(f"record {rel} (already present)")
        else:
            data = get(url)
            if rel.endswith(".zip") and not data.startswith(b"PK"):
                sys.exit(f"FAIL  {url}: not a zip (got {data[:80]!r})")
            with open(path, "wb") as f:
                f.write(data)
            digest = sha256(path)
            if rec and rec["sha256"] != digest:
                sys.exit(f"FAIL  {rel}: downloaded sha256 {digest} != manifest {rec['sha256']} (CMS changed the file?)")
            man[rel] = {"path": rel, "url": url, "sha256": digest, "bytes": len(data),
                        "fetched": rec["fetched"] if rec else today, "what": what}
            print(f"fetch {rel} {len(data)} bytes sha256 {digest[:16]}")
        if members:
            unpack(path, os.path.dirname(path))
    write_manifest(man)
    print(f"manifest: {MANIFEST} ({len(man)} files)")


if __name__ == "__main__":
    main()
