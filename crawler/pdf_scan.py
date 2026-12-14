"""Optional local OCR for AAO scans with blank, outlined redaction boxes.

The original page stays untouched. Work only on the rendered appearance,
mask the blank rectangles and their borders, and reread nearby visible text.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import fitz
import numpy as np

if TYPE_CHECKING:
    from pdf_layout import Line

Box = tuple[float, float, float, float]
DAMAGED_WORD = re.compile(r"\b([A-Za-z]{2,})(?:[01~]i?)([a-zA-Z]+)\b")
BROKEN_LINE = re.compile(r"\w_\w{1,3}_\w|(?:[a-z][_:~=.!;-]{1,5}){3,}|[=:,;._~\-]{8,}")
# These visually confusable readings are prompts for a second look, never
# unconditional substitutions. "users", for example, is often intentional.
CHECK_WORDS = {
    "users": "USCIS", "USCJS": "USCIS", "USeIS": "USCIS", "USClS": "USCIS",
    "USCrS": "USCIS", "USCTS": "USCIS", "foll": "full", "fust": "first",
    "fonding": "funding", "fonded": "funded", "fonds": "funds",
    "trammg": "training", "expenence": "experience", "impmiance": "importance",
    "infonnation": "information", "detennined": "determined", "detennine": "determine",
    "detennination": "determination", "tenn": "term", "Fonn": "Form",
    "confinned": "confirmed", "leaming": "learning", "aiiicles": "articles",
    "discretionaiy": "discretionary", "discretionmy": "discretionary",
}
CHECK_TOKEN = re.compile(r"\b(?:" + "|".join(CHECK_WORDS) + r")\b")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def gray_pixels(page: fitz.Page, scale: int) -> np.ndarray:
    # Tagged scans can print a structure-tree diagnostic for every render.
    # The bitmap does not depend on that tree. Rendering exceptions still propagate.
    display = fitz.TOOLS.mupdf_display_errors()
    try:
        fitz.TOOLS.mupdf_display_errors(False)
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
    finally:
        fitz.TOOLS.mupdf_display_errors(display)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)


def gray_redactions(page: fitz.Page, baselines: list[float]) -> dict[int, list[tuple[float, float]]]:
    """Earlier AAO scans use solid light-gray bars, with no text in the PDF layer."""
    images = page.get_images()
    if (not images or images[0][4] != 8 or page.rotation
            or page.rect.width > 1000 or page.rect.height > 1400):
        return {}
    pixels = gray_pixels(page, 2)
    found = defaultdict(list)
    for i, baseline in enumerate(baselines):
        y = round((baseline - 4) * 2)
        if y < 100 or y > pixels.shape[0] - 110:
            continue
        strip = pixels[y - 5:y + 6]
        gray = ((strip >= 206) & (strip <= 222)).sum(axis=0) >= 10
        edges = np.flatnonzero(np.diff(np.pad(gray, 1))).reshape(-1, 2)
        for start, end in edges:
            if end - start >= 20:
                found[i].append((float(start) / 2, float(end) / 2))
    return found


def raised_digit_at(ink: np.ndarray, line: Line, right: float, number: str) -> bool:
    """Check for an isolated small glyph entirely above the printed baseline."""
    scale = 4
    baseline, size = round(line.baseline * scale), round(line.size * scale)
    left = max(0, round((right - 8) * scale))
    patch = ink[max(0, baseline - round(1.06 * size)):baseline, left:round((right + 4) * scale)]
    if not patch.size:
        return False
    # Ignore descenders from the preceding line when splitting adjacent glyphs.
    columns = patch[round(.21 * size):].any(axis=0)
    for start, end in np.flatnonzero(np.diff(np.pad(columns, 1))).reshape(-1, 2):
        if not .07 * size < end - start < .40 * size or abs(left + end - right * scale) > 3 * scale:
            continue
        if (number == "1") != (end - start < .18 * size):
            continue
        rows = np.flatnonzero(patch[:, start:end].any(axis=1))
        height, gap = rows[-1] - rows[0], len(patch) - rows[-1]
        if .30 * size < height < .58 * size and .25 * size < gap < .58 * size and gap + height > .72 * size:
            return True
    return False


def recover_raised_digits(page: fitz.Page, lines: list[Line], missing: set[str]) -> None:
    """Confirm ambiguous OCR suffixes against the scan and a same-page definition."""
    if not missing or page.rotation or not page.get_images() or max(page.rect) > 1400:
        return
    candidates = defaultdict(list)
    ink = None
    for _, top, edge, bottom, word, *_ in page.get_text("words"):
        # A period followed by a raised 2 is often OCRed as a question mark.
        digit = re.search(r"(?<!\d)([1-9])([,;:]?)$", word)
        if digit:
            number, suffix = digit[1], digit[0]
        elif word.endswith(("?", "'")):
            number, suffix = ("2" if word.endswith("?") else "1"), word[-1]
        else:
            continue
        if number not in missing or word.startswith("$"):
            continue
        nearby = [line for line in lines if 9 < line.size < 13.5 and line.text.count(word) == 1
                  and abs(line.baseline - (top + bottom) / 2 - 5) < 5.5]
        if len(nearby) != 1:
            continue
        if ink is None:
            ink = gray_pixels(page, 4) < 155
        line = nearby[0]
        if raised_digit_at(ink, line, edge, number):
            replacement = word[:-len(suffix)] + ("." if suffix == "?" else "")
            replacement += f"[^{number}]" + suffix[1:]
            candidates[number].append((line, word, replacement))
    for options in candidates.values():
        if len(options) == 1:
            line, word, replacement = options[0]
            line.text = line.text.replace(word, replacement, 1)


def empty_boxes(page: fitz.Page) -> list[Box]:
    """Find pairs of horizontal strokes with two sides and an empty interior."""
    if not page.get_images() or page.rotation or page.rect.width > 1000 or page.rect.height > 1400:
        return []
    # Two pixels per point. Restrict candidates to one line of text in height.
    ink = gray_pixels(page, 2) < 170
    y, x = np.where(ink[:, :-1] != ink[:, 1:])
    starts = np.where((np.diff(x) > 24) & (np.diff(y) == 0) & ~ink[y[:-1], x[:-1]])[0]
    strokes = [(int(y[i]), int(x[i]) + 1, int(x[i + 1])) for i in starts]
    boxes = []
    for i, (top, x0, x1) in enumerate(strokes):
        if top < 80 or top > ink.shape[0] * .90 or x0 < 96 or x1 > ink.shape[1] - 64:
            continue
        for bottom, start, end in strokes[i + 1:]:
            if bottom - top > 52:
                break
            left, right = max(start, x0), min(end, x1)
            if bottom - top < 14 or right - left < 24:
                continue
            if any(abs(top - t) < 4 and abs(left - l) < 10 and abs(right - r) < 10 for l, t, r, _ in boxes):
                continue
            if ink[top + 4:bottom - 4, left + 4:right - 4].mean() > .008:
                continue
            if all(ink[top:bottom, edge - 4:edge + 4].any(axis=1).mean() >= .79 for edge in (left, right)):
                boxes.append((left, top, right, bottom))
    return [(l / 2, t / 2, r / 2, b / 2) for l, t, r, b in boxes]


def boxes_by_line(lines: list[Line], boxes: list[Box]) -> dict[int, list[Box]]:
    result = defaultdict(list)
    if lines:
        for box in boxes:
            center = (box[1] + box[3]) / 2
            i = min(range(len(lines)), key=lambda j: abs(lines[j].baseline - 4 - center))
            if abs(lines[i].baseline - 4 - center) < 6.7:
                result[i].append(box)
    return result


def ocr_rows(page: fitz.Page, lines: list[Line], boxes: list[Box], tessdata: Path) -> dict[str, str]:
    """Batch affected strips in one OCR call and map results back by baseline."""
    by_line = boxes_by_line(lines, boxes)
    for i, row in enumerate(lines):
        if (30 < row.baseline < page.rect.height - 20 and "http" not in row.text
                and (DAMAGED_WORD.search(row.text) or BROKEN_LINE.search(row.text)
                     or CHECK_TOKEN.search(row.text.replace("users, investors", "")))
                and len(re.findall(r"[A-Za-z]", row.text)) > 8):
            by_line.setdefault(i, [])
    if not by_line:
        return {}
    scale = 4
    pixels = gray_pixels(page, scale).copy()
    for left, top, right, bottom in boxes:
        pixels[int((top - .5) * scale):round((bottom + 1.4) * scale),
               int((left - .5) * scale):round((right + 1.4) * scale)] = 255

    def blank_row(y: int) -> int:
        return min(range(y - 4, y + 5), key=lambda v: np.count_nonzero(pixels[v] < 155) + abs(y - v) * 2)

    indices = sorted(by_line)
    pitch = 20 * scale
    strips = np.full((pitch * (len(indices) + 1), pixels.shape[1]), 255, np.uint8)
    for j, i in enumerate(indices):
        baseline = lines[i].baseline
        size = 11.7 if lines[i].size > 10.4 else 9.6
        # A box edge can shift the OCR baseline. A regular pair of adjoining
        # body lines gives a more reliable position for the visible letters.
        if 0 < i < len(lines) - 1:
            prev, after = lines[i - 1], lines[i + 1]
            if 27 <= after.baseline - prev.baseline <= 29 and min(prev.size, after.size) > 10.4:
                baseline = (prev.baseline + after.baseline) / 2
                size = 11.7
        start = blank_row(round((baseline - size * .85) * scale))
        end = blank_row(round((baseline + size * .27) * scale))
        dest = j * pitch + pitch // 2
        strips[dest:dest + end - start, :] = pixels[start:end, :]
    gray = fitz.Pixmap(fitz.csGRAY, strips.shape[1], strips.shape[0], strips.tobytes(), False)
    pix = fitz.Pixmap(fitz.csRGB, gray)
    pix.set_dpi(scale * 72, scale * 72)
    pdf = pix.pdfocr_tobytes(language="eng", tessdata=str(tessdata))
    words = defaultdict(list)
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        factor = page.rect.width / doc[0].rect.width
        for x, top, _, bottom, word, *_ in doc[0].get_text("words"):
            j = int(((top + bottom) * .5 * factor - 10) // 20)
            if 0 <= j < len(indices):
                words[indices[j]].append((x * factor, word))
    result = {}
    for i in indices:
        for left, _, right, _ in by_line[i]:
            words[i].append(((left + right) / 2, "[redacted]"))
        result[f"{lines[i].baseline:.1f}"] = " ".join(word for x, word in sorted(words[i]))
    return result


def cache_path(root: Path, pdf: Path, model_id: str) -> Path:
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    return root / f"v3-{model_id}" / f"{digest}.json"


def save_scan_cache(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


@lru_cache
def model_digest(tessdata: Path) -> str:
    return hashlib.sha256((tessdata / "eng.traineddata").read_bytes()).hexdigest()[:12]


def choose_reading(original: str, candidate: str) -> str:
    """Use OCR only when the visible wording agrees with the embedded text."""
    # Preserve the independently detected note number if the other reading
    # also begins with it. Treat the rest like any other line.
    label = re.match(r"^[.,_·]*\[\^(\d+)\](?:\s+|[.:]{3,})", original)
    if label:
        prefix = candidate.partition(" ")[0]
        if prefix == label[1] or (label[1] == "1" and prefix == "!"):
            return f"[^{label[1]}] " + choose_reading(original[label.end():], candidate[len(prefix) + 1:])

    def repair_word(match: re.Match) -> str:
        # Require matching surrounding letters in a single reread word.
        words = re.findall(rf"\b{match[1]}[a-zA-Z]{{1,3}}{match[2]}\b", candidate)
        return words[0] if len(set(words)) == 1 else match[0]

    def confirm_word(match: re.Match) -> str:
        word = match[0]
        correction = CHECK_WORDS[word]
        if (original.count(word) == 1 and correction not in original
                and re.search(rf"\b{correction}\b", candidate) and word not in candidate):
            return correction
        return word

    if "http" not in original:
        original = CHECK_TOKEN.sub(confirm_word, original)
        original = DAMAGED_WORD.sub(repair_word, original)
    if re.search(r"\[\^|https?://|§|U\.S\.C\.|C\.F\.R\.|I&N Dec\.", original):
        return original
    broken = BROKEN_LINE.search(original)
    # A box border often becomes an isolated 1 between runs of dashes and
    # underscores. Never ignore a digit in an amount, date or intact word.
    numbers = re.sub(r"(?<=[_\-~])[01](?=[_\-~])", "", original) if broken else original
    if NUMBER.findall(numbers) != NUMBER.findall(candidate):
        return original
    candidate = candidate.translate(str.maketrans("‘’“”", "''\"\""))
    candidate = re.sub(r"[_—~|]+ *(?=\[redacted\])|(?<=\[redacted\]) *[_—~|]+", " ", candidate)
    candidate = re.sub(r"\s+", " ", candidate).strip()
    if ("[redacted]" not in candidate and not broken) or re.search(r"[|_~]|[<>=]{2}", candidate):
        return original

    def letters(text: str) -> str:
        return re.sub(r"[\W_]", "", text.lower().replace("[redacted]", ""))

    old, new = letters(original), letters(candidate)
    if old.strip("il") == new == "":
        return candidate
    if not new:
        return original
    shared = SequenceMatcher(None, old, new, autojunk=False)
    if shared.ratio() < .87:
        # Some damaged lines lose an entire phrase at the end. Require
        # nearly all visible source letters to be present in the same order.
        if not broken or len(old) < 32 or len(new) > 1.65 * len(old):
            return original
        if sum(m.size for m in shared.get_matching_blocks()) < .94 * len(old):
            return original
    # Do not replace intact words just because the rest of the line matches.
    for word in re.findall(r"[A-Za-z]{3,}", original.replace("[redacted]", "")):
        if word.lower() not in new and word.strip("IlD").lower() not in new:
            return original
    if candidate.count("[redacted]") < original.count("[redacted]"):
        return original
    if old == new and not broken and original.count("[redacted]") == candidate.count("[redacted]"):
        return original
    return candidate


class ScanRepair:
    """Cache the expensive visual pass by PDF and language model, separately from Markdown."""

    def __init__(self, pdf: Path, tessdata: Path, cache: Path):
        self.tessdata = tessdata
        self.cache = cache_path(cache, pdf, model_digest(tessdata))
        self.rows = json.loads(self.cache.read_text(encoding="utf-8")) if self.cache.exists() else []
        self.changed = 0

    def apply(self, page: fitz.Page, lines: list[Line]) -> None:
        if page.number >= len(self.rows):
            self.rows.append(ocr_rows(page, lines, empty_boxes(page), self.tessdata))
            if page.number + 1 == page.parent.page_count:
                save_scan_cache(self.cache, self.rows)
        text = "\n".join(line.text for line in lines)
        for line in lines:
            other = self.rows[page.number].get(f"{line.baseline:.1f}")
            if other:
                chosen = choose_reading(line.text, other)
                if (other == "[redacted]" and re.fullmatch(r"\[\^\d+\]", line.text)
                        and text.count(line.text) > 1):
                    chosen = other
                if chosen != line.text:
                    self.changed += 1
                    line.text = chosen
