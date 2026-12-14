#!/usr/bin/env python3
"""Build a portable, offline HTML comparison of AAO decision extractions."""

from __future__ import annotations

import argparse
import base64
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import csv
import tempfile

import fitz
from PIL import Image
from bs4 import BeautifulSoup

from layout import INDEX, ROOT, TOOL, MANIFESTS, WORK, DHANASAR, POLICY, EXPORT, POLICY_SNAPSHOT, POLICY_NAME, REVIEW
from policy import page_origins
import legacy_extract

from pdf_layout import extract_pdf_layout_pages
from pdf_scan import ScanRepair, gray_pixels
from pdf_to_markdown import html_markdown, markdown_output_rel_path, pdf_markdown_pages

ASSETS = TOOL / "review_app"
BASELINE = "before-december-2026"
BATCH_SIZE = 24
NOTE = re.compile(r"^\[\^(\d+)\]:")
WORD = re.compile(r"\[\^\d+\]|\[redacted\]|\w+(?:['’]\w+)*|[^\w\s]")
SHA = re.compile(r'^sha256: "([a-f0-9]{64})"$', re.M)


def json_lines(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def split_document(text: str) -> tuple[str, list[str]]:
    """Drop the metadata and repeated catalog title, retaining every body block."""
    _, header, document = text.split("---\n", 2)
    sha = SHA.search(header)
    if not sha or not document.startswith("# "):
        raise ValueError("Malformed decision front matter or missing title")
    blocks = [block.strip() for block in re.split(r"\n{2,}", document.split("\n", 1)[1]) if block.strip()]
    if not blocks:
        raise ValueError("No decision text")
    return sha[1], blocks


def read_bundle(viewer: Path):
    """Read embedded data only. A distributed copy needs no Git history to rebuild."""
    if not viewer.is_file():
        return

    def parts():
        with viewer.open(encoding="utf-8") as file:
            for line in file:
                if line.startswith('<script type="application/octet-stream" id="'):
                    name, rest = line.split('id="', 1)[1].split('">', 1)
                    yield name, rest.split("<", 1)[0]

    def decode(data):
        return json.loads(gzip.decompress(base64.b64decode(data, validate=True)))

    catalog = decode(next(blob for name, blob in parts() if name == "catalog"))
    records = (doc for name, blob in parts() if name.startswith("part-") for doc in decode(blob))
    yield from zip(catalog["cases"], records, strict=True)


def previous_documents(viewer: Path):
    """Preserve the recorded comparison, keyed by PDF content across directory changes."""
    return {entry["sha"]: (doc["b"], doc["page"]["b"], entry["new"])
            for entry, doc in read_bundle(viewer) if entry.get("kind") != POLICY}


def legacy_pages(blocks):
    """Recover block origins from the old extractor, keeping page marks out of the reader."""
    text, pages = [], []
    page = None
    for block in blocks:
        if marker := re.fullmatch(r"## Page (\d+)", block):
            page = int(marker[1])
            continue
        if block == "## Notes":
            page = None
        text.append(block)
        pages.append(page)
    return text, pages


def map_pages(blocks, extracted, pages):
    """Only link exact blocks, including when a saved Markdown file was hand-edited."""
    if blocks == extracted:
        return pages
    result = [None] * len(blocks)
    for i, j, size in SequenceMatcher(None, blocks, extracted, autojunk=False).get_matching_blocks():
        result[i:i+size] = pages[j:j+size]
    return result


def reconstruct(path: Path):
    """Reproduce the earlier reading in memory for PDFs without an archived comparison."""
    pages, _, notes = legacy_extract.pdf_markdown_pages(path)
    blocks = []
    for i, text in enumerate(pages, 1):
        blocks.append(f"## Page {i}")
        blocks.extend(text.split("\n\n") if text else ["[No extractable text on this page.]"])
    if notes:
        blocks.extend(["## Notes", *notes])
    return legacy_pages([b.strip() for b in blocks if b.strip()])


def load_decisions(viewer: Path = REVIEW):
    entries = [r for r in json_lines(INDEX) if r["status"] == "converted"]
    manifest = {r["rel_path"]: r for r in json_lines(MANIFESTS / "manifest_downloaded_all.jsonl")}
    expected = {p for p, r in manifest.items() if r["kind"] != EXPORT and r["status"] in ("existing", "downloaded")}
    if not entries or {e["source_rel_path"] for e in entries} != expected:
        raise ValueError("The conversion index is incomplete. Convert the full corpus first.")
    if len({e["markdown_rel_path"] for e in entries}) != len(entries):
        raise ValueError("Duplicate Markdown paths")
    older = previous_documents(viewer)
    with (MANIFESTS / "extraction_review_2026-12-14.csv").open(encoding="utf-8") as f:
        original_review = {row["markdown_path"] for row in csv.DictReader(f)}
    tasks = []
    for entry in entries:
        path = entry["markdown_rel_path"]
        source = manifest[entry["source_rel_path"]]
        if Path(path) != Path("markdown") / markdown_output_rel_path(source["rel_path"]):
            raise ValueError(f"Unexpected decision path {path}")
        sha, current = split_document((ROOT / path).read_text(encoding="utf-8"))
        if sha != source["sha256"]:
            raise ValueError(f"Markdown and manifest hashes differ for {path}")
        entry["initialReview"] = path in original_review
        if source["kind"] != POLICY:
            if hashlib.sha256((ROOT / source["rel_path"]).read_bytes()).hexdigest() != sha:
                raise ValueError(f"Original PDF has changed for {path}")
        previous, pages, rebuilt = older.get(sha, (None, None, True))
        tasks.append((entry, source, previous, current, rebuilt, pages))
    return sorted(tasks, key=lambda task: (task[1]["decision_date"] or "", task[1]["file_name"]), reverse=True)


def issues_for(row):
    flags = []
    if row.get("pdf_date"):
        flags.append("date")
    if row.get("unassigned_notes"):
        flags.append("unassigned")
    return flags + [str(n) for n in row.get("unlinked_footnotes", [])]


def source_pages(source, after, flags):
    """Assign the first physical page of each paragraph, including relocated notes."""
    path = ROOT / source["rel_path"]
    tess = ROOT / WORK / "tessdata"
    scan = ScanRepair(path, tess, ROOT / WORK / "ocr_cache") if (tess / "eng.traineddata").exists() else None
    locations = {"date": 1}
    body, _, notes = pdf_markdown_pages(path, scan=scan, note_locations=locations)
    extracted, pages = [], []
    for number, page in enumerate(body, 1):
        for block in re.split(r"\n{2,}", page):
            if block.strip():
                extracted.append(block.strip())
                pages.append(number)
    if notes:
        extracted.append("## Notes")
        pages.append(None)
        for note in notes:
            marker = NOTE.match(note)
            extracted.append(note)
            pages.append(locations[marker[1] if marker else "unassigned"])
    scans = source_excerpts(path, flags, locations, scan) if flags else []
    return map_pages(after, extracted, pages), scans


def source_excerpts(path, flags, locations, scan):
    """Render the original printed date or note area for one-click verification."""
    if flags != ["date"]:
        pages, _ = extract_pdf_layout_pages(path, scan)
    result = {}
    with fitz.open(path) as doc:
        for flag in flags:
            number = locations.get(flag)
            if not number:
                raise ValueError(f"Could not locate flag {flag} in {path}")
            region = (number, flag == "date")
            if region in result:
                result[region]["flags"].append(flag)
                continue
            p = doc[number - 1]
            if flag == "date":
                dates = p.search_for("Date")
                y = dates[0].y0 if dates else 155
                clip = fitz.Rect(55, y - 26, p.rect.width - 35, y + 53)
            else:
                note_tops = [b.bbox[1] for b in pages[number - 1] if b.note_area]
                clip = fitz.Rect(51, min(note_tops, default=p.rect.height - 130) - 18,
                                 p.rect.width - 28, p.rect.height - 52)
            # One grayscale preview supports both the focused crop and the
            # whole printed page, without shipping a PDF viewer or fetching URLs.
            pixels = Image.fromarray(gray_pixels(p, 2))
            image = BytesIO()
            pixels.quantize(colors=8).save(image, format="PNG", bits=4, optimize=True)
            clip &= p.rect
            result[region] = {
                "page": number, "flags": [flag],
                "image": base64.b64encode(image.getvalue()).decode("ascii"),
                "crop": [round(v * 2) for v in (clip.x0, clip.y0, clip.width, clip.height)],
            }
    return list(result.values())


def compact(text):
    return re.sub(r"[\W_]+", "", text.replace("[redacted]", "").casefold())


def line_top(block, text, tops):
    """Look for an unambiguous fragment near the start of a passage on its known page."""
    start = compact(block[:120])
    if len(start) < 6:
        return 0
    size = min(24, len(start))
    for pos in range(0, min(45, len(start) - size + 1), 4):
        fragment = start[pos:pos+size]
        i = text.find(fragment)
        if i >= 0 and text.find(fragment, i+1) < 0:
            return tops[i]
    return 0


def add_positions(path, payload):
    """Store only coordinates, never the PDF's raw text layer. Zero means page top."""
    y = {side: [0] * len(payload[side]) for side in ("a", "b")}
    dims = []
    with fitz.open(path) as doc:
        for page in doc:
            dims.append([round(page.rect.width), round(page.rect.height)])
            if page.rotation:
                continue
            parts, tops = [], []
            flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
            for b in page.get_text("dict", sort=True, flags=flags)["blocks"]:
                for line in b.get("lines", []):
                    segment = compact("".join(s["text"] for s in line["spans"]))
                    parts.append(segment)
                    top = max(0, min(dims[-1][1], round(line["bbox"][1])))
                    tops.extend([top] * len(segment))
            text = "".join(parts)
            for side in y:
                for i, number in enumerate(payload["page"][side]):
                    if number == page.number + 1:
                        y[side][i] = line_top(payload[side][i], text, tops)
    payload.update(y=y, dims=dims)


def body_and_notes(blocks):
    body, notes = [], []
    end = False
    for i, block in enumerate(blocks):
        if block == "## Notes":
            end = True
        elif marker := NOTE.match(block):
            notes.append((marker[1], i, not end))
        elif end:
            notes.append(("unassigned", i, False))
        else:
            body.append(i)
    return body, notes


def token_stream(blocks, indices):
    words, owners = [], []
    for pos, i in enumerate(indices):
        tokens = blocks[i].casefold().split()
        words.extend(tokens)
        owners.extend([pos] * len(tokens))
    return words, owners


def align_body(before, after, left, right):
    """Align paragraphs by shared words, retaining one-to-many splits and joins."""
    tokens, owners = token_stream(before, left)
    other, others = token_stream(after, right)
    links = Counter()
    for a, b, size in SequenceMatcher(None, tokens, other).get_matching_blocks():
        for offset in range(size):
            links[owners[a + offset], others[b + offset]] += 1
    # Matching word runs are monotonic. Consecutive links sharing a
    # paragraph belong together, even when a page boundary disappeared.
    groups = []
    for (a, b), common in links.items():
        s, t = before[left[a]], after[right[b]]
        if s != t and common < min(4, max(2, min(len(s), len(t)) // 32)):
            continue
        if groups and (a == groups[-1][1] or b == groups[-1][3]):
            groups[-1][1], groups[-1][3] = a, b
        else:
            groups.append([a, a, b, b])
    old_pos = new_pos = 0
    for a, last_a, b, last_b in groups:
        if a > old_pos or b > new_pos:
            yield left[old_pos:a], right[new_pos:b]
        yield left[a:last_a + 1], right[b:last_b + 1]
        old_pos, new_pos = last_a + 1, last_b + 1
    if old_pos < len(left) or new_pos < len(right):
        yield left[old_pos:], right[new_pos:]


def marked_ranges(text, matches, ranges):
    """Use UTF-16 offsets for String.slice in browsers, including non-BMP glyphs."""
    result = []
    for start, end in ranges:
        if start == end:
            continue
        x, y = matches[start].start(), matches[end - 1].end()
        if not text.isascii():
            x = len(text[:x].encode("utf-16-le")) // 2
            y = len(text[:y].encode("utf-16-le")) // 2
        if result and x <= result[-1][1]:
            result[-1][1] = max(y, result[-1][1])
        else:
            result.append([x, y])
    return result


def differences(a, b):
    if a == b:
        return [], []
    left, right = list(WORD.finditer(a)), list(WORD.finditer(b))
    matcher = SequenceMatcher(None, [t[0] for t in left], [t[0] for t in right],
                              autojunk=max(len(left), len(right)) > 800)
    old, new = [], []
    for tag, i, j, x, y in matcher.get_opcodes():
        if tag != "equal":
            old.append((i, j))
            new.append((x, y))
            continue
        # The words can be identical on either side of a corrected gap.
        # Highlight both neighbors so that space-only repairs stay visible.
        for offset in range(1, j - i):
            p, q = i + offset, x + offset
            if a[left[p - 1].end():left[p].start()] != b[right[q - 1].end():right[q].start()]:
                old.append((p - 1, p + 1))
                new.append((q - 1, q + 1))
    return marked_ranges(a, left, old), marked_ranges(b, right, new)


def compare(before, after):
    """Build compare rows without changing the order in the two reading views."""
    left, old_notes = body_and_notes(before)
    right, new_notes = body_and_notes(after)
    rows = []

    def pair(old, new, label="", inline=False):
        a = "\n\n".join(before[i] for i in old)
        b = "\n\n".join(after[i] for i in new)
        row = {"b": old, "a": new}
        if a != b:
            row["diff"] = differences(a, b)
        if label:
            row["note"] = label
        if inline and new:
            row["moved"] = True
        rows.append(row)

    for a, b in align_body(before, after, left, right):
        pair(a, b)
    by_number = defaultdict(deque)
    for label, i, inline in old_notes:
        by_number[label].append((i, inline))
    for label, j, _ in new_notes:
        candidates = by_number[label]
        if candidates:
            i, inline = candidates.popleft()
            pair([i], [j], label, inline)
        else:
            pair([], [j], label)
    for label, candidates in by_number.items():
        for i, _ in candidates:
            pair([i], [], label)
    return rows


def build_policy(entry, source, after):
    # Compare two note placements on the same USCIS text, without mixing versions.
    snapshot = BeautifulSoup((ROOT / POLICY_SNAPSHOT).read_text(encoding="utf-8"), "lxml")
    if snapshot.select_one('meta[name="source-sha256"]')["content"] != source["sha256"]:
        raise ValueError("Rebuild the Policy Manual print copy for this snapshot")
    content = str(snapshot.select_one("#guidance")) + str(snapshot.select_one("#resources"))
    before = html_markdown(content, "local").split("\n\n")
    pairs = compare(before, after)
    payload = {"a": after, "b": before, "rows": pairs, "scans": []}
    page_origins(snapshot, ROOT / entry["print_copy"], payload)
    metadata = {
        "id": entry["markdown_rel_path"], "name": POLICY_NAME, "ref": "USCIS Policy Manual",
        "date": "", "pdfDate": "", "pages": len(payload["dims"]), "kind": POLICY,
        "pdf": entry["print_copy"], "url": source["file_url"], "snapshot": POLICY_SNAPSHOT.as_posix(),
        "sha": source["sha256"], "intro": "Volume 6, Part F, Chapter 5 · Advanced Degree or Exceptional Ability",
        "new": False, "flags": [], "initialReview": False, "exceptions": {},
        "notes": sum(bool(NOTE.match(t)) for t in after),
        "changes": sum("diff" in row or "moved" in row for row in pairs),
    }
    return metadata, payload


def build_case(task):
    entry, source, before, after, rebuilt, before_pages = task
    path = entry["markdown_rel_path"]
    if source["kind"] == POLICY:
        return build_policy(entry, source, after)
    if before is None:
        before, before_pages = reconstruct(ROOT / source["rel_path"])
    flags = issues_for(entry)
    pairs = compare(before, after)
    after_pages, scans = source_pages(source, after, flags)
    caption = " ".join(after[:4])[:400]
    case_id = re.search(r"\bIn Re:\s*([0-9 ]{5,12})", caption, re.I)
    ref = re.sub(r"\s", "", case_id[1]) if case_id else ""
    if not ref and source["kind"] == "precedent_dhanasar":
        ref = "Matter of Dhanasar"
    intro = next((p[:175] for p in after if len(p) > 100 and "etitioner" in p), "")
    # Use the relative path as identity. Two different USCIS PDFs in this
    # collection share the same filename but have different folder years.
    metadata = {
        "id": path, "name": Path(path).stem, "date": source["decision_date"],
        "pdfDate": entry.get("pdf_date", ""), "pages": entry["page_count"],
        "pdf": source["rel_path"], "url": source["file_url"],
        "sha": source["sha256"], "ref": ref, "intro": intro,
        "new": rebuilt, "flags": flags, "kind": source["kind"],
        "initialReview": entry["initialReview"],
        "exceptions": entry.get("source_note_exceptions", {}),
        "notes": sum(bool(NOTE.match(t)) for t in after) + entry.get("unassigned_notes", 0),
        "changes": sum("diff" in row or "moved" in row for row in pairs),
    }
    payload = {"b": before, "a": after, "rows": pairs, "scans": scans,
               "page": {"a": after_pages, "b": before_pages}}
    add_positions(ROOT / metadata["pdf"], payload)
    return metadata, payload


def encode(value):
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(gzip.compress(data, compresslevel=6, mtime=0)).decode("ascii")


def pack(tasks, jobs, output):
    """Embed compressed JSON. The browser decodes only the active batch."""
    metadata, batch = [], []
    with output.open("w", encoding="ascii") as dest, ProcessPoolExecutor(max_workers=jobs) as pool:
        for i, (case, payload) in enumerate(pool.map(build_case, tasks, chunksize=5), 1):
            if case["kind"] in {DHANASAR, POLICY}:
                payload["referencePdf"] = base64.b64encode((ROOT / case["pdf"]).read_bytes()).decode("ascii")
            metadata.append(case)
            batch.append(payload)
            if len(batch) == BATCH_SIZE or i == len(tasks):
                dest.write(f'<script type="application/octet-stream" id="part-{(i-1)//BATCH_SIZE}">{encode(batch)}</script>\n')
                batch = []
            if i % 500 == 0 or i == len(tasks):
                print(f"Compared {i:,} of {len(tasks):,}", flush=True)
        index = {"baseline": BASELINE, "size": BATCH_SIZE, "cases": metadata}
        dest.write(f'<script type="application/octet-stream" id="catalog">{encode(index)}</script>\n')


def assemble(data: Path, output: Path):
    template = (ASSETS / "index.html").read_text(encoding="utf-8")
    template = template.replace("/*STYLE*/", (ASSETS / "style.css").read_text(encoding="utf-8"))
    template = template.replace("/*APP*/", (ASSETS / "app.js").read_text(encoding="utf-8"))
    head, tail = template.split("<!--CASES-->")
    temp = output.with_suffix(".html.part")
    with temp.open("wb") as file, data.open("rb") as source:
        file.write(head.encode("utf-8"))
        while chunk := source.read(1024 * 1024):
            file.write(chunk)
        file.write(tail.encode("utf-8"))
    temp.replace(output)
    print(f"Wrote {output} ({output.stat().st_size / 1_048_576:.1f} MiB)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8, help="Processes for local comparisons")
    args = parser.parse_args()
    if args.workers <= 0:
        parser.error("--workers must be positive")
    with tempfile.TemporaryDirectory(prefix="aao-view-") as tmp:
        bundle = Path(tmp) / "payload"
        pack(load_decisions(), args.workers, bundle)
        assemble(bundle, REVIEW)


if __name__ == "__main__":
    main()
