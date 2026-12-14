#!/usr/bin/env python3
"""Audit Markdown note definitions, references, source exceptions and physical pages."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import hashlib
import io
import re

import fitz
import numpy as np

from build_review import json_lines, read_bundle, split_document
from layout import INDEX, ROOT, MANIFESTS, POLICY, REVIEW
from pdf_scan import gray_pixels

REPORT = MANIFESTS / "footnote_audit.csv"
REF = re.compile(r"\[\^(\d+)\]")
DEF = re.compile(r"^\[\^(\d+)\]:\s+(.+)$", re.S)


def inspect_document(meta, doc):
    """Reconcile one stored reading with the independent Markdown file and note locations."""
    path = meta["id"]
    sha, blocks = split_document((ROOT / path).read_text(encoding="utf-8"))
    if blocks != doc["a"] or sha != meta["sha"]:
        raise ValueError(f"{path} differs from the viewer. Rebuild the comparisons first.")
    in_notes = False
    entries, refs, unassigned = {}, set(), []
    for block, page in zip(blocks, doc["page"]["a"], strict=True):
        if block == "## Notes":
            in_notes = True
        elif not in_notes:
            refs.update(map(int, REF.findall(block)))
        elif match := DEF.match(block):
            n = int(match[1])
            if n in entries or not match[2].strip() or not page:
                raise ValueError(f"{path} has a duplicate, empty or unlocated note {n}")
            entries[n] = (match[2], page)
        elif block.startswith("- ") and page:
            unassigned.append(page)
        else:
            raise ValueError(f"{path} contains unexpected content under Notes")
    if refs - entries.keys():
        raise ValueError(f"{path} references undefined notes {refs - entries.keys()}")
    explained = meta.get("exceptions", {})
    # Do not rewrite what the agency printed. Normalize only for this sequence check.
    sequence = [3 if n == 33 and explained.get("33") == "printed_33" else n for n in entries]
    if unassigned and explained.get("unassigned") == "duplicate_3":
        sequence.insert(0, 1)
    if sequence != list(range(1, len(sequence) + 1)) or len(unassigned) > 1:
        raise ValueError(f"{path} requires an inspection of printed note numbers")
    if len(unassigned) != int("unassigned" in explained):
        raise ValueError(f"{path} has unexpected unlabeled text")
    if any(k != "unassigned" and int(k) not in entries for k in explained):
        raise ValueError(f"{path} has a stale source exception")
    redacted, missing = [], []
    for n, (text, page) in entries.items():
        if not 1 <= page <= meta["pages"]:
            raise ValueError(f"{path} has invalid source page {page}")
        reason = explained.get(str(n))
        if text.strip(". ") == "[redacted]":
            redacted.append(n)
            if reason not in ("redacted", "redacted_gap"):
                raise ValueError(f"{path} needs a redaction check for note {n}")
        if text.startswith("[No readable footnote text"):
            missing.append(n)
            if reason != "unavailable":
                raise ValueError(f"{path} needs an unavailable-text check for note {n}")
    if meta["notes"] != len(entries) + len(unassigned):
        raise ValueError(f"{path} has an inconsistent note count")
    return {
        "markdown_path": path, "source_sha256": sha,
        "numbered_entries": len(entries), "linked_entries": len(refs),
        "unlinked_labels": " ".join(map(str, sorted(entries.keys() - refs))),
        "unassigned_entries": len(unassigned),
        "fully_redacted_labels": " ".join(map(str, redacted)),
        "unavailable_labels": " ".join(map(str, missing)),
        "source_exceptions": " ".join(f"{k}={v}" for k, v in explained.items()),
        "note_at_page": " ".join([f"?@{page}" for page in unassigned] +
                                 [f"{n}@{page}" for n, (_, page) in entries.items()]),
    }


def printed_rule(page):
    """Find the common two-inch rule in page pixels independently of PDF font flags."""
    width, height = page.rect.width, page.rect.height
    if page.rotation or width > 1100 or height > 1200:
        return []
    pixels = gray_pixels(page, 2)
    black = pixels < 173
    start, end = round(height * .36), round(height * 1.85)
    band = black[start-2:end+2, round(width*.275):round(width*.66)]
    # Allow mild skew across the separator. A table or redaction edge can
    # resemble a rule, so also require the right width and margin position.
    continuous = np.logical_or.reduce([band[i:i+end-start] for i in range(5)]).mean(axis=1) > .90
    runs = np.flatnonzero(np.diff(np.pad(continuous.astype(np.int8), 1))).reshape(-1, 2)
    rules = []
    for a, b in runs:
        if b-a > 14:
            continue
        y = start + (a+b)//2
        line = black[y-3:y+4].any(axis=0)
        left = right = round(width * .47)
        while left > 1 and (line[left] or line[left-1] or line[left-2]):
            left -= 1
        while right < len(line)-2 and (line[right] or line[right+1] or line[right+2]):
            right += 1
        if abs(left/2-72) <= 10 and abs((right-left)/2-144) < 6:
            rules.append((left/2, y/2))
    return rules


def check_source(job):
    """Identify previously unrecorded small raised labels under printed separators."""
    rel, sha, pages, labels = job
    path = ROOT / rel
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(f"{rel} has a different source hash")
    inspected = markers = 0
    alerts = []
    with fitz.open(path) as pdf:
        if len(pdf) != pages:
            raise ValueError(f"Source page count changed for {rel}")
        for page in pdf:
            rules = printed_rule(page)
            rules.extend((d["rect"].x0, d["rect"].y0) for d in page.get_drawings()
                         if abs(d["rect"].width - 144) < 5 and d["rect"].height < 2 and
                         .085*page.rect.width < d["rect"].x0 < .20*page.rect.width)
            if not rules:
                continue
            inspected += 1
            flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
            for block in page.get_text("dict", flags=flags)["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        x, y = span["origin"]
                        s = span["text"].strip()
                        # Require alignment with the rule start. Box edges inside
                        # redacted lines are sometimes recognized as two tiny 1s.
                        if not (span["size"] <= 8.65 and re.fullmatch(r"[1-9]\d?", s) and
                                any(abs(x-left) < 7 and top+3 < y < .92*page.rect.height
                                    for left, top in rules)):
                            continue
                        markers += 1
                        if s not in labels:
                            alerts.append(f"{rel} page {page.number+1} — inspect printed candidate {s}")
    return pages, inspected, markers, alerts


def audit(sources=False, jobs=8):
    index = {r["markdown_rel_path"]: r for r in json_lines(INDEX)}
    records, pdfs, totals = [], [], Counter()
    for meta, doc in read_bundle(REVIEW):
        record = inspect_document(meta, doc)
        row = index.pop(meta["id"])
        if record["unlinked_labels"] != " ".join(map(str, row.get("unlinked_footnotes", []))):
            raise ValueError(f"Unlinked label mismatch for {meta['id']}")
        if record["unassigned_entries"] != row.get("unassigned_notes", 0):
            raise ValueError(f"Unassigned count mismatch for {meta['id']}")
        if meta.get("exceptions", {}) != row.get("source_note_exceptions", {}):
            raise ValueError(f"Source exception mismatch for {meta['id']}")
        records.append(record)
        if meta["kind"] != POLICY:
            labels = {s.split("@")[0] for s in record["note_at_page"].split()}
            pdfs.append((meta["pdf"], meta["sha"], meta["pages"], labels))
            for k in ("numbered_entries", "linked_entries", "unassigned_entries"):
                totals[k] += record[k]
        else:
            totals["policy_notes"] = record["numbered_entries"]
    if index or not records:
        raise ValueError("Viewer and Markdown index have different document sets")
    print(f"Checked {len(pdfs):,} decisions and the policy chapter. {dict(totals)}", flush=True)
    if sources:
        counts, alerts = Counter(), []
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for pages, inspected, markers, issues in pool.map(check_source, pdfs, chunksize=6):
                counts["pages"] += pages
                counts["pages_with_rules"] += inspected
                counts["small_digit_candidates"] += markers
                alerts.extend(issues)
        print(f"Independent page check {dict(counts)}")
        if alerts:
            raise ValueError("\n".join(alerts))
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=records[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(sorted(records, key=lambda r: r["markdown_path"]))
    return text.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", action="store_true", help="Also check local source PDFs and inspect page pixels")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--write", action="store_true", help="Replace the report after all requested checks pass")
    args = parser.parse_args()
    output = audit(sources=args.sources, jobs=args.workers)
    if args.write:
        REPORT.write_text(output, encoding="utf-8")
    elif output != REPORT.read_text(encoding="utf-8"):
        parser.error("The saved audit differs from this run. Check the sources and regenerate the report.")


if __name__ == "__main__":
    main()
