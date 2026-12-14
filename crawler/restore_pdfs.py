#!/usr/bin/env python3
"""Restore selected official AAO PDFs without changing the corpus or its manifests."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

from crawl_aao_niw import Fetcher, SourceRecord, download_binary, load_existing_manifest, sha256_file
from layout import B5, MANIFESTS, ROOT


def select(rows, names, year=None):
    available = [r for r in rows if r.kind == B5 and r.status in {"downloaded", "existing"}
                 and (year is None or Path(r.rel_path).parent.name == str(year))]
    if not names:
        return available
    selected = {}
    for name in names:
        key = name.removeprefix("pdfs/").removeprefix("markdown/cases/").removeprefix("cases/")
        key = re.sub(r"\.(md|pdf)$", "", key, flags=re.I).upper()
        options = [r for r in available if key in (Path(r.file_name).stem.upper(),
                   Path(r.rel_path).relative_to("pdfs").with_suffix("").as_posix().upper())]
        if len(options) != 1:
            raise ValueError(f"Found {len(options)} matches for {name}. Use the folder year and filename.")
        selected[options[0].rel_path] = options[0]
    return list(selected.values())


def restore(record: SourceRecord, root: Path, fetcher: Fetcher) -> str:
    url = urlsplit(record.file_url)
    if (url.scheme, url.hostname) != ("https", "www.uscis.gov") or not record.sha256:
        raise ValueError("Expected a USCIS download URL and a source hash")
    if not re.fullmatch(r"pdfs/\d{4}/[A-Za-z0-9_-]+\.pdf", record.rel_path, re.I):
        raise ValueError("Expected a PDF in the archived year directory")
    dest = root / record.rel_path
    if not dest.resolve().is_relative_to(root.resolve()):
        raise ValueError("Download would leave the specified directory")
    if dest.exists():
        if sha256_file(dest) != record.sha256:
            raise ValueError("Local PDF differs from the recorded version. Left it unchanged.")
        return "verified"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
        path, digest, *_ = download_binary(fetcher, record.file_url, Path(folder) / dest.name)
        if digest != record.sha256:
            raise ValueError("USCIS returned a different version. No file installed.")
        # Install only if a concurrent restore has not already created this name.
        dest.hardlink_to(path)
    return "restored"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", help="Filename, Markdown path or year/name, with or without extension")
    parser.add_argument("--year", type=int, help="Limit to a USCIS folder year")
    parser.add_argument("--all", action="store_true", help="Restore every indexed B5 PDF")
    parser.add_argument("--out", type=Path, default=ROOT, help="Distribution root")
    parser.add_argument("--list", action="store_true", help="Show paths without downloading")
    args = parser.parse_args(argv)
    if not args.cases and args.year is None and not args.all:
        parser.error("Choose a case, --year, or --all.")
    if args.all and (args.cases or args.year):
        parser.error("Use --all alone to restore the entire collection.")
    try:
        rows = select(load_existing_manifest(MANIFESTS / "manifest_downloaded_all.jsonl"), args.cases, args.year)
    except ValueError as error:
        parser.error(str(error))
    if not rows:
        parser.error("No archived PDFs matched.")
    if args.list:
        print("\n".join(r.rel_path for r in rows))
        return 0
    counts = Counter()
    fetcher = Fetcher(delay=0.65)
    for i, row in enumerate(rows, 1):
        try:
            result = restore(row, args.out, fetcher)
        except Exception as error:
            print(f"{row.rel_path} — {error}")
            result = "failed"
        counts[result] += 1
        if len(rows) <= 10 or i % 100 == 0:
            print(f"{i}/{len(rows)}  {row.rel_path}  {result}", flush=True)
    print(", ".join(f"{n} {label}" for label, n in sorted(counts.items())))
    return int(bool(counts["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
