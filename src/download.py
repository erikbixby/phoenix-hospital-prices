#!/usr/bin/env python3
"""Download every status=ok price file listed in hospitals.csv into raw/.

Polite by design: one request at a time, a pause between requests, a generic
User-Agent, exponential back-off on errors. Resumable: partial downloads live in
`<name>.part` with a `.part.json` sidecar (validator + offset) and continue with an
HTTP Range request when the server allows it; if the server ignores Range or the
remote file changed, the download restarts from zero. Files already complete
(listed in raw/manifest.csv and the same size on disk) are skipped.

Order: every URL is HEADed first, then files download smallest first, so the
21.5 GB Mayo file comes last and the extractor can work on the rest meanwhile.

Usage:  python -I src/download.py [--only CCN,CCN]
It is a long run (about 24 GB). On a shared Linux machine, cap its memory and give it low CPU and I/O
priority, e.g.:
  systemd-run --user --scope -p MemoryMax=4G -p MemorySwapMax=0 \
      nice -n 19 ionice -c3 python -I src/download.py

Standard library only. Downloaded files are untrusted data and are never executed.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOSPITALS = ROOT / "hospitals.csv"
RAW = ROOT / "raw"
FILES = RAW / "files"
MANIFEST = RAW / "manifest.csv"
MANIFEST_COLS = ["ccn", "url", "local_path", "bytes", "sha256", "downloaded_at",
                 "http_last_modified", "archive_path", "archive_sha256"]

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) price-transparency-research/1.0"
PAUSE_S = 2.0            # between requests to any host
CHUNK = 1 << 20          # 1 MiB
MAX_TRIES = 5
EXT = {"csv_tall": "csv", "csv_wide": "csv", "json": "json", "zip": "zip"}
ZIP_MAX_INNER = 20 << 30  # refuse to extract a member larger than 20 GiB
ZIP_MAX_RATIO = 400       # or one that claims an absurd compression ratio


def log(msg: str) -> None:
    print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def read_hospitals(path: Path = HOSPITALS) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def jobs_from_hospitals(rows: list[dict]) -> list[dict]:
    """One job per distinct URL among status=ok rows (several CCNs may share a file)."""
    by_url: dict[str, dict] = {}
    for r in rows:
        if r["status"].strip() != "ok" or not r["mrf_url"].strip():
            continue
        url = r["mrf_url"].strip()
        fmt = r["mrf_format"].strip()
        if fmt not in EXT:
            raise SystemExit(f"hospitals.csv: unknown mrf_format {fmt!r} for {r['ccn']}")
        job = by_url.setdefault(url, {"url": url, "format": fmt, "ccns": []})
        job["ccns"].append(r["ccn"].strip())
    for job in by_url.values():
        job["name"] = safe_name(job["ccns"][0]) + "." + EXT[job["format"]]
    return list(by_url.values())


def safe_name(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)[:120]


def request(url: str, method: str = "GET", headers: dict | None = None):
    h = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    h.update(headers or {})
    req = urllib.request.Request(url, method=method, headers=h)
    return urllib.request.urlopen(req, timeout=120)


def with_retries(fn, what: str):
    delay = 5.0
    for attempt in range(1, MAX_TRIES + 1):
        try:
            return fn()
        except urllib.error.HTTPError as e:
            if e.code in (400, 401, 403, 404, 410):
                raise
            err = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            err = repr(e)
        if attempt == MAX_TRIES:
            raise RuntimeError(f"{what}: gave up after {MAX_TRIES} tries ({err})")
        log(f"  {what}: {err}; retry {attempt}/{MAX_TRIES - 1} in {delay:.0f}s")
        time.sleep(delay)
        delay = min(delay * 2, 300)


def head(url: str) -> dict:
    def go():
        with request(url, "HEAD") as r:
            return {"length": int(r.headers.get("Content-Length") or 0) or None,
                    "last_modified": r.headers.get("Last-Modified", ""),
                    "etag": r.headers.get("ETag", ""),
                    "final_url": r.geturl()}
    try:
        return with_retries(go, f"HEAD {url}")
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}"}
    except RuntimeError as e:
        return {"error": str(e)}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(CHUNK * 8):
            h.update(b)
    return h.hexdigest()


def read_manifest() -> dict[str, dict]:
    if not MANIFEST.exists():
        return {}
    with open(MANIFEST, newline="", encoding="utf-8") as f:
        return {(r["ccn"], r["url"]): r for r in csv.DictReader(f)}


def write_manifest(rows: dict) -> None:
    tmp = MANIFEST.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLS, lineterminator="\n")
        w.writeheader()
        for k in sorted(rows):
            w.writerow({c: rows[k].get(c, "") for c in MANIFEST_COLS})
    os.replace(tmp, MANIFEST)


def fetch(url: str, dest: Path) -> dict:
    """Download url to dest, resuming from dest.part when possible. Returns HTTP metadata."""
    part = dest.with_name(dest.name + ".part")
    side = dest.with_name(dest.name + ".part.json")
    meta = json.loads(side.read_text()) if side.exists() and part.exists() else {}
    offset = part.stat().st_size if part.exists() and meta else 0

    def go():
        nonlocal offset
        # re-read the true size on every attempt: a failed attempt may have written
        # part of a chunk after the last offset update
        offset = part.stat().st_size if part.exists() and meta else 0
        headers = {}
        if offset and (meta.get("etag") or meta.get("last_modified")):
            # closed range when the length is known: Azure Blob Storage (anonymous requests, old default API
            # version) ignores an open-ended "bytes=N-" and sends the whole file (found 2026-12-20 on Mayo's file)
            end = f"{meta['length'] - 1}" if meta.get("length") else ""
            headers["Range"] = f"bytes={offset}-{end}"
            headers["If-Range"] = meta.get("etag") or meta["last_modified"]
        with request(url, "GET", headers) as r:
            status = r.status
            if status == 206:
                cr = r.headers.get("Content-Range", "")
                if not cr.startswith(f"bytes {offset}-"):
                    raise RuntimeError(f"unexpected Content-Range {cr!r} for offset {offset}")
                mode = "ab"
                log(f"  resuming at {offset:,} bytes")
            else:
                if offset:
                    log("  server sent the whole file (no range or file changed); restarting")
                offset, mode = 0, "wb"
                meta.clear()
                meta.update({"etag": r.headers.get("ETag", ""),
                             "last_modified": r.headers.get("Last-Modified", ""),
                             "length": int(r.headers.get("Content-Length") or 0) or None})
                side.write_text(json.dumps(meta))
            total = (meta.get("length") or 0)
            done, last = offset, time.time()
            with open(part, mode) as f:
                while chunk := r.read(CHUNK):
                    f.write(chunk)
                    done += len(chunk)
                    offset = done
                    if time.time() - last > 30:
                        pct = f" ({done / total:.0%})" if total else ""
                        log(f"  {done / 1e6:,.0f} MB{pct}")
                        last = time.time()
        if meta.get("length") and offset != meta["length"]:
            raise ConnectionError(f"short read: {offset} of {meta['length']} bytes")
        return meta

    m = with_retries(go, f"GET {url}")
    os.replace(part, dest)
    side.unlink(missing_ok=True)
    return m


def extract_zip(zpath: Path, out_dir: Path) -> Path:
    """Extract the single price file from an untrusted zip, safely. Returns its path."""
    with zipfile.ZipFile(zpath) as z:
        members = [i for i in z.infolist() if not i.is_dir()
                   and not i.filename.startswith("__MACOSX")
                   and i.filename.lower().endswith((".csv", ".json"))]
        if len(members) != 1:
            raise RuntimeError(f"{zpath.name}: expected 1 csv/json member, found "
                               f"{[i.filename for i in z.infolist()]}")
        info = members[0]
        if info.file_size > ZIP_MAX_INNER or (
                info.compress_size and info.file_size / info.compress_size > ZIP_MAX_RATIO):
            raise RuntimeError(f"{zpath.name}: member {info.filename} too large / ratio")
        # never trust the member path: write to a fixed, sanitised name
        base = safe_name(Path(info.filename.replace("\\", "/")).name) or "inner"
        dest = out_dir / f"{zpath.stem}__{base}"
        tmp = dest.with_name(dest.name + ".tmp")
        written = 0
        with z.open(info) as src, open(tmp, "wb") as dst:
            while b := src.read(CHUNK):
                written += len(b)
                if written > info.file_size:
                    raise RuntimeError("zip member larger than declared")
                dst.write(b)
        os.replace(tmp, dest)
        return dest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", help="comma-separated CCNs to download (default: all ok rows)")
    ap.add_argument("--verify", action="store_true",
                    help="re-hash files already complete instead of trusting size")
    ap.add_argument("--max-bytes", type=float, default=None,
                    help="skip files whose HEAD size exceeds this many bytes (e.g. 5e9)")
    args = ap.parse_args(argv)

    FILES.mkdir(parents=True, exist_ok=True)
    jobs = jobs_from_hospitals(read_hospitals())
    if args.only:
        want = set(args.only.split(","))
        jobs = [j for j in jobs if want & set(j["ccns"])]
    manifest = read_manifest()

    def complete(job) -> bool:
        rows = [manifest.get((c, job["url"])) for c in job["ccns"]]
        if not all(rows):
            return False
        p = ROOT / rows[0]["local_path"]
        if not p.exists() or p.stat().st_size != int(rows[0]["bytes"]):
            return False
        return not args.verify or sha256_of(p) == rows[0]["sha256"]

    todo = []
    for job in jobs:
        if complete(job):
            log(f"skip (complete): {job['name']}")
            continue
        job["head"] = head(job["url"])
        time.sleep(PAUSE_S)
        if "error" in job["head"]:
            log(f"HEAD failed for {job['ccns']}: {job['head']['error']} (will still try GET)")
        todo.append(job)
    todo.sort(key=lambda j: j["head"].get("length") or 0)

    failures = []
    for job in todo:
        size = job["head"].get("length")
        if args.max_bytes and size and size > args.max_bytes:
            log(f"skip (over --max-bytes): {job['name']} {size:,} bytes")
            continue
        dest = FILES / job["name"]
        log(f"GET {job['url']}  ->  {dest.relative_to(ROOT)}"
            + (f"  ({size / 1e6:,.1f} MB)" if size else ""))
        try:
            meta = fetch(job["url"], dest)
        except Exception as e:  # noqa: BLE001 - report and move on to the next host
            log(f"  FAILED: {e}")
            failures.append((job["ccns"], str(e)))
            time.sleep(PAUSE_S)
            continue
        archive_path = archive_sha = ""
        local = dest
        if job["format"] == "zip":
            archive_path, archive_sha = str(dest.relative_to(ROOT)), sha256_of(dest)
            local = extract_zip(dest, FILES)
            log(f"  extracted {local.name}")
        digest = sha256_of(local)
        now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        for ccn in job["ccns"]:
            manifest[(ccn, job["url"])] = {
                "ccn": ccn, "url": job["url"], "local_path": str(local.relative_to(ROOT)),
                "bytes": local.stat().st_size, "sha256": digest, "downloaded_at": now,
                "http_last_modified": meta.get("last_modified", ""),
                "archive_path": archive_path, "archive_sha256": archive_sha}
        write_manifest(manifest)
        log(f"  done: {local.stat().st_size:,} bytes sha256 {digest[:12]}")
        time.sleep(PAUSE_S)

    write_manifest(manifest)
    if failures:
        log("FAILURES:")
        for ccns, err in failures:
            log(f"  {ccns}: {err}")
        return 1
    log("all done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
