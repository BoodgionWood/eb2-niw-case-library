"""Recover reading order and note boundaries from the AAO PDF text layer."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median
from typing import Optional

import fitz

from pdf_scan import ScanRepair, gray_redactions, recover_raised_digits


@dataclass
class PdfTextBlock:
    text: str
    bbox: tuple[float, float, float, float]
    font_size: float
    page_width: float
    page_height: float
    note_area: Optional[bool] = None


@dataclass
class Line:
    text: str
    left: float
    top: float
    right: float
    bottom: float
    baseline: float
    size: float
    block: int
    tabular: bool = False


# A small, raised digit is much better evidence of a footnote than a bare
# number following a period. OCR sometimes puts the comma in the same span.
RAISED_DIGIT = re.compile(r"([0-9]{1,2}|[1-9][°º]|[Il])([,.;:]?)$")
NOTE_LABEL = re.compile(r"^\[\^(\d+)\]")
BULLET = re.compile(r"^[•●▪◦‣*-](?:\s|$)")
ORDER = re.compile(r"^(?:(?:FURTHER )?[OQ]R[Dn]ER|NOTICE):\s*")
ROMAN_HEADING = re.compile(
    r"^[.,· ]*([IlLiTJ1!VX]{1,5})[. ]+"
    r"((?:LAW|ANALYSIS|CONCLUSION|BACKGROUND|DISCUSSION|LEGAL FRAMEWORK)\b[A-Z ,&-]*)$"
)
FIELD = re.compile(r"^[A-Z]\.\s*[\dIl]{1,2}(?:[.-][A-Z])?[.:]?\s+")
FIELD_LABEL = re.compile(r"^[A-Z]\.\s*[\dIl]{1,2}(?:[.-][A-Z])?[.:]?$")
AMOUNT = re.compile(r"(?:None|N/A|[($\d][\d,.$%() -]*)(?:\[\^\d+\])?$")
YEAR_CELL = re.compile(r"(?:19|20)[0-9Iil]{2}$")
# Scans of the older italic "Matter of ..." running title often corrupt
# the first capital and the word "of". Only use this in the outer margin.
RUNNING_TITLE = re.compile(r"^.{1,6}a[lrti/uf!.,]{1,3}[ec][rn]", re.I)


def read_line(line: dict, block_index: int) -> Optional[Line]:
    spans = [s for s in line["spans"] if s["text"].strip()]
    if not spans:
        return None
    main = max(spans, key=lambda s: len(s["text"].strip()))
    baseline, size = main["origin"][1], main["size"]
    text = ""
    for span in line["spans"]:
        value = span["text"]
        match = RAISED_DIGIT.fullmatch(value.strip())
        offset = baseline - span["origin"][1]
        raised = offset > 1.35 and span["size"] < min(9.5, size * .87)
        # A distorted span beside a redaction can have the full body font
        # size. Require a real baseline shift before trusting its font flag.
        if value.strip().isdigit() and span["flags"] & fitz.TEXT_FONT_SUPERSCRIPT:
            raised |= offset > 2.6 or (span["size"] < 8.5 and (offset > 1 or len(main["text"].strip()) < 3))
        small_digit = (match and match[1].isdigit() and match[2] == "," and text.endswith(" ")
                       and span["size"] < min(8.5, .76 * size))
        if match and (raised or small_digit):
            number = match[1].translate(str.maketrans("Il°º", "1100"))
            text = text.rstrip() + f"[^{number}]" + match[2] + (" " if value.endswith(" ") else "")
        else:
            # The OCR layer often ends a font run with a preposition and
            # starts the next one without emitting the intervening space.
            if value[:1].isalpha() and re.search(r"\b(?:of|if|If|to|the)$", text):
                text += " "
            text += value
    if len(spans) == 1 and size < 8.6 and RAISED_DIGIT.fullmatch(text.strip()) and text.strip().isdigit():
        # Some superscripts occupy a line of their own.
        text = f"[^{text.strip()}]"
        baseline += size * .55
    return Line(text.strip(), *line["bbox"], baseline, size, block_index)


def combine_row(parts: list[Line]) -> Line:
    """Join fragments sharing a baseline, including detached bullets and labels."""
    if len(parts) == 1:
        return parts[0]
    parts.sort(key=lambda line: line.left)
    main = max(parts, key=lambda line: len(line.text))
    cells = [parts[0].text]
    for prev, part in zip(parts, parts[1:]):
        gap = part.left - prev.right
        if part.text.startswith("[^") or (cells[-1].endswith("$") and part.text[:1].isdigit()):
            cells[-1] += part.text
        elif "$" in cells[-1] and gap < 4 and len(part.text) <= 2 and part.size < 9:
            cells[-1] += " " + part.text
        elif gap > 22 and re.search(r"(?:\b[Il]|\|)$", cells[-1]) and re.match(r"^[Il|]", part.text):
            cells[-1] = cells[-1][:-1].rstrip() + " [redacted] " + part.text[1:].lstrip()
        else:
            cells.append(part.text)
    # Keep rows of figures together instead of reading down each column.
    money = sum("$" in cell and len(cell) <= 25 for cell in cells)
    if money >= 2:
        cells = [re.sub(r"^(?:[I·.] )?(?=\$)|^[·.]\s*(?=None$)", "", cell) for cell in cells]
    numeric = sum(bool(AMOUNT.fullmatch(cell)) or ("$" in cell and len(cell) <= 25) for cell in cells)
    table = len(cells) >= 3 and (
        (money >= 2 and numeric >= len(cells) - 2)
        or (numeric >= len(cells) - 1 and not re.fullmatch(r"\d+[.)]", cells[0]))
    )
    text = "| " + " | ".join(cells) + " |" if table else " ".join(cells)
    tabular = table or bool(FIELD.match(text))
    return Line(text.strip(), parts[0].left, min(p.top for p in parts),
                max(p.right for p in parts), max(p.bottom for p in parts),
                main.baseline, main.size, main.block, tabular)


def financial_rows(rows: list[list[Line]]) -> list[Line]:
    """Reassemble wrapped column headings above rows of amounts."""
    lines = [combine_row(row) for row in rows]
    if not any(line.text.startswith("| ") for line in lines):
        return lines
    result = []
    i = 0
    while i < len(rows):
        title = rows[i]
        first = title[0].text
        header = re.match(r"^(?:Year\b|Gross income$|Wages Paid:|Beneficiary$|Receipt#|Instant$|Other [I1]-140)", first)
        years = all(YEAR_CELL.fullmatch(p.text) for p in title)
        # A header may span several printed lines, with a lower tier for years.
        if (header or years) and len(title) > 1:
            j = i + 1
            while j < min(len(rows), i + 5) and not (lines[j].text.startswith("| ") and
                    any("$" in p.text or re.search(r"\d[,.]\d", p.text) for p in rows[j])):
                j += 1
            if j < min(len(rows), i + 5) and lines[j].text.startswith("| "):
                width = lines[j].text.count("|") - 1
                cells = [part.text for part in title]
                if years:
                    cells = [value.translate(str.maketrans("Iil", "111")) for value in cells]
                # In justified text the OCR can put "between" at the
                # beginning of the neighboring net-income heading.
                for k, value in enumerate(cells):
                    if k and value.startswith("between Net ") and cells[k - 1] == "Difference":
                        cells[k - 1] += " between"
                        cells[k] = value.removeprefix("between ")
                caption = ""
                for row in rows[i + 1:j]:
                    if all(p.text.strip("-") == "" for p in row):
                        continue
                    year_labels = [p.text for p in row if YEAR_CELL.fullmatch(p.text)]
                    if len(year_labels) >= 2 and all(YEAR_CELL.fullmatch(p.text) or p.text == "I" for p in row):
                        caption = cells.pop()
                        cells.extend(y.translate(str.maketrans("Iil", "111")) for y in year_labels)
                        break
                    for part in row:
                        column = min(range(len(title)), key=lambda k: abs(title[k].left - part.left))
                        cells[column] += " " + part.text
                if cells[0] == "Year" and len(cells) + 1 == width and cells[1] == "Deficiencies in Net income wages paid":
                    cells[1:2] = ["Deficiencies in wages paid", "Net income"]
                if cells[0] == "Year Net Income Net Current Assets" and width == len(cells) + 2:
                    cells[:1] = ["Year", "Net Income", "Net Current Assets"]
                if len(cells) == width + 1 and cells[-2].startswith("Net Assets") and cells[-1] == "Current":
                    cells[-2:] = [cells[-2].replace("Net Assets", "Net Current Assets")]
                if (years or cells[0] == "Gross income") and len(cells) == width - 1:
                    cells.insert(0, "")
                if len(cells) == width:
                    if caption:
                        caption = caption.replace("ofwage", "of wage").replace("wages _Qaid", "wages paid")
                        result.append(replace(lines[i], text=caption, tabular=True))
                    cells = [cell.rstrip(" ·").replace("Other 1-140", "Other I-140")
                             for cell in cells]
                    result.append(replace(lines[i], text="| " + " | ".join(cells) + " |", tabular=True))
                    i = j
                    continue
        result.append(lines[i])
        i += 1
    return result


def form_rows(rows: list[list[Line]]) -> list[Line]:
    """Keep multi-line questions and answers in the same labor certification field."""
    fields = [i for i, row in enumerate(rows) if any(FIELD_LABEL.fullmatch(p.text) for p in row)]
    answers = Counter(round(part.left / 5) * 5 for i in fields for part in rows[i]
                      if part.text in {"Yes", "No"} and part.left > 250)
    if not answers or answers.most_common(1)[0][1] < 2:
        return financial_rows(rows)
    column = answers.most_common(1)[0][0] - 4
    result = []
    for i, row in enumerate(rows):
        line = combine_row(row)
        if (result and result[-1].tabular and FIELD.match(result[-1].text)
                and i not in fields and line.left > result[-1].left + 12
                and line.baseline - result[-1].baseline < 18):
            # Attach wrapped text to its column, ahead of the answer if necessary.
            questions.extend(p.text for p in row if p.left < column)
            values.extend(p.text for p in row if p.left >= column)
            result[-1].text = " ".join(questions + values)
            result[-1].baseline = line.baseline
            result[-1].bottom = line.bottom
        else:
            questions = [p.text for p in row if p.left < column]
            values = [p.text for p in row if p.left >= column]
            result.append(line)
    return result


def page_lines(page: fitz.Page) -> list[Line]:
    # Do not materialize the full-page scan in every text dictionary.
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES & ~fitz.TEXT_PRESERVE_LIGATURES
    parts = []
    for i, block in enumerate(page.get_text("dict", flags=flags)["blocks"]):
        for raw in block.get("lines", []):
            line = read_line(raw, i)
            if line:
                parts.append(line)
    rows: list[list[Line]] = []
    for part in sorted(parts, key=lambda line: line.baseline):
        if not rows or part.baseline - rows[-1][0].baseline > 4.2:
            rows.append([])
        rows[-1].append(part)
    # Detached superscripts can skew the inferred baseline of a currency
    # cell, leaving a fragment just above the rest of its row.
    for i in range(len(rows) - 1, 0, -1):
        if (rows[i][0].baseline - rows[i - 1][0].baseline < 7
                and all(any("$" in p.text for p in row) for row in rows[i - 1:i + 1])):
            rows[i - 1].extend(rows.pop(i))
    rows = [row for i, row in enumerate(rows)
            if not (i and len(row) == 1 and row[0].text in {"'", "I", "|"}
                    and any("$" in cell.text for cell in rows[i - 1]))]
    bars = gray_redactions(page, [row[0].baseline for row in rows])
    for i, spans in bars.items():
        row = rows[i]
        for left, right in spans:
            center = (left + right) / 2
            if not any(part.left <= center <= part.right for part in row):
                ref = row[0]
                row.append(Line("[redacted]", left, ref.top, right, ref.bottom, ref.baseline, ref.size, ref.block))
    return form_rows(rows)


def without_margins(page: fitz.Page, lines: list[Line]) -> list[Line]:
    """Remove furniture before it can be joined to a body paragraph."""
    w, h = page.rect.width, page.rect.height
    top_text = " ".join(row.text for row in lines if row.top < .18 * h)
    aao_logo = re.search(r"Prece?dent Decision|Administrative Appeals|U.S. Citizenship", top_text, re.I)
    kept = []
    for row in lines:
        t = row.text
        if page.number == 0 and aao_logo and row.top < .235 * h:
            # The two halves of the letterhead may overlap vertically,
            # or the scanner may put the agency name above the logo.
            if re.search(
                r"prec.?dent|appeals.? o|citizenship|\band I\w{2,6}igration|^Services\b|Department of Homeland Security|"
                r"Capital Gateway Drive|Camp Springs, MD", t, re.I,
            ) and not re.search(r"\b(?:DA ?TE|IN ?RE|MATTER OF|APPEAL|MOTION|FORM)\b", t, re.I):
                if "(b)(6)" in t:
                    row.text = "(b)(6)"
                else:
                    continue
            if row.top < .085 * h and RUNNING_TITLE.match(t) and "-" in t:
                continue
            if re.fullmatch(r"[I'\\.\s]{1,3}", t):
                continue
        if page.number:
            if (row.top < .085 * h and len(t) < 58 and row.left < .2 * w and "Dec." not in t
                    and (RUNNING_TITLE.match(t) or re.match(r"^.{2,12}\s+o[fj(/].{0,6}[A-Z0-9]-", t))
                    and ("-" in t or " of" in t or len(t) < 12)):
                continue
            if row.top < .12 * h and re.match(r"^(?:Cite as .+Interim Decision|\(b\)\(6\)$)", t):
                continue
        if row.top < .10 * h or row.top > .92 * h:
            if re.fullmatch(r"[\W_]{1,45}|[a-zA-Z][,.]?", t) or t in {"www.uscis.gov", "REV 1/2025"}:
                continue
        centered = abs((row.left + row.right) / 2 - w / 2) < .09 * w
        if centered and row.top > .85 * h and re.fullmatch(r"[\W_]*(?:\d(?:\s?\d){0,2}|[iIGs])[\W_]*", t):
            continue
        if t in {"I", ".", ")", "'", "\\"} and (row.size < 8 or row.size > 16):
            continue
        if row.top > .8 * h and re.fullmatch(r"\(?continued[. …]*\)?", t, re.I):
            continue
        kept.append(row)
    return kept


def note_boundary(page: fitz.Page, lines: list[Line], body_size: float, previous_notes: bool = False) -> int:
    """Locate the note area using the printed separator, then marker and font evidence."""
    w, h = page.rect.width, page.rect.height
    # Word uses a two-inch footnote rule and a longer separator for
    # continuations. Some scans use the full body font even below the rule.
    # Prefer the standard rule over long edges of blank redaction boxes.
    rules = sorted((drawing["rect"] for drawing in page.get_drawings()),
                   key=lambda box: abs(box.width - 144))
    for box in rules:
        if not (.09 * w < box.x0 < .16 * w and box.height < 2 and .3 * h < box.y0 < .91 * h):
            continue
        standard = .21 * w < box.width < .26 * w
        continuation = previous_notes and .74 * w < box.width < .84 * w
        if not (standard or continuation):
            continue
        below = next((i for i, row in enumerate(lines) if row.baseline > box.y0 + 2), len(lines))
        if below == len(lines):
            continue
        row = lines[below]
        separated = below > 0 and row.baseline - lines[below - 1].baseline > 20 and row.baseline - box.y0 > 9
        if standard and (row.size < body_size - .65 or NOTE_LABEL.match(row.text)):
            return below
        if continuation and sum(r.size >= body_size - .4 and len(r.text) > 35 for r in lines[below:]) > 1:
            continue
        if separated and (row.size < body_size - .3 or (previous_notes and standard and box.y0 > .83 * h)):
            return below

    for i, row in enumerate(lines[:-1]):
        if (row.top > h * .30 and re.fullmatch(r"[-_~]{15,}", row.text)
                and row.size < 12 and row.left < .2 * w and lines[i + 1].size < body_size - .65):
            return i

    # Older scans lack a vector rule. A small-font run may start with a
    # continuation of the previous page's note, before the first new label.
    for i, row in enumerate(lines):
        if row.top < .28 * h or row.left > .21 * w or row.tabular:
            continue
        labeled = NOTE_LABEL.match(row.text)
        if NOTE_LABEL.fullmatch(row.text):
            # An isolated digit in the middle of normal-sized prose is
            # often an OCR trace of a vertical edge of a redaction box.
            continue
        if row.size >= body_size - .75 and not (labeled and row.size < 10.4):
            continue
        if labeled or re.match(r"^\d{1,2}\s+(?!C\.F\.R\.|U\.S\.C\.)(?=[A-Z])", row.text):
            while i and lines[i - 1].size < body_size - .75 and row.baseline - lines[i - 1].baseline < 16:
                i -= 1
                row = lines[i]
            return i
    # The scanner occasionally misses the rule and the digit immediately
    # below it. Require a reference above a separate small-print footer.
    i = len(lines)
    while i and lines[i - 1].size < min(10.5, body_size - .8) and not lines[i - 1].tabular:
        if i < len(lines) and lines[i].baseline - lines[i - 1].baseline > 16:
            break
        i -= 1
    if (0 < i < len(lines) and lines[-1].baseline > h * .8 and lines[i].top > h * .50
            and lines[i].baseline - lines[i - 1].baseline > 18
            and (previous_notes or any("[^" in line.text for line in lines[:i]))):
        return i
    return len(lines)


def starts_paragraph(prev: Line, row: Line) -> bool:
    if row.tabular or prev.tabular or BULLET.match(row.text) or ORDER.match(row.text):
        return True
    if ROMAN_HEADING.fullmatch(row.text) or ROMAN_HEADING.fullmatch(prev.text):
        return True
    if row.baseline - prev.baseline > min(19, max(17, 1.55 * prev.size)):
        return True
    if row.block == prev.block:
        return False
    # Some typeset PDFs use an indent with no extra leading. A new PDF block
    # by itself is unreliable, particularly around redactions.
    if re.search(r'[.?!][”"\')\]]*(?:\[\^\d+\])?$', prev.text):
        return row.left - prev.left > 9 or (prev.right < 465 and row.text[:1].isupper())
    return False


def extract_pdf_layout_pages(
    pdf_path: Path, scan: Optional[ScanRepair] = None,
) -> tuple[list[list[PdfTextBlock]], int]:
    pages = []
    with fitz.open(pdf_path) as doc:
        for page in doc:
            lines = page_lines(page)
            if scan:
                scan.apply(page, lines)
            lines = without_margins(page, lines)
            sizes = [row.size for row in lines if len(row.text) > 45 and row.top < .76 * page.rect.height
                     and not row.tabular and row.size >= 10.5]
            body_size = median(sizes) if sizes else 11.7
            previous_notes = bool(pages and pages[-1] and pages[-1][-1].note_area)
            split = note_boundary(page, lines, body_size, previous_notes)
            labels = {m[1] for row in lines[split:] if (m := NOTE_LABEL.match(row.text))}
            if labels:
                linked = set(re.findall(r"\[\^(\d+)\]", " ".join(row.text for row in lines[:split])))
                recover_raised_digits(page, lines[:split], labels - linked)
            groups: list[list[Line]] = []
            for i, row in enumerate(lines):
                if i == 0 or i >= split or starts_paragraph(lines[i - 1], row):
                    groups.append([])
                groups[-1].append(row)
            blocks = []
            for group in groups:
                bbox = (min(r.left for r in group), group[0].top, max(r.right for r in group), group[-1].bottom)
                blocks.append(PdfTextBlock(
                    "\n".join(r.text for r in group), bbox, median(r.size for r in group),
                    page.rect.width, page.rect.height,
                    split < len(lines) and group[0].baseline >= lines[split].baseline,
                ))
            pages.append(blocks)
        return pages, doc.page_count
