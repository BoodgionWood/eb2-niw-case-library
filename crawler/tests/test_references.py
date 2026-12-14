"""Independent comparisons against the published precedent and chapter, including notes."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter

import fitz
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt

from build_review import read_bundle
from layout import (DHANASAR_NAME, DHANASAR_PDF, MANIFESTS, MARKDOWN, POLICY,
                    POLICY_NAME, POLICY_PDF, POLICY_SNAPSHOT, REVIEW, ROOT)
from policy import plain_markdown


def compact(text):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", text).casefold())


def body(stem):
    raw = (MARKDOWN / (stem + ".md")).read_text(encoding="utf-8")
    return raw.split("---\n", 2)[2].split("\n", 1)[1]


def test_dhanasar_against_all_eleven_physical_pages():
    # Independently read the two regions of each official page. Pages 3 and
    # 8 start their small print with a continuation from the preceding page.
    boundaries = {2: 661, 3: 480, 4: 649, 5: 661, 6: 577, 7: 661, 8: 689, 10: 661}
    text, notes = [], []
    with fitz.open(ROOT / DHANASAR_PDF) as doc:
        assert len(doc) == 11
        for number, page in enumerate(doc, 1):
            cut = boundaries.get(number, 735)
            for dest, top, end in ((text, 0, cut + 2), (notes, cut-6, 770)):
                if dest is notes and number not in boundaries:
                    continue
                lines = page.get_text("text", clip=(0, top, 610, end), sort=True).splitlines()
                for line in (s.strip() for s in lines):
                    if line.startswith("Cite as 26 I&N") and number != 1:
                        continue
                    if line == str(883 + number) or line.startswith(("(continued", "____")):
                        continue
                    dest.append(line)
    main, footnotes = body(DHANASAR_NAME).split("## Notes")
    assert compact(main) == compact(" ".join(text))
    assert compact(footnotes) == compact(" ".join(notes))
    assert re.findall(r"\[\^(\d+)\]", main) == [str(n) for n in range(1, 12)]


def test_policy_against_independent_source_html_and_print():
    source = BeautifulSoup((ROOT / POLICY_SNAPSHOT).read_text(encoding="utf-8"), "lxml")
    raw = next(r for r in map(json.loads, (MANIFESTS / "manifest_downloaded_all.jsonl").read_text().splitlines())
               if r["kind"] == POLICY)
    assert source.select_one('meta[name="source-sha256"]')["content"] == raw["sha256"]
    original = ROOT / raw["rel_path"]
    if original.is_file():
        assert raw["sha256"] == hashlib.sha256(original.read_bytes()).hexdigest()
    guidance = source.select_one("#guidance")
    resources = source.select_one("#resources")
    anchors = [a["id"].split("-")[-1] for a in guidance.select('a[id^="footnote-"]')]
    assert anchors and len(anchors) == len(set(anchors))
    with fitz.open(ROOT / POLICY_PDF) as pdf:
        printed = " ".join(p.get_text("text", clip=(0, 38, 612, 754), sort=True) for p in pdf)
        assert compact(printed) == compact(source.body.get_text(" "))
        dest = pdf.resolve_names()
        assert all("footnote-" + n in dest and "footnotelink-" + n in dest for n in anchors)
        assert not any(v.get("file") for p in pdf for v in p.get_links())
    contents, notes = body(POLICY_NAME).split("## Notes")
    text, links = contents.split("## Resources")
    assert re.findall(r"\[\^(\d+)\]", text) == anchors
    assert re.findall(r"^\[\^(\d+)\]:", notes, re.M) == anchors
    md = re.sub(r"\[\^(\d+)\]", r" [\1] ", contents + "\n\n" + notes)
    rendered = BeautifulSoup(MarkdownIt().enable("table").render(md), "lxml")
    source_uris = [a["href"] for el in (guidance, resources) for a in el.select('a[href^="http"]')]
    assert Counter(t["href"] for t in rendered.select("a[href]")) == Counter(source_uris)
    header = next(tag for tag in guidance.select("h2") if tag.get_text(strip=True) == "Footnotes")
    source_notes = [tag.extract() for tag in header.find_next_siblings()]
    header.decompose()
    assert compact(plain_markdown(text)) == compact(guidance.get_text(" "))
    assert compact(plain_markdown("Resources" + links)) == compact(resources.get_text(" "))
    assert compact(plain_markdown(notes)) == compact(" ".join(n.get_text(" ") for n in source_notes))


def test_every_policy_note_is_mapped_to_its_own_printed_anchor():
    with fitz.open(ROOT / POLICY_PDF) as pdf:
        anchors = {n: loc["page"] + 1 for n, loc in pdf.resolve_names().items()}
    case, doc = next((case, doc) for case, doc in read_bundle(REVIEW) if case["kind"] == POLICY)
    for side in ("a", "b"):
        notes = {m[1]: doc["page"][side][i] for i, text in enumerate(doc[side])
                 if (m := re.match(r"^\[\^(\d+)\]:", text))}
        assert len(notes) == case["notes"] == 104
        assert all(anchors["footnote-" + n] == page for n, page in notes.items())
