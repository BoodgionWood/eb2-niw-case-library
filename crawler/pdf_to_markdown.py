#!/usr/bin/env python3
"""Convert AAO decisions and the USCIS policy chapter into reader-facing Markdown."""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import dataclasses
import datetime as dt
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import fitz  # PyMuPDF
from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag
from markdownify import markdownify as md

from layout import (ROOT, WORK, DHANASAR_PDF, EXPORT, PDFS, POLICY, POLICY_NAME,
                    POLICY_PAGE, POLICY_EXPORT, POLICY_PDF, POLICY_SNAPSHOT)
from policy import chapter
from pdf_layout import FIELD, ROMAN_HEADING, PdfTextBlock, extract_pdf_layout_pages
from pdf_scan import ScanRepair


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def safe_md_name(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", path.stem) + ".md"


@dataclasses.dataclass
class ManifestRecord:
    kind: str
    source_url: str
    file_url: str
    file_name: str
    rel_path: str
    decision_date: Optional[str] = None
    decision_year: Optional[int] = None
    title: Optional[str] = None
    category_code: Optional[str] = None
    sha256: Optional[str] = None
    size_bytes: Optional[int] = None
    content_type: Optional[str] = None
    discovered_from: Optional[str] = None
    status: str = "unknown"

    @staticmethod
    def from_dict(d: Dict[str, object]) -> "ManifestRecord":
        fields = {f.name for f in dataclasses.fields(ManifestRecord)}
        return ManifestRecord(**{k: d.get(k) for k in fields})  # type: ignore[arg-type]


def load_manifest(data_root: Path, manifest_root: Path) -> List[ManifestRecord]:
    candidates = [
        manifest_root / "manifest_downloaded_all.jsonl",
        manifest_root / "manifest_planned_all.jsonl",
        data_root / "manifest_downloaded_all.jsonl",
        data_root / WORK / "03_aao_nonprecedent_b5" / "manifest_downloaded.jsonl",
        data_root / "manifest_planned_all.jsonl",
    ]
    manifest_path = next((p for p in candidates if p.exists()), None)
    if not manifest_path:
        raise FileNotFoundError(f"No manifest found under {manifest_root} or {data_root}. Run crawl_aao_niw.py first.")
    records: List[ManifestRecord] = []
    with manifest_path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            records.append(ManifestRecord.from_dict(json.loads(line)))
    return records


def markdown_output_rel_path(source_rel_path: str) -> Path:
    """Map raw source paths to the public Markdown tree, dropping format-only folders."""
    source = Path(source_rel_path)
    if source.is_absolute() or ".." in source.parts:
        raise ValueError("Expected a relative path inside the collection")
    if source in (DHANASAR_PDF, POLICY_PDF):
        return Path(source.stem + ".md")
    if source.parts[0] == PDFS.name:
        return Path("cases", *source.parts[1:]).with_suffix(".md")
    if source.name == POLICY_PAGE:
        return Path(POLICY_NAME + ".md")
    if source.name == POLICY_EXPORT:
        return Path(POLICY_NAME + "_export.md")
    path = source.with_suffix(".md")
    parts = list(path.parts)
    if len(parts) >= 2 and parts[1] in {"pdf", "html"}:
        del parts[1]
    return Path(*parts)


def index_path(path: Path, root: Path) -> str:
    """Publish only repository-relative paths, even for an external conversion directory."""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.resolve().relative_to(root.resolve()).as_posix()


def yaml_escape(value: Optional[object]) -> str:
    if value is None:
        return "null"
    s = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def source_note_exceptions(rec: ManifestRecord) -> dict:
    """Identify a printed discrepancy separately from transcription and OCR."""
    for entry in verified_note_index("source_note_exceptions.jsonl").get(rec.file_name, []):
        if entry["sha256"] == rec.sha256:
            return entry["labels"]
    return {}


def front_matter(rec: ManifestRecord, source_path: Path, page_count: Optional[int] = None) -> str:
    fields = {
        "kind": rec.kind,
        "title": rec.title,
        "decision_date": rec.decision_date,
        "decision_year": rec.decision_year,
        "category_code": rec.category_code,
        "source_url": rec.source_url,
        "file_url": rec.file_url,
        "source_path": str(source_path),
        "sha256": rec.sha256,
        "size_bytes": rec.size_bytes,
        "page_count": page_count,
    }
    lines = ["---"]
    for k, v in fields.items():
        lines.append(f"{k}: {yaml_escape(v)}")
    if notes := source_note_exceptions(rec):
        lines.append(f"source_note_exceptions: {json.dumps(notes, sort_keys=True)}")
    if rec.kind == POLICY:
        lines.append(f'snapshot: "{POLICY_SNAPSHOT.as_posix()}"')
        lines.append(f'print_copy: "{POLICY_PDF.as_posix()}"')
    lines.append("---\n")
    return "\n".join(lines)


def clean_pdf_text(text: str) -> str:
    # Normalize non-breaking spaces and excessive blank lines while preserving page structure.
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()


def clean_markdown_text(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_block_key(text: str) -> str:
    text = text.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def normalize_pdf_line(line: str) -> str:
    line = line.replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    line = line.replace("\u00ad", "-").replace("\u2010", "-")
    line = line.translate(str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"}))
    line = re.sub(r"[ \t]+", " ", line)
    return line.strip()


def clean_inline_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    text = re.sub(r"\s+(?=\[\^\d+\])", "", text)
    return text


def clean_pdf_prose(text: str) -> str:
    """Repair recurrent spacing and glyph errors in the AAO scan layer."""
    text = clean_inline_text(text)
    text = re.sub(r"^['· ]*(?:ORDER|QRDER|ORnER):", "ORDER:", text)
    heading = ROMAN_HEADING.fullmatch(text)
    if heading and heading[1] != "1":
        roman = re.sub("[^IVX]", "I", heading[1])
        text = f"{roman}. {heading[2].rstrip(',')}"
    text = re.sub(r"^l\. (?=Advanced Degree|Substantial Merit|Well-[Pp]ositioned)", "1. ", text)
    text = re.sub(r"\bMatter\s*(?:a[f/]|o[./_]?f|o[lJ/]|[q~]f|\([?~]f)\s*(?=[A-Z])", "Matter of ", text)
    text = re.sub(r"(?<![\w/.-])of(?!f|ten|t\b)(?=[A-Za-z0-9])", "of ", text)
    text = re.sub(r"\bof(?=(?:full|filing|five|foreign|funding)\b)", "of ", text)
    text = re.sub(r"\bof(?=\$\d)", "of ", text)
    text = re.sub(r"\b(a)(preponderance|national|member|range)\b", r"\1 \2", text)
    text = re.sub(r"\b(if|If)(we|USCIS|there)\b", r"\1 \2", text)
    text = re.sub(r"\b(See|see|in|In|the)(Dhanasar|Matter)\b", r"\1 \2", text)
    text = re.sub(r"\bDhanasarstates\b", "Dhanasar states", text)
    text = re.sub(r"\bonthesethreeprongs\b", "on these three prongs", text)
    text = re.sub(r"\b(if|If|that|That|at|for|to|of|in|on|from|by)(the|this|his|her|their|our)\b", r"\1 \2", text)
    text = re.sub(r"\b(of proof|burden|evidence|ability|eligible)to\b", r"\1 to", text)
    text = re.sub(r"(?<=[A-Za-z]) +(['’]s)\b", r"\1", text)
    text = re.sub(r"\b((?:[Ff]orm|FORM)s? +)[1lI]-?140\b", r"\1I-140", text)
    text = re.sub(r"\bI +- *140\b", "I-140", text)
    text = re.sub(r"§\s*[1lI] *[1lI] *5 *3\b", "§ 1153", text)
    text = re.sub(r"§\s*110[lI](?=\()", "§ 1101", text)
    text = re.sub(r"\b10[lI](?=\(a\)\(32\))", "101", text)
    text = re.sub(r"\bChrista(['’]s,? Inc\., 26 I&N Dec\. 537\b)", r"Christo\1", text)
    text = re.sub(r"\bUSC1S\b", "USCIS", text)
    text = re.sub(r"\b[Il1TrJft]&N\s*Dec\.", "I&N Dec.", text)
    text = re.sub(r"\b(?:Specificallv|Spnecifically)\. the\b", "Specifically, the", text)
    text = re.sub(r"\b(I&N Dec\. \d+),(\d+)", r"\1, \2", text)
    text = re.sub(r"\b(C\.F\.R\.|U\.S\.C\.) *(§+)\s*", r"\1 \2 ", text)
    # Correct lookalikes only in the numeric part of these frequent citations.
    # A lettered subsection such as 204.5(l) must remain unchanged.
    text = re.sub(r"(§+ (?:103|204|656)\.)S(?=\()", r"\g<1>5", text)
    text = re.sub(r"(§+ (?:103\.5\(a\)|204\.5\([gk]\)))\(l\)", r"\1(1)", text)
    # Replace the outlines of blank redaction boxes, without trying to
    # reconstruct the redacted contents.
    text = re.sub(r"[.|~]*_{2,}[\s_~|-]*|[~'|]?-{6,}[~'|]?", " [redacted] ", text)
    text = re.sub(r"\[redacted\](?:\s+\[redacted\])+", "[redacted]", text)
    return clean_inline_text(text)


DATE_LINE = re.compile(
    r"\bDA\s*TE\s*[:.;]?\s*([A-Za-z]{2,9}|1 AN|Jl\[LY)(?:[., ]*)"
    r"([\dIlLO](?: *[\dIlL])?)[ .,]*(2[0O][ \"]*[I\d][ \"]*\d)\b", re.I,
)
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


def clean_case_header(text: str) -> str:
    """Normalize scanner errors in the caption, independently of the file name."""
    text = re.sub(r"^(?:ln|In)\s*Re\s*:", "In Re:", text)
    text = re.sub(r"^(?:\[\^\d+\] |[.i] )?MA[ IlT]+[TI]ER\s*(?:OF|01')\s*", "MATTER OF ", text)
    text = re.sub(r"(\bDA ?TE: )(?:(?:WL|mL|ruL) ?Y)\b", r"\1JULY", text, flags=re.I)
    text = re.sub(r"(\bDA ?TE: )(?:WL|mL)\b", r"\1JUL", text, flags=re.I)

    def normalize_date(m: re.Match) -> str:
        month = {"1 AN": "JAN", "Jl[LY": "JULY", "ITJNE": "JUNE"}.get(m[1], m[1])
        mon = month.upper()[:3]
        if mon not in MONTHS:
            return m[0]
        day, year = (re.sub(r'[ "]', "", part.upper()).translate(str.maketrans("ILO", "110"))
                     for part in (m[2], m[3]))
        try:
            dt.date(int(year), MONTHS.index(mon) + 1, int(day))
        except ValueError:
            return m[0]
        return f"Date: {month}{'.' if len(month) == 3 and mon != 'MAY' else ''} {day}, {year}"

    return DATE_LINE.sub(normalize_date, text)


def pdf_review_fields(body: str, rec: ManifestRecord) -> Dict[str, object]:
    """Expose unresolved source discrepancies in the index, outside the decision text."""
    fields: Dict[str, object] = {}
    definitions = set(re.findall(r"^\[\^(\d+)\]:", body, re.M))
    references = set(FOOTNOTE_REF_RE.findall(re.sub(r"^\[\^\d+\]:", "", body, flags=re.M)))
    if definitions - references:
        fields["unlinked_footnotes"] = sorted(map(int, definitions - references))
    unidentified = len(re.findall(r"^- ", body.partition("\n## Notes\n")[2], re.M))
    if unidentified:
        fields["unassigned_notes"] = unidentified
    if definitions and (exceptions := source_note_exceptions(rec)):
        fields["source_note_exceptions"] = exceptions
    if rec.decision_date and rec.kind == "aao_nonprecedent_b5":
        match = re.search(r"\bDate: ([a-zA-Z]{3,9})\.? (\d{1,2}), (\d{4})\b", body[:200])
        if match and match[1][:3].upper() in MONTHS:
            month = MONTHS.index(match[1][:3].upper()) + 1
            date = f"{match[3]}-{month:02}-{int(match[2]):02}"
            if date != rec.decision_date:
                fields["filename_date"] = rec.decision_date
                fields["pdf_date"] = date
    return fields


def join_line_pair(left: str, right: str) -> str:
    """Unwrap words without destroying compounds, file URLs or citation ranges."""
    if re.search(r"\S-$", left) and re.match(r"(?!(?:and|or)\b)[\w(]", right):
        # In these PDFs most line-final hyphens are printed compounds.
        if re.match(r"^(?:tion|tions|ment|ments|ness|ically|ability|ation|ing)\b", right):
            left = left[:-1]
        return left + right
    if re.search(r"(?:https?://|www\.)\S*[/_=]$", left):
        return left + right
    return left + " " + right


def join_wrapped_lines(lines: Sequence[str]) -> str:
    out = ""
    for line in lines:
        line = normalize_pdf_line(line)
        if not line:
            continue
        if not out:
            out = line
        else:
            out = join_line_pair(out, line)
    return clean_pdf_prose(out)


BULLET_RE = re.compile(r"^\s*[•●▪◦‣*-](?:\s+|$)")
SECTION_HEADING_RE = re.compile(r"^(?:[IVX]{1,8}|[A-Z])\.\s+\S+")
KNOWN_PDF_HEADER_RE = [
    re.compile(r"^Non-Precedent Decision of the Administrative Appeals Office$", re.I),
    re.compile(r"^U\.S\. Citizenship and Immigration Services$", re.I),
    re.compile(r"^U\.S\. Department of Homeland Security U\.S\. Citizenship and Immigration Services$", re.I),
    re.compile(r"^Administrative Appeals Office$", re.I),
]


def is_section_heading(text: str) -> bool:
    text = text.strip()
    if len(text) > 115 or len(text) < 3 or "$" in text or text.endswith((".", ";", ",")):
        return False
    if SECTION_HEADING_RE.match(text):
        return True
    return bool(re.fullmatch(r"(?:LEGAL )?(?:BACKGROUND|STANDARD|LAW|ANALYSIS|CONCLUSION|DISCUSSION)", text))


def format_pdf_block_text(text: str) -> str:
    lines = [normalize_pdf_line(line) for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return ""

    if any(BULLET_RE.match(line) for line in lines):
        chunks: List[str] = []
        paragraph: List[str] = []
        item: List[str] = []

        def flush_paragraph() -> None:
            if paragraph:
                chunks.append(join_wrapped_lines(paragraph))
                paragraph.clear()

        def flush_item() -> None:
            if item:
                chunks.append("- " + join_wrapped_lines(item))
                item.clear()

        for line in lines:
            match = BULLET_RE.match(line)
            if match:
                flush_paragraph()
                flush_item()
                item.append(line[match.end() :])
            elif item:
                item.append(line)
            else:
                paragraph.append(line)
        flush_paragraph()
        flush_item()
        return "\n".join(chunk for chunk in chunks if chunk)

    text = join_wrapped_lines(lines)
    if is_section_heading(text):
        return f"### {text}"
    return text


FOOTNOTE_CONTENT_START = r"(?=(?:[A-Z][a-z]|[A-Z]{2,}\b|[AI]\s|\d{1,4}\s+(?:[A-Z][a-z]|[A-Z]{2,}\b|[A-Z]\.)))"
FOOTNOTE_START_RE = re.compile(rf"(?:^|(?<=[.!?\"'])\s+)(\d{{1,2}})\s+{FOOTNOTE_CONTENT_START}")
FOOTNOTE_BLOCK_START_RE = re.compile(rf"^_*\s*\d{{1,2}}\s+{FOOTNOTE_CONTENT_START}")
MALFORMED_ZERO_FOOTNOTE_RE = re.compile(rf"(^|(?<=[.!?\"'])\s+)([1-9])[\u00b0\u00ba]\s+{FOOTNOTE_CONTENT_START}")
ORPHAN_FOOTNOTE_MARKER_RE = re.compile(rf"(?<=[.!?\"'])\s+([a-z])\s+{FOOTNOTE_CONTENT_START}")


def extract_footnote_number(text: str) -> Optional[str]:
    numbers = extract_footnote_numbers(text)
    return numbers[0] if numbers else None


def repair_orphan_footnote_markers(text: str) -> str:
    for _ in range(3):
        matches = list(FOOTNOTE_START_RE.finditer(text))
        replaced = False
        for i, match in enumerate(matches[:-1]):
            current_num = int(match.group(1))
            next_num = int(matches[i + 1].group(1))
            if next_num <= current_num + 1 or next_num > current_num + 3:
                continue
            span_start = match.end()
            span_end = matches[i + 1].start()
            orphan_matches = list(ORPHAN_FOOTNOTE_MARKER_RE.finditer(text[span_start:span_end]))
            if not orphan_matches:
                continue
            orphan = orphan_matches[-1]
            marker_start = span_start + orphan.start(1)
            marker_end = span_start + orphan.end(1)
            text = text[:marker_start] + str(current_num + 1) + text[marker_end:]
            replaced = True
            break
        if not replaced:
            break
    return text


def prepare_footnote_text(text: str) -> str:
    joined = format_pdf_block_text(re.sub(r"^\s*_{6,}\s+", "", text))
    joined = MALFORMED_ZERO_FOOTNOTE_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}0 ", joined)
    return repair_orphan_footnote_markers(joined)


def extract_footnote_numbers(text: str) -> List[str]:
    joined = prepare_footnote_text(text)
    return [match.group(1) for match in FOOTNOTE_START_RE.finditer(joined)]


def starts_with_footnote_number(text: str) -> bool:
    joined = prepare_footnote_text(text)
    return bool(FOOTNOTE_BLOCK_START_RE.match(joined.strip()))


def format_footnote_text(text: str) -> str:
    return "\n\n".join(format_footnote_texts(text))


def format_footnote_texts(text: str) -> List[str]:
    joined = prepare_footnote_text(text)
    joined = re.sub(r"^_+\s*", "", joined).strip()
    matches = list(FOOTNOTE_START_RE.finditer(joined))
    if not matches:
        return [joined] if joined else []
    footnotes: List[str] = []
    prefix = joined[: matches[0].start()].strip()
    if prefix:
        footnotes.append(prefix)
    for i, match in enumerate(matches):
        next_start = matches[i + 1].start() if i + 1 < len(matches) else len(joined)
        content = joined[match.end() : next_start].strip()
        footnotes.append(f"[^{match.group(1)}]: {content}")
    return footnotes


def append_footnote_chunks(
    footnotes: List[str],
    chunks: Sequence[str],
    footnote_pages: Optional[List[int]] = None,
    page_index: Optional[int] = None,
) -> None:
    for chunk in chunks:
        chunk = clean_inline_text(chunk)
        if not chunk:
            continue
        if chunk.startswith("[^"):
            footnotes.append(chunk)
            if footnote_pages is not None and page_index is not None:
                footnote_pages.append(page_index)
        elif footnotes:
            footnotes[-1] = clean_inline_text(join_line_pair(footnotes[-1], chunk))
        else:
            footnotes.append(f"- {chunk}")
            if footnote_pages is not None and page_index is not None:
                footnote_pages.append(page_index)


FOOTNOTE_DEFINITION_RE = re.compile(r"^\[\^(\d+)\]:")
FOOTNOTE_REF_RE = re.compile(r"\[\^(\d+)\]")
FOOTNOTE_REF_LEFT_CHARS = r"A-Za-z)\]\"'\u201d\u2019"


def insert_footnotes_after_references(
    pages: Sequence[str],
    footnotes: Sequence[str],
    footnote_pages: Optional[Sequence[int]] = None,
) -> Tuple[List[str], List[str]]:
    footnotes_by_number: Dict[str, str] = {}
    page_by_number: Dict[str, Optional[int]] = {}
    footnote_order: List[str] = []
    unmatched: List[Tuple[Optional[int], str]] = []

    for i, footnote in enumerate(footnotes):
        source_page = footnote_pages[i] if footnote_pages is not None and i < len(footnote_pages) else None
        match = FOOTNOTE_DEFINITION_RE.match(footnote)
        if not match:
            unmatched.append((source_page, footnote))
            continue
        number = match.group(1)
        if number in footnotes_by_number:
            unmatched.append((source_page, footnote))
            continue
        footnotes_by_number[number] = footnote
        page_by_number[number] = source_page
        footnote_order.append(number)

    referenced_numbers = set()
    for page in pages:
        referenced_numbers.update(FOOTNOTE_REF_RE.findall(page))

    page_fallbacks: Dict[int, List[str]] = {}
    for number in footnote_order:
        source_page = page_by_number.get(number)
        if number not in referenced_numbers and source_page is not None:
            page_fallbacks.setdefault(source_page, []).append(number)

    page_unmatched: Dict[int, List[str]] = {}
    final_unmatched: List[str] = []
    for source_page, footnote in unmatched:
        if source_page is None:
            final_unmatched.append(footnote)
        else:
            page_unmatched.setdefault(source_page, []).append(footnote)

    inserted: Set[str] = set()
    pages_with_notes: List[str] = []
    for page_index, page in enumerate(pages):
        chunks: List[str] = []
        paragraphs = page.split("\n\n") if page else []
        for paragraph in paragraphs:
            paragraph = paragraph.strip()
            if not paragraph:
                continue
            chunks.append(paragraph)
            refs: List[str] = []
            for match in FOOTNOTE_REF_RE.finditer(paragraph):
                number = match.group(1)
                if number in footnotes_by_number and number not in inserted and number not in refs:
                    refs.append(number)
            for number in refs:
                chunks.append(footnotes_by_number[number])
                inserted.add(number)
        for number in page_fallbacks.get(page_index, []):
            if number not in inserted:
                chunks.append(footnotes_by_number[number])
                inserted.add(number)
        chunks.extend(page_unmatched.get(page_index, []))
        pages_with_notes.append(clean_markdown_text("\n\n".join(chunks)))

    remaining = [footnotes_by_number[number] for number in footnote_order if number not in inserted]
    remaining.extend(final_unmatched)
    return pages_with_notes, remaining


def paragraph_without_footnote_refs(text: str) -> str:
    return FOOTNOTE_REF_RE.sub("", text).strip()


def is_markdown_structural_paragraph(text: str) -> bool:
    text = text.strip()
    return bool(
        not text
        or text.startswith(("#", "- ", "* ", "> ", "|", "[^"))
        or re.match(r"^\d{1,2}[.)]\s+[A-Z]", text)
        or FIELD.match(text)
    )


def paragraph_ends_sentence(text: str) -> bool:
    text = paragraph_without_footnote_refs(text)
    return bool(re.search(r"[.!?][\"')\]\u2019\u201d]*$", text))


def should_merge_page_paragraphs(left: str, right: str) -> bool:
    left = left.strip()
    right = right.strip()
    if not left or left.startswith(("#", "|", "[^")) or is_markdown_structural_paragraph(right):
        return False
    if re.match(r"^(?:(?:FURTHER )?ORDER|NOTICE|PETITION|APPEAL|MOTION|Cite as)\b", right):
        return False
    last = paragraph_without_footnote_refs(left)
    if not last or last.endswith(":"):
        return False
    if re.search(r"(?:C\.F\.R\.|U\.S\.C\.|I&N Dec\.|[Ss]ec\.| v\.)$", last):
        return True
    if last.endswith("No.") and right[:1].isdigit():
        return True
    if last.endswith("U.S.") and re.match(r"(?:Citizenship|Department|Court|Congress|Bureau)\b", right):
        return True
    if re.search(r"\b\d{1,3} U\.S\.$", last) and right[:1].isdigit():
        return True
    if paragraph_ends_sentence(last):
        return bool(re.match(r"^[a-z§]", right))
    return True


def merge_paragraph_text(left: str, right: str) -> str:
    left = left.strip()
    right = right.strip()
    # Only the last item in a multi-line Markdown list is being continued.
    prefix, sep, line = left.rpartition("\n")
    first, end, rest = right.partition("\n")
    return prefix + sep + clean_inline_text(join_line_pair(line, first)) + end + rest


def merge_cross_page_paragraphs(pages: Sequence[str]) -> List[str]:
    page_paragraphs = [[p.strip() for p in page.split("\n\n") if p.strip()] for page in pages]
    previous: List[str] = []
    for paragraphs in page_paragraphs:
        if not paragraphs:
            continue
        if (previous and previous[-1].startswith("| ") and paragraphs[0].startswith("| ")
                and not paragraphs[0].partition("\n")[0].strip(" |")
                and previous[-1].partition("\n")[0].count("|") == paragraphs[0].partition("\n")[0].count("|")):
            # Continuation of a table with no repeated header on the new page.
            previous[-1] += "\n" + "\n".join(paragraphs.pop(0).splitlines()[2:])
        elif previous and should_merge_page_paragraphs(previous[-1], paragraphs[0]):
            previous[-1] = merge_paragraph_text(previous[-1], paragraphs.pop(0))
        if paragraphs:
            previous = paragraphs
    return [clean_markdown_text("\n\n".join(paragraphs)) for paragraphs in page_paragraphs]


FLAT_REF = re.compile(
    rf"(?P<left>[{FOOTNOTE_REF_LEFT_CHARS},.;:])(?P<space>[ \t]*)(?P<label>\d{{1,2}})"
    r"(?=,?[ \t]+(?:[a-z]|[A-Z][a-z]|\()|[ \t]*(?:\n|$))"
)


def apply_footnote_refs(text: str, footnote_numbers: Set[str]) -> str:
    """Fallback for labels whose raised position was lost in the text layer."""
    def replace(match: re.Match) -> str:
        number, left = match["label"], match["left"]
        if number not in footnote_numbers or (match["space"] and left not in ",.;:"):
            return match[0]
        # Do not turn decimal sections, amounts, or citation pinpoints into notes.
        before = text[max(0, match.start() - 6):match.start()]
        if left in ".," and not match["space"] and before[-1:].isdigit():
            return match[0]
        if left == "." and re.search(r"\b(?:n|No|Nos|Vol|Sec|Dec|Art)$", before):
            return match[0]
        if left.isupper() and before[-1:].isupper():
            return match[0]
        return f"{left}[^{number}]"

    return FLAT_REF.sub(replace, text)


def remove_footnote_refs(text: str, footnote_numbers: Set[str]) -> str:
    marked = apply_footnote_refs(text, footnote_numbers)
    return FOOTNOTE_REF_RE.sub(lambda m: "" if m[1] in footnote_numbers else m[0], marked)


def repeated_artifact_keys(pages: Sequence[Sequence[PdfTextBlock]]) -> Set[str]:
    counts: Dict[str, int] = {}
    for blocks in pages:
        seen: Set[str] = set()
        for block in blocks:
            key = normalize_block_key(block.text)
            if not 4 <= len(key) <= 90 or block.note_area or key.startswith(("ORDER", "FURTHER ORDER")):
                continue
            _, y0, _, y1 = block.bbox
            if y1 <= block.page_height * 0.095 or y0 >= block.page_height * 0.93:
                seen.add(key)
        for key in seen:
            counts[key] = counts.get(key, 0) + 1
    if not pages:
        return set()
    min_count = 2 if len(pages) <= 4 else max(2, len(pages) // 2)
    return {key for key, count in counts.items() if count >= min_count}


def is_page_number_block(block: PdfTextBlock) -> bool:
    key = normalize_block_key(block.text)
    x0, y0, x1, _ = block.bbox
    center = (x0 + x1) / 2
    return (
        bool(re.fullmatch(r"[-–—]?\s*\d{1,3}\s*[-–—]?|Page \d+(?: of \d+)?", key, re.I))
        and y0 > block.page_height * 0.85
        and abs(center - block.page_width / 2) < block.page_width * 0.12
    )


def is_known_header_block(block: PdfTextBlock) -> bool:
    key = normalize_block_key(block.text)
    _, y0, _, y1 = block.bbox
    if y0 > block.page_height * 0.32:
        return False
    return any(pattern.match(key) for pattern in KNOWN_PDF_HEADER_RE)


def is_pdf_artifact_block(block: PdfTextBlock, artifact_keys: Set[str]) -> bool:
    key = normalize_block_key(block.text)
    _, y0, _, y1 = block.bbox
    if is_page_number_block(block) or is_known_header_block(block):
        return True
    if re.fullmatch(r"[-\s]{6,}", key) or re.fullmatch(r"""[,'"/\\ (_-]{1,4}""", key):
        return True
    if key in {"..", "..,", ". I", "I /", "'-", ".0"} and y0 > block.page_height * .25:
        return True
    if key.lower() == "(continued . . .)" and y0 > block.page_height * 0.82:
        return True
    return key in artifact_keys and (y1 <= block.page_height * 0.095 or y0 >= block.page_height * 0.93)


def page_body_font_size(blocks: Sequence[PdfTextBlock]) -> float:
    sizes = [
        block.font_size
        for block in blocks
        if block.font_size
        and len(normalize_block_key(block.text)) > 20
        and block.bbox[1] > block.page_height * 0.18
        and block.bbox[3] < block.page_height * 0.82
    ]
    if not sizes:
        sizes = [block.font_size for block in blocks if block.font_size]
    return float(median(sizes)) if sizes else 0.0


def is_footnote_block(block: PdfTextBlock, body_font_size: float) -> bool:
    if block.note_area is not None:
        return block.note_area
    key = normalize_block_key(block.text)
    if not key:
        return False
    _, y0, _, _ = block.bbox
    if y0 < block.page_height * 0.55:
        return False
    has_footnote_number = extract_footnote_number(block.text) is not None
    starts_with_number = starts_with_footnote_number(block.text)
    smaller_font = bool(body_font_size and block.font_size and block.font_size <= body_font_size - 1.0)
    starts_with_rule = bool(re.match(r"^_+\s*", key))
    if starts_with_rule and smaller_font:
        return True
    if starts_with_number and y0 > block.page_height * 0.58:
        return True
    if has_footnote_number and smaller_font:
        return True
    return smaller_font and y0 > block.page_height * 0.70 and len(key) > 20


def note_line(text: str, expected: int, page_refs: Set[str]) -> str:
    """Only split definitions at the start of a physical line, never mid-citation."""
    if re.fullmatch(r"[-_~]{15,}", text):
        return ""
    text = re.sub(r"^[•·'._, ]{1,6}(?=\[\^\d+\])", "", text)
    text = clean_pdf_prose(normalize_pdf_line(text))
    text = re.sub(r"^\[\^([1-9])\]\s*[°º]", r"[^\g<1>0] ", text)
    text = re.sub(r"^\[\^([1-9])\]\s*\[\^(\d)\]", r"[^\1\2] ", text)
    marker = FOOTNOTE_REF_RE.match(text)
    if marker:
        label = int(marker[1])
        content = text[marker.end():].lstrip()
        if label < expected:
            if str(expected) in page_refs and content[:1].isupper():
                label = expected
            else:
                return FOOTNOTE_REF_RE.sub(r"\1", text)
        return f"[^{label}]: {FOOTNOTE_REF_RE.sub(lambda m: m[1], content)}"
    text = FOOTNOTE_REF_RE.sub(r"\1", text)
    # OCR may flatten the superscript. Require consecutive numbering when
    # falling back to plain digits, and protect statutory citations.
    digits = r"\s*".join(str(expected))
    fallback = re.match(rf"^[._]?{digits}(?:\s+|(?=[A-Z][a-z]))(?!U\.S\.C\.|C\.F\.R\.|I&N Dec\.)"
                        r"(?=[A-Z0-9]|\[redacted\]|https?://|[!/][dD]\.)", text)
    if fallback:
        return f"[^{expected}]: {text[fallback.end():]}"
    damaged = re.match(r"^(?:[a-zIl]'? |[.:'\"•·,;~]+[Jr]? *|\d[^\w\s] )(?=[A-Z])", text)
    if damaged and str(expected) in page_refs:
        return f"[^{expected}]: {text[damaged.end():]}"
    return text


def compose_body(blocks: Sequence[str]) -> str:
    """Keep lists compact and preserve rows when the scan has numeric columns."""
    paragraphs: List[str] = []
    for text in blocks:
        if paragraphs and FOOTNOTE_REF_RE.match(text) and not paragraphs[-1].startswith(("#", "|")):
            paragraphs[-1] = merge_paragraph_text(paragraphs[-1], text)
        elif (paragraphs and re.match(r"^[a-z](?![.)])", text)
                and not paragraph_ends_sentence(paragraphs[-1])
                and should_merge_page_paragraphs(paragraphs[-1], text)):
            paragraphs[-1] = merge_paragraph_text(paragraphs[-1], text)
        elif text.startswith("- ") and paragraphs and paragraphs[-1].startswith("- "):
            paragraphs[-1] += "\n" + text
        elif text.startswith("| ") and text.endswith(" |"):
            if (paragraphs and re.match(r"^\| (?:instant\.? )?Beneficiary\)", text, re.I)
                    and paragraphs[-1].startswith("Total amount of deficiencies")):
                # The label spans the first several columns and wraps above
                # the line of totals. Keep each value under its original year.
                label = paragraphs.pop() + " " + text.split("|")[1].strip()
                text = "| " + label.replace("instant. Beneficiary", "instant Beneficiary") + " |" + text.split("|", 2)[2]
                if paragraphs and paragraphs[-1].startswith("| "):
                    pad = paragraphs[-1].partition("\n")[0].count("|") - text.count("|")
                    text = text.replace(" |", " |" + " |" * max(pad, 0), 1)
            width = text.count("|") - 1
            separator = "| --- " * width + "|"
            if "$" not in text and (re.search(r"\b(?:[Yy]ear|Wages|Beneficiary|Receipt|Proffered|Gross income)\b", text)
                                     or re.fullmatch(r"\|\s*(?:\|\s*)?(?:20\d\d\s*\|\s*){2,}", text)):
                paragraphs.append(text + "\n" + separator)
            elif (paragraphs and paragraphs[-1].startswith("| ")
                    and paragraphs[-1].partition("\n")[0].count("|") == width + 1):
                paragraphs[-1] += "\n" + text
            else:
                # Leave the headings empty when only the figures are on this page.
                paragraphs.append("| " * width + "|\n" + separator + "\n" + text)
        else:
            paragraphs.append(text)
    return clean_markdown_text("\n\n".join(paragraphs))


def clean_table_amounts(text: str) -> str:
    """Close OCR gaps only within a complete monetary cell, after linking notes."""
    def amount(match: re.Match) -> str:
        value = match[1].replace(" ", "").translate(str.maketrans("Iil", "111"))
        if re.fullmatch(r"\d+(?:,\d{3})*(?:\.\d{2})?", value):
            return "$" + value
        return match[0]

    return re.sub(r"\$([0-9Il i,.]+?)(?=\[\^\d+\] \|| \|)", amount, text)


@lru_cache(maxsize=5)
def verified_note_index(filename: str = "verified_footnotes.jsonl") -> dict[str, list[dict]]:
    """Small set of reviewed readings for scan defects that OCR cannot resolve."""
    path = Path(__file__).parent / "manifests" / filename
    by_name: dict[str, list[dict]] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            by_name.setdefault(entry["file_name"], []).append(entry)
    return by_name


def apply_verified_note_lines(pdf_path: Path, pages: List[List[PdfTextBlock]]) -> None:
    """Restore a missing printed marker before a note can merge into its neighbor.

    Corrections are tied to the published bytes and a unique line in the
    specified page. A different layout/OCR reading keeps its own text.
    """
    readings = verified_note_index("verified_note_lines.jsonl").get(pdf_path.name)
    if not readings:
        return
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    for entry in readings:
        if entry["sha256"] != digest:
            continue
        blocks = pages[entry["page"] - 1]
        for change in entry["changes"]:
            matched = [b for b in blocks if b.text == change["before"]]
            if len(matched) == 1:
                matched[0].text = change["after"]
                matched[0].note_area = True


def apply_verified_notes(pdf_path: Path, notes: List[str], note_pages: List[int]) -> None:
    """Apply only to the exact published bytes, before assigning inline references."""
    readings = verified_note_index().get(pdf_path.name)
    if not readings:
        return
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    for entry in readings:
        if entry["sha256"] != digest:
            continue
        page = entry["page"] - 1
        for label, content in entry["notes"].items():
            formatted = f"[^{label}]: {content}"
            position = next((i for i, note in enumerate(notes) if note.startswith(f"[^{label}]:")), None)
            if position is None and entry.get("unlabeled") == label:
                position = next((i for i, note in enumerate(notes)
                                 if note_pages[i] == page and not FOOTNOTE_DEFINITION_RE.match(note)), None)
            if position is not None:
                if note_pages[position] == page:
                    notes[position] = formatted
                continue
            # OCR can skip an entire short note, particularly a lone "Id."
            position = len(notes)
            for i, source_page in enumerate(note_pages):
                marker = FOOTNOTE_DEFINITION_RE.match(notes[i])
                if source_page > page or (source_page == page and marker and int(marker[1]) > int(label)):
                    position = i
                    break
            notes.insert(position, formatted)
            note_pages.insert(position, page)


def apply_verified_passages(pdf_path: Path, pages: List[str], labels: Set[str]) -> None:
    """Restore reviewed markers and cells only at the exact, unique passage."""
    readings = verified_note_index("verified_passages.jsonl").get(pdf_path.name)
    if not readings:
        return
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    for entry in readings:
        if entry["sha256"] != digest:
            continue
        page = entry["page"] - 1
        for change in entry["changes"]:
            before, after = change["before"], change["after"]
            if pages[page].count(before) != 1:
                continue
            new_refs = set(FOOTNOTE_REF_RE.findall(after)) - set(FOOTNOTE_REF_RE.findall(before))
            if new_refs <= labels and not any(f"[^{n}]" in pages[page] for n in new_refs):
                pages[page] = pages[page].replace(before, after, 1)


def pdf_markdown_pages(
    pdf_path: Path, drop_footnotes: bool = False, *,
    page_headings: bool = False, footnote_placement: str = "end",
    scan: Optional[ScanRepair] = None,
    note_locations: Optional[Dict[str, int]] = None,
) -> Tuple[List[str], int, List[str]]:
    raw_pages, count = extract_pdf_layout_pages(pdf_path, scan)
    apply_verified_note_lines(pdf_path, raw_pages)
    artifact_keys = repeated_artifact_keys(raw_pages)
    pages: List[str] = []
    document_footnotes: List[str] = []
    document_footnote_pages: List[int] = []
    expected = 1
    for page_index, blocks in enumerate(raw_pages):
        body_font_size = page_body_font_size(blocks)
        body_chunks: List[str] = []
        page_refs = set(FOOTNOTE_REF_RE.findall(" ".join(b.text for b in blocks if not b.note_area)))
        page_labels = {m[1] for b in blocks if b.note_area and (m := FOOTNOTE_REF_RE.match(b.text))}
        first_note = True
        for block in blocks:
            if is_pdf_artifact_block(block, artifact_keys):
                continue
            if is_footnote_block(block, body_font_size):
                for line in block.text.splitlines():
                    # A trace of a missing superscript can only fill a gap if
                    # the corresponding reference exists on the same page.
                    chunk = note_line(line, expected, page_refs - page_labels)
                    if not chunk:
                        continue
                    if (first_note and str(expected) in page_refs - page_labels
                            and (not document_footnotes or paragraph_ends_sentence(document_footnotes[-1]))
                            and re.match(r"^[A-Z][a-z]+ ", chunk)):
                        chunk = f"[^{expected}]: {chunk}"
                    first_note = False
                    if marker := FOOTNOTE_DEFINITION_RE.match(chunk):
                        # Keep an out-of-sequence printed label, without making
                        # every later label appear to be a duplicate.
                        if int(marker[1]) <= expected + 3:
                            expected = int(marker[1]) + 1
                    append_footnote_chunks(document_footnotes, [chunk], document_footnote_pages, page_index)
                continue
            formatted = format_pdf_block_text(block.text)
            if formatted:
                if page_index == 0 and block.bbox[1] < .30 * block.page_height:
                    formatted = clean_case_header(formatted)
                body_chunks.append(formatted)

        pages.append(compose_body(body_chunks))

    # Inline punctuation cleanup can collapse the space following a note
    # label. Put the Markdown delimiter back after the full note is joined.
    for i, note in enumerate(document_footnotes):
        if label := FOOTNOTE_DEFINITION_RE.match(note):
            content = re.sub(r"^[.,·]{1,2}\s*(?=[A-Za-z])", "", note[label.end():].strip())
            document_footnotes[i] = f"{label[0]} {content}"

    apply_verified_notes(pdf_path, document_footnotes, document_footnote_pages)
    # The reviewer links notes to physical pages without inserting page
    # markers in the decision text. Public page numbers start at one.
    if note_locations is not None:
        for note, page in zip(document_footnotes, document_footnote_pages):
            marker = FOOTNOTE_DEFINITION_RE.match(note)
            note_locations[marker[1] if marker else "unassigned"] = page + 1
    definitions = {m[1]: i for note, i in zip(document_footnotes, document_footnote_pages)
                   if (m := FOOTNOTE_DEFINITION_RE.match(note))}
    reference_pages = dict(definitions)
    for number, page_index in definitions.items():
        if f"[^{number}]" not in pages[page_index]:
            # A table or a long note can force the next definition to the
            # following page. Retain a unique raised marker directly above it.
            if page_index and pages[page_index - 1].count(f"[^{number}]") == 1:
                reference_pages[number] = page_index - 1
                continue
            page = pages[page_index]
            candidate = re.sub(rf"(?<=\bdiscretion) {number}(?=, grant\b)", f"[^{number}]", page)
            if len(number) == 2 and number.endswith("0"):
                candidate = re.sub(rf"(?<=\.)\s*(?:\[\^{number[0]}\]|{number[0]})\s*[°º](?=\s+[A-Z])",
                                   f"[^{number}]", candidate)
            if candidate == page:
                candidate = apply_footnote_refs(page, {number})
            if candidate.count(f"[^{number}]") == 1:
                pages[page_index] = candidate

    # Other small raised numbers (e.g. exponents) are not note references.
    for page_index, page in enumerate(pages):
        def render_ref(match: re.Match) -> str:
            if reference_pages.get(match[1]) != page_index:
                return match[1]
            return match[0]

        pages[page_index] = FOOTNOTE_REF_RE.sub(render_ref, page)
    apply_verified_passages(pdf_path, pages, set(definitions))
    pages = [clean_table_amounts(page) if "| --- " in page else page for page in pages]
    if drop_footnotes:
        pages = [FOOTNOTE_REF_RE.sub("", page) for page in pages]
    if not page_headings:
        pages = merge_cross_page_paragraphs(pages)
    if drop_footnotes:
        document_footnotes = []
    elif footnote_placement == "local":
        pages, document_footnotes = insert_footnotes_after_references(pages, document_footnotes, document_footnote_pages)
    return pages, count, document_footnotes


def pdf_text_pages(pdf_path: Path) -> Tuple[List[str], int]:
    pages: List[str] = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            text = page.get_text("text", sort=True)
            pages.append(clean_pdf_text(text))
        return pages, doc.page_count


def run_ocr_if_needed(pdf_path: Path) -> Optional[Path]:
    """Return OCRed PDF path if ocrmypdf is installed and succeeds; otherwise None."""
    if not shutil.which("ocrmypdf"):
        return None
    tmpdir = Path(tempfile.mkdtemp(prefix="aao_ocr_"))
    ocr_path = tmpdir / pdf_path.name
    cmd = ["ocrmypdf", "--skip-text", "--quiet", str(pdf_path), str(ocr_path)]
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        return ocr_path
    except subprocess.CalledProcessError as e:
        log(f"OCR failed for {pdf_path}: {e.stderr[-500:]}")
        return None


def convert_pdf_to_markdown(
    rec: ManifestRecord,
    data_root: Path,
    md_root: Path,
    ocr_if_empty: bool = False,
    pdf_mode: str = "clean",
    drop_footnotes: bool = False,
    page_headings: bool = False,
    footnote_placement: str = "end",
    tessdata: Optional[Path] = None,
) -> Dict[str, object]:
    pdf_path = data_root / rec.rel_path
    if not pdf_path.exists():
        return {"status": "missing", "rel_path": rec.rel_path, "error": "source file not found"}

    def extract(path: Path) -> Tuple[List[str], int, List[str]]:
        if pdf_mode == "raw":
            pages, count = pdf_text_pages(path)
            return pages, count, []
        return pdf_markdown_pages(path, drop_footnotes=drop_footnotes, page_headings=page_headings,
                                  footnote_placement=footnote_placement, scan=scan if path == pdf_path else None)

    ocr_path: Optional[Path] = None
    try:
        scan = ScanRepair(pdf_path, tessdata, data_root / WORK / "ocr_cache") if tessdata and pdf_mode == "clean" else None
        pages, count, footnotes = extract(pdf_path)
        text_len = sum(len(p.strip()) for p in pages)
        if text_len < 100 and ocr_if_empty:
            ocr_path = run_ocr_if_needed(pdf_path)
            if ocr_path:
                pages, count, footnotes = extract(ocr_path)
        if not any(pages) and not footnotes:
            raise ValueError("No extractable text. Check the PDF or retry with --ocr-if-empty.")
        rel_md = markdown_output_rel_path(rec.rel_path)
        md_path = md_root / rel_md
        ensure_dir(md_path.parent)
        title = re.sub(r"\s*\(PDF,.*\)$", "", rec.title or pdf_path.stem)
        parts = []
        for i, text in enumerate(pages, 1):
            if page_headings:
                parts.append(f"## Page {i}")
            if text.strip():
                parts.append(text.strip())
        if footnotes and not drop_footnotes:
            parts.append("## Notes")
            parts.extend(footnotes)
        body = "\n\n".join(parts)
        metadata = front_matter(rec, Path(index_path(pdf_path, data_root)), page_count=count)
        md_path.write_text(f"{metadata}# {title}\n\n{body}\n", encoding="utf-8")
        return {
            "status": "converted",
            "source_rel_path": rec.rel_path,
            "markdown_rel_path": index_path(md_path, md_root),
            "page_count": count,
            "chars": len(body),
            "ocr_used": ocr_path is not None or bool(scan and scan.changed),
            "ocr_repaired_lines": scan.changed if scan else 0,
            "pdf_mode": pdf_mode,
            "drop_footnotes": drop_footnotes,
            **(pdf_review_fields(body, rec) if pdf_mode == "clean" else {}),
        }
    except Exception as e:
        return {"status": "error", "rel_path": rec.rel_path, "error": f"{type(e).__name__}: {e}"}
    finally:
        if ocr_path:
            shutil.rmtree(ocr_path.parent, ignore_errors=True)


def strip_html_for_content(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "form", "nav", "header", "footer"]):
        tag.decompose()

    # USCIS policy manual pages wrap update cards, navigation, and page chrome in
    # the same <main> container as the chapter. Prefer the actual book chapter.
    for article in soup.select("article.book-node-depth-4"):
        heading = article.find("h1")
        if heading and "Advanced Degree or Exceptional Ability" in heading.get_text(" ", strip=True):
            return str(article)
    book_article = soup.select_one("article.node--type-book")
    if book_article:
        body = book_article.select_one("div.field--name-body")
        if body:
            parts = [str(body)]
            resources = soup.select_one("div#resources")
            if resources:
                parts.append(str(resources))
            return "\n".join(parts)

    main = soup.find("main") or soup.find("article") or soup.find("div", id="main-content") or soup.body or soup
    # Remove repeated government banner and empty links where possible.
    for tag in main.find_all(True):
        if tag.name in {"button", "input"}:
            tag.decompose()
    return str(main)


HTML_FOOTNOTE_REF_RE = re.compile(r"^#footnote-(\d+)$")
HTML_FOOTNOTE_BACKREF_RE = re.compile(r"^#footnotelink-(\d+)$")
HTML_FOOTNOTE_ID_RE = re.compile(r"^footnote-(\d+)$")
HTML_FOOTNOTE_LINK_ID_RE = re.compile(r"^footnotelink-(\d+)$")


def markdown_from_html_fragment(fragment: str) -> str:
    markdown = md(fragment, heading_style="ATX", bullets="-")
    markdown = re.sub(r"\n{4,}", "\n\n\n", markdown).strip()
    return clean_markdown_text(markdown)


def extract_html_footnotes(soup: BeautifulSoup) -> List[str]:
    footnotes: List[str] = []
    seen_numbers: Set[str] = set()
    footnote_nodes: List[Tag] = []

    for anchor in soup.find_all("a", id=HTML_FOOTNOTE_ID_RE):
        if not isinstance(anchor, Tag):
            continue
        match = HTML_FOOTNOTE_ID_RE.match(str(anchor.get("id", "")))
        if not match:
            continue
        number = match.group(1)
        if number in seen_numbers:
            continue
        container = anchor.find_parent(["p", "li", "div"])
        if not isinstance(container, Tag):
            continue

        footnote_soup = BeautifulSoup(str(container), "lxml")
        footnote_container = footnote_soup.find(container.name)
        if not isinstance(footnote_container, Tag):
            continue
        for tag in footnote_container.find_all("a", id=HTML_FOOTNOTE_ID_RE):
            tag.decompose()
        for tag in footnote_container.find_all("a", href=HTML_FOOTNOTE_BACKREF_RE):
            tag.decompose()
        text = markdown_from_html_fragment(str(footnote_container))
        text = re.sub(r"^\[\^ ?\d+\]\s*", "", text).strip()
        if text:
            footnotes.append(f"[^{number}]: {text}")
            seen_numbers.add(number)
            footnote_nodes.append(container)

    for node in footnote_nodes:
        node.decompose()
    for heading in soup.find_all(re.compile(r"^h[1-6]$")):
        if heading.get_text(" ", strip=True).lower() == "footnotes":
            heading.decompose()
    for tag in soup.find_all("hr"):
        tag.decompose()
    return footnotes


def normalize_html_footnote_refs(soup: BeautifulSoup) -> None:
    for anchor in soup.find_all("a", id=HTML_FOOTNOTE_LINK_ID_RE):
        anchor.decompose()
    for anchor in soup.find_all("a", href=HTML_FOOTNOTE_REF_RE):
        match = HTML_FOOTNOTE_REF_RE.match(str(anchor.get("href", "")))
        if match:
            anchor.replace_with(NavigableString(f"[^{match.group(1)}]"))


def html_markdown(content_html: str, footnote_placement: str = "end") -> str:
    soup = BeautifulSoup(content_html, "lxml")
    footnotes = extract_html_footnotes(soup)
    normalize_html_footnote_refs(soup)
    markdown = markdown_from_html_fragment(str(soup.body or soup))
    if not footnotes:
        return markdown
    if footnote_placement == "end":
        return clean_markdown_text("\n\n".join([markdown, "## Notes", *footnotes]))
    pages, remaining = insert_footnotes_after_references([markdown], footnotes)
    markdown = pages[0] if pages else markdown
    if remaining:
        markdown = clean_markdown_text(f"{markdown}\n\n## Notes\n\n" + "\n\n".join(remaining))
    return markdown


def html_markdown_with_local_footnotes(content_html: str) -> str:
    return html_markdown(content_html, "local")


def convert_html_to_markdown(rec: ManifestRecord, data_root: Path, md_root: Path,
                             footnote_placement: str = "end") -> Dict[str, object]:
    html_path = data_root / rec.rel_path
    snapshot = data_root / POLICY_SNAPSHOT
    if not html_path.exists() and not (rec.kind == POLICY and snapshot.is_file()):
        return {"status": "missing", "rel_path": rec.rel_path, "error": "source file not found"}
    try:
        if rec.kind == POLICY and not html_path.is_file():
            saved = BeautifulSoup(snapshot.read_text(encoding="utf-8"), "lxml")
            if saved.select_one('meta[name="source-sha256"]')["content"] != rec.sha256:
                raise ValueError("Chapter snapshot and manifest have different source versions")
            content_html = str(saved.select_one("#guidance")) + str(saved.select_one("#resources"))
        else:
            html = html_path.read_text(encoding="utf-8", errors="replace")
            content_html = (chapter(html, export=rec.kind == EXPORT).body.decode_contents()
                            if rec.kind in (POLICY, EXPORT) else strip_html_for_content(html))
        markdown = html_markdown(content_html, footnote_placement)
        rel_md = markdown_output_rel_path(rec.rel_path)
        md_path = md_root / rel_md
        ensure_dir(md_path.parent)
        title = rec.title or html_path.stem
        out = front_matter(rec, Path(index_path(html_path, data_root))) + f"# {title}\n\n" + markdown + "\n"
        md_path.write_text(out, encoding="utf-8")
        return {
            "status": "converted",
            "source_rel_path": rec.rel_path,
            "markdown_rel_path": index_path(md_path, md_root),
            "chars": len(markdown),
            **({"snapshot": POLICY_SNAPSHOT.as_posix(), "print_copy": POLICY_PDF.as_posix()}
               if rec.kind == POLICY else {}),
        }
    except Exception as e:
        return {"status": "error", "rel_path": rec.rel_path, "error": f"{type(e).__name__}: {e}"}


def convert_one(
    rec: ManifestRecord,
    data_root: Path,
    md_root: Path,
    ocr_if_empty: bool,
    pdf_mode: str,
    drop_footnotes: bool,
    page_headings: bool,
    footnote_placement: str = "end",
    tessdata: Optional[Path] = None,
) -> Dict[str, object]:
    suffix = Path(rec.rel_path).suffix.lower()
    if suffix == ".pdf":
        return convert_pdf_to_markdown(
            rec,
            data_root,
            md_root,
            ocr_if_empty=ocr_if_empty,
            pdf_mode=pdf_mode,
            drop_footnotes=drop_footnotes,
            page_headings=page_headings,
            footnote_placement=footnote_placement,
            tessdata=tessdata,
        )
    if suffix in {".html", ".htm"}:
        return convert_html_to_markdown(rec, data_root, md_root, footnote_placement)
    return {"status": "skipped", "rel_path": rec.rel_path, "reason": f"unsupported suffix {suffix}"}


def write_jsonl_dicts(rows: Iterable[Dict[str, object]], path: Path) -> None:
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Convert downloaded AAO/NIW corpus to Markdown.")
    p.add_argument("--data", type=Path, default=ROOT, help="Distribution root. Defaults to the repository.")
    p.add_argument("--manifest-root", type=Path, help="Defaults to crawler/manifests under the data root.")
    p.add_argument("--markdown-root", type=Path, help="Defaults to markdown under the data root.")
    p.add_argument("--workers", type=int, default=8, help="Parallel conversion workers. Default: 8")
    p.add_argument("--ocr-if-empty", action="store_true", help="Use ocrmypdf if installed and a PDF has almost no extractable text.")
    p.add_argument("--tessdata", type=Path, help="Use local Tesseract data to repair text near redactions. Auto-detected in crawler/data/tessdata.")
    p.add_argument(
        "--pdf-mode",
        choices=["clean", "raw"],
        default="clean",
        help="PDF extraction mode. clean removes common layout noise and unwraps paragraphs; raw preserves old PyMuPDF text output. Default: clean",
    )
    p.add_argument("--drop-footnotes", action="store_true", help="Remove likely PDF footnote blocks instead of moving them to a footnotes section.")
    p.add_argument("--page-headings", action=argparse.BooleanOptionalAction, default=False,
                   help="Keep physical page boundaries and add ## Page N headings. Default: continuous text.")
    p.add_argument("--footnote-placement", choices=["end", "local"], default="end",
                   help="Place PDF notes at the end (default) or after the referencing paragraph.")
    p.add_argument("--only-kind", default=None, help="Optional manifest kind filter, e.g. aao_nonprecedent_b5")
    p.add_argument("--limit", type=int, default=None, help="Optional conversion limit for testing.")
    args = p.parse_args(argv)

    data_root = Path(args.data).expanduser().resolve()
    manifest_root = (args.manifest_root or data_root / "crawler/manifests").expanduser().resolve()
    md_root = (args.markdown_root or data_root / "markdown").expanduser().resolve()
    tessdata = args.tessdata or data_root / WORK / "tessdata"
    if not (tessdata / "eng.traineddata").is_file():
        if args.tessdata:
            p.error(f"Cannot find {tessdata / 'eng.traineddata'}")
        tessdata = None
    ensure_dir(md_root)
    records = load_manifest(data_root, manifest_root)
    records = [r for r in records if not r.status.startswith("error") and (r.kind != EXPORT or args.only_kind == EXPORT)]
    if args.only_kind:
        records = [r for r in records if r.kind == args.only_kind]
    if args.limit:
        records = records[: args.limit]
    log(f"Converting {len(records)} records to Markdown under {md_root}.")

    results: List[Dict[str, object]] = []
    if args.workers <= 1:
        for i, rec in enumerate(records, 1):
            log(f"[{i}/{len(records)}] {rec.file_name}")
            results.append(
                convert_one(
                    rec,
                    data_root,
                    md_root,
                    args.ocr_if_empty,
                    args.pdf_mode,
                    args.drop_footnotes,
                    args.page_headings,
                    args.footnote_placement,
                    tessdata,
                )
            )
    else:
        with cf.ProcessPoolExecutor(max_workers=args.workers) as ex:
            futures = {
                ex.submit(
                    convert_one,
                    rec,
                    data_root,
                    md_root,
                    args.ocr_if_empty,
                    args.pdf_mode,
                    args.drop_footnotes,
                    args.page_headings,
                    args.footnote_placement,
                    tessdata,
                ): rec
                for rec in records
            }
            done = 0
            for fut in cf.as_completed(futures):
                done += 1
                rec = futures[fut]
                try:
                    row = fut.result()
                except Exception as e:
                    row = {"status": "error", "rel_path": rec.rel_path, "error": f"{type(e).__name__}: {e}"}
                log(f"[{done}/{len(records)}] {row.get('status')}: {rec.file_name}")
                results.append(row)

    out_index = md_root / "index.jsonl"
    write_jsonl_dicts(sorted(results, key=lambda x: str(x.get("markdown_rel_path", x.get("rel_path", "")))), out_index)
    converted = sum(1 for r in results if r.get("status") == "converted")
    errors = [r for r in results if r.get("status") in {"error", "missing"}]
    log(f"Done. Converted: {converted}. Errors: {len(errors)}. Index: {out_index}")
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
