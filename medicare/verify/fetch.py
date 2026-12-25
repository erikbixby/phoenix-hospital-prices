"""Fetch the one CMS file the independent checker reads that src/fetch.py doesn't: the FY2025 IPPS final-rule tables.

verify/verify.py reads everything else from raw/ (run src/fetch.py first). It needs FY2025 Table 3 only for the ASC
wage index's 5% cap check. CMS publishes it as a zip of zips, and this script spells the layout out:

  verify/raw/ipps25/fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip      the download (kept, hashed)
    CMS-1808-Final Rule and CN Tables 2, 3, 4A, 4B.zip                         the zip inside it that we open
      CMS-1808-CN Tables 3.txt  (and the rest of that inner zip)  ->  verify/raw/ipps25/cn/

Re-runnable: skips the download when the file is present and matches verify/raw/manifest.csv. One request, with
the same User-Agent as src/fetch.py. The download is untrusted data: members are written by bare file name only (no
paths, no traversal), the unpacked total is capped, and nothing is executed. Kept separate from src/fetch.py so
the checker shares no code with the main pipeline.

Run:  python3 -I verify/fetch.py
"""
import csv
import datetime
import hashlib
import io
import os
import sys
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
VRAW = os.path.join(HERE, "raw")
MANIFEST = os.path.join(VRAW, "manifest.csv")
UA = "Mozilla/5.0 (X11; Linux x86_64) price-transparency-research/1.0"

URL = "https://www.cms.gov/files/zip/fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip"
OUTER = "ipps25/fy-2025-ipps-final-rule-tables-2-3-and-4a-and-4b.zip"     # under verify/raw/
INNER = "CMS-1808-Final Rule and CN Tables 2, 3, 4A, 4B.zip"                # member of OUTER
INNER_DEST = "ipps25/cn"                                                    # INNER's members go here
NEEDED = "CMS-1808-CN Tables 3.txt"                                         # what verify.py reads
SHA256_AT_PUBLICATION = "3619bef84c6e8d93cf067a45b6ecb64d93282dcf41bf733a38e562fe53b12172"
MAX_UNPACKED = 100_000_000                                                  # the inner zip unpacks to ~2.2 MB


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def read_manifest():
    if not os.path.exists(MANIFEST):
        return {}
    with open(MANIFEST, newline="", encoding="utf-8") as f:
        return {r["file"]: r for r in csv.DictReader(f)}


def write_manifest(rows):
    with open(MANIFEST, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["file", "url", "sha256", "fetched"], lineterminator="\n")
        w.writeheader()
        for k in sorted(rows):
            w.writerow(rows[k])


def main():
    man = read_manifest()
    outer = os.path.join(VRAW, OUTER)
    os.makedirs(os.path.dirname(outer), exist_ok=True)
    rec = man.get(OUTER)
    if os.path.exists(outer):
        data = open(outer, "rb").read()
        if rec and rec["sha256"] != sha256(data):
            sys.exit(f"FAIL  {OUTER}: on disk sha256 {sha256(data)} != manifest {rec['sha256']}")
        print(f"skip  {OUTER} (already present)")
    else:
        req = urllib.request.Request(URL, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        if not data.startswith(b"PK"):
            sys.exit(f"FAIL  {URL}: not a zip (got {data[:80]!r})")
        if rec and rec["sha256"] != sha256(data):
            sys.exit(f"FAIL  {OUTER}: downloaded sha256 {sha256(data)} != manifest {rec['sha256']} (CMS changed it?)")
        with open(outer, "wb") as f:
            f.write(data)
        print(f"fetch {OUTER} {len(data)} bytes sha256 {sha256(data)[:16]}")
    digest = sha256(data)
    if digest != SHA256_AT_PUBLICATION:
        print(f"NOTE  {OUTER}: sha256 {digest} is not the file the published verify/summary.md was built from "
              f"({SHA256_AT_PUBLICATION}); CMS may have replaced it, and the ASC cap check may move")
    if not rec:
        man[OUTER] = {"file": OUTER, "url": URL, "sha256": digest, "fetched": datetime.date.today().isoformat()}

    # the zip inside the zip, opened in memory; its members written by bare name into cn/
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info = z.getinfo(INNER)                        # KeyError if CMS changed the layout: fail loudly
        if info.file_size > MAX_UNPACKED:
            sys.exit(f"FAIL  {INNER}: {info.file_size} bytes, over {MAX_UNPACKED}")
        inner = z.read(info)
    dest = os.path.join(VRAW, INNER_DEST)
    os.makedirs(dest, exist_ok=True)
    budget = MAX_UNPACKED
    with zipfile.ZipFile(io.BytesIO(inner)) as z:
        for m in z.infolist():
            name = os.path.basename(m.filename.replace("\\", "/"))
            if m.is_dir() or not name or name.startswith("."):
                continue
            if m.file_size > budget:
                sys.exit(f"FAIL  {INNER}: unpacking {m.filename!r} would pass {MAX_UNPACKED} bytes in all")
            body = z.read(m)
            budget -= len(body)
            with open(os.path.join(dest, name), "wb") as f:
                f.write(body)
    if not os.path.isfile(os.path.join(dest, NEEDED)):
        sys.exit(f"FAIL  {NEEDED} not in {INNER}")
    write_manifest(man)
    print(f"unpacked {INNER} -> verify/raw/{INNER_DEST}/ ({NEEDED} present); manifest {MANIFEST}")


if __name__ == "__main__":
    main()
