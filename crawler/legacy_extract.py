"""Frozen reading algorithm used to reproduce Before text for newly added PDFs.

Only the text extraction functions are retained. No Git history, downloader,
file output or command-line entry point is required.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path
import re
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import fitz


@dataclasses.dataclass
class PdfTextBlock:
    text: str
    bbox: Tuple[float, float, float, float]
    font_size: float
    page_width: float
    page_height: float


def clean_markdown_text(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_block_key(text: str) -> str:
    text = text.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def normalize_pdf_line(line: str) -> str:
    line = line.replace("\u00a0", " ")
    line = re.sub(r"[ \t]+", " ", line)
    return line.strip()


def clean_inline_text(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\(\s+", "(", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


def join_wrapped_lines(lines: Sequence[str]) -> str:
    out = ""
    for line in lines:
        line = normalize_pdf_line(line)
        if not line:
            continue
        if not out:
            out = line
        elif out.endswith("-") and re.match(r"^[a-z]", line):
            out = out[:-1] + line
        else:
            out += " " + line
    return clean_inline_text(out)


BULLET_RE = re.compile(r"^\s*(?:[\u2022*-])(?:\s+|$)")
SECTION_HEADING_RE = re.compile(r"^(?:[IVX]{1,8}|[A-Z])\.\s+\S+")
KNOWN_PDF_HEADER_RE = [
    re.compile(r"^Non-Precedent Decision of the Administrative Appeals Office$", re.I),
    re.compile(r"^U\.S\. Citizenship and Immigration Services$", re.I),
    re.compile(r"^U\.S\. Department of Homeland Security U\.S\. Citizenship and Immigration Services$", re.I),
    re.compile(r"^Administrative Appeals Office$", re.I),
]


def is_section_heading(text: str) -> bool:
    text = text.strip()
    if len(text) > 90:
        return False
    if SECTION_HEADING_RE.match(text):
        return True
    words = text.split()
    return 1 <= len(words) <= 6 and text.upper() == text and any(c.isalpha() for c in text)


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
    joined = format_pdf_block_text(text)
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
            footnotes[-1] = clean_inline_text(f"{footnotes[-1]} {chunk}")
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
        or re.match(r"^\d+[.)]\s+", text)
    )


def paragraph_ends_sentence(text: str) -> bool:
    text = paragraph_without_footnote_refs(text)
    return bool(re.search(r"[.!?][\"')\]\u2019\u201d]*$", text))


def should_merge_page_paragraphs(left: str, right: str) -> bool:
    left = left.strip()
    right = right.strip()
    if is_markdown_structural_paragraph(left) or is_markdown_structural_paragraph(right):
        return False
    if paragraph_ends_sentence(left):
        return False
    return bool(re.match(r"^[\"'(\[]?[A-Za-z0-9]", right))


def merge_paragraph_text(left: str, right: str) -> str:
    left = left.strip()
    right = right.strip()
    if left.endswith("-") and re.match(r"^[a-z]", right):
        return clean_inline_text(left[:-1] + right)
    return clean_inline_text(f"{left} {right}")


def merge_cross_page_paragraphs(pages: Sequence[str]) -> List[str]:
    page_paragraphs = [[p.strip() for p in page.split("\n\n") if p.strip()] for page in pages]
    for i in range(len(page_paragraphs) - 1):
        if not page_paragraphs[i] or not page_paragraphs[i + 1]:
            continue
        if should_merge_page_paragraphs(page_paragraphs[i][-1], page_paragraphs[i + 1][0]):
            page_paragraphs[i][-1] = merge_paragraph_text(page_paragraphs[i][-1], page_paragraphs[i + 1].pop(0))
    return [clean_markdown_text("\n\n".join(paragraphs)) for paragraphs in page_paragraphs]


def apply_footnote_refs(text: str, footnote_numbers: Set[str]) -> str:
    for number in sorted(footnote_numbers, key=len, reverse=True):
        escaped = re.escape(number)
        text = re.sub(rf"(?<=[{FOOTNOTE_REF_LEFT_CHARS}]){escaped}(?=\s+[a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[{FOOTNOTE_REF_LEFT_CHARS}]){escaped}(?=,\s+[a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[,;:]){escaped}(?=\s+[a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[,;:])\s+{escaped}(?=\s+[a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[{FOOTNOTE_REF_LEFT_CHARS}]){escaped}(?=\s+[A-Z][a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[.;:]){escaped}(?=\s+(?!U\.S\.C\b)[A-Z][a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[.;:]){escaped}(?=\s+\()", f"[^{number}]", text)
        text = re.sub(rf"(?<=[.;:]){escaped}(?=\s*(?:$|\n))", f"[^{number}]", text)
        text = re.sub(rf"(?<=[,.;:])\s+{escaped}(?=\s+(?!U\.S\.C\b)[A-Z][a-z])", f"[^{number}]", text)
        text = re.sub(rf"(?<=[.;:])\s+{escaped}(?=\s+\()", f"[^{number}]", text)
        text = re.sub(rf"(?<=[.;:])\s+{escaped}(?=\s*(?:$|\n))", f"[^{number}]", text)
    return text


def remove_footnote_refs(text: str, footnote_numbers: Set[str]) -> str:
    for number in sorted(footnote_numbers, key=len, reverse=True):
        escaped = re.escape(number)
        text = re.sub(rf"(?<=[{FOOTNOTE_REF_LEFT_CHARS}]){escaped}(?=\s+[a-z])", "", text)
        text = re.sub(rf"(?<=[,;:])\s+{escaped}(?=\s+[a-z])", "", text)
        text = re.sub(rf"(?<=[{FOOTNOTE_REF_LEFT_CHARS}]){escaped}(?=\s+[A-Z][a-z])", "", text)
        text = re.sub(rf"(?<=[.;:]){escaped}(?=\s+(?!U\.S\.C\b)[A-Z][a-z])", "", text)
        text = re.sub(rf"(?<=[.;:]){escaped}(?=\s+\()", "", text)
        text = re.sub(rf"(?<=[.;:]){escaped}(?=\s*(?:$|\n))", "", text)
        text = re.sub(rf"(?<=[,.;:])\s+{escaped}(?=\s+(?!U\.S\.C\b)[A-Z][a-z])", "", text)
        text = re.sub(rf"(?<=[.;:])\s+{escaped}(?=\s*(?:$|\n))", "", text)
    return re.sub(r"[ \t]{2,}", " ", text)


def extract_pdf_layout_pages(pdf_path: Path) -> Tuple[List[List[PdfTextBlock]], int]:
    pages: List[List[PdfTextBlock]] = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            page_blocks: List[PdfTextBlock] = []
            page_width = float(page.rect.width)
            page_height = float(page.rect.height)
            for block in page.get_text("dict", sort=True).get("blocks", []):
                if block.get("type") != 0:
                    continue
                lines: List[str] = []
                sizes: List[float] = []
                for line in block.get("lines", []):
                    line_text = "".join(span.get("text", "") for span in line.get("spans", []))
                    if line_text.strip():
                        lines.append(line_text.rstrip())
                    for span in line.get("spans", []):
                        if span.get("text", "").strip():
                            sizes.append(float(span.get("size", 0.0)))
                text = "\n".join(lines).strip()
                if not text:
                    continue
                page_blocks.append(
                    PdfTextBlock(
                        text=text,
                        bbox=tuple(float(v) for v in block["bbox"]),  # type: ignore[arg-type]
                        font_size=float(median(sizes)) if sizes else 0.0,
                        page_width=page_width,
                        page_height=page_height,
                    )
                )
            pages.append(page_blocks)
        return pages, doc.page_count


def repeated_artifact_keys(pages: Sequence[Sequence[PdfTextBlock]]) -> Set[str]:
    counts: Dict[str, int] = {}
    for blocks in pages:
        seen: Set[str] = set()
        for block in blocks:
            key = normalize_block_key(block.text)
            if len(key) < 4:
                continue
            _, y0, _, y1 = block.bbox
            if y0 <= block.page_height * 0.18 or y1 >= block.page_height * 0.82:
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
        bool(re.fullmatch(r"\d+", key))
        and y0 > block.page_height * 0.88
        and abs(center - block.page_width / 2) < block.page_width * 0.18
    )


def is_known_header_block(block: PdfTextBlock) -> bool:
    key = normalize_block_key(block.text)
    _, y0, _, y1 = block.bbox
    if y0 > block.page_height * 0.32:
        return False
    return any(pattern.match(key) for pattern in KNOWN_PDF_HEADER_RE) or (
        key.startswith("Cite as ") and "Interim Decision" in key and y1 < block.page_height * 0.22
    )


def is_pdf_artifact_block(block: PdfTextBlock, artifact_keys: Set[str]) -> bool:
    key = normalize_block_key(block.text)
    _, y0, _, y1 = block.bbox
    if is_page_number_block(block) or is_known_header_block(block):
        return True
    if re.fullmatch(r"[-_\s]{6,}", key):
        return True
    if key.lower() == "(continued . . .)" and y0 > block.page_height * 0.82:
        return True
    return key in artifact_keys and (y0 <= block.page_height * 0.18 or y1 >= block.page_height * 0.82)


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


def pdf_markdown_pages(pdf_path: Path, drop_footnotes: bool = False) -> Tuple[List[str], int, List[str]]:
    raw_pages, count = extract_pdf_layout_pages(pdf_path)
    artifact_keys = repeated_artifact_keys(raw_pages)
    pages: List[str] = []
    document_footnotes: List[str] = []
    document_footnote_pages: List[int] = []
    for page_index, blocks in enumerate(raw_pages):
        body_font_size = page_body_font_size(blocks)
        body_chunks: List[str] = []
        footnote_numbers: Set[str] = set()

        for block in blocks:
            if is_pdf_artifact_block(block, artifact_keys):
                continue
            if is_footnote_block(block, body_font_size):
                footnote_numbers.update(extract_footnote_numbers(block.text))
                if not drop_footnotes:
                    append_footnote_chunks(
                        document_footnotes,
                        format_footnote_texts(block.text),
                        document_footnote_pages,
                        page_index,
                    )
                continue
            formatted = format_pdf_block_text(block.text)
            if formatted:
                body_chunks.append(formatted)

        body = "\n\n".join(body_chunks)
        if drop_footnotes:
            body = remove_footnote_refs(body, footnote_numbers)
        else:
            body = apply_footnote_refs(body, footnote_numbers)
        pages.append(clean_markdown_text(body))
    if not drop_footnotes:
        pages = merge_cross_page_paragraphs(pages)
        pages, document_footnotes = insert_footnotes_after_references(pages, document_footnotes, document_footnote_pages)
    return pages, count, document_footnotes
