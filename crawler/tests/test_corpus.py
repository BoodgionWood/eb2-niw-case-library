"""Offline consistency checks for the versioned corpus. No raw PDFs required."""

import json
import re
from pathlib import Path

import pytest

from pdf_to_markdown import markdown_output_rel_path

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "markdown/index.jsonl"
MANIFEST = ROOT / "crawler/manifests/manifest_downloaded_all.jsonl"
pytestmark = pytest.mark.skipif(not INDEX.exists() and not MANIFEST.exists(), reason="No published corpus")


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def test_published_index_links_every_download_once():
    sources = [r for r in read_rows(MANIFEST) if r["status"] in {"existing", "downloaded"}
               and r["kind"] != "policy_manual_eb2_niw_export_html"]
    entries = read_rows(INDEX)
    by_source = {r["source_rel_path"]: r for r in entries}
    assert len(by_source) == len(entries) == len(sources)
    assert len({r["markdown_rel_path"] for r in entries}) == len(entries)
    assert {r["rel_path"] for r in sources} == by_source.keys()
    for source in sources:
        entry = by_source[source["rel_path"]]
        assert entry["status"] == "converted", entry
        expected = Path("markdown") / markdown_output_rel_path(source["rel_path"])
        assert entry["markdown_rel_path"] == str(expected)
        with (ROOT / expected).open(encoding="utf-8") as f:
            assert next(f) == "---\n", expected
            metadata = {}
            for line in f:
                if line == "---\n":
                    break
                key, value = line.split(": ", 1)
                metadata[key] = json.loads(value)
        assert metadata["file_url"] == source["file_url"], expected
        assert metadata["sha256"] == source["sha256"], expected
        assert not Path(metadata["source_path"]).is_absolute(), expected
        assert ".." not in Path(metadata["source_path"]).parts, expected
        if "page_count" in entry:
            assert int(metadata["page_count"]) == entry["page_count"] > 0, expected


def test_published_decisions_have_continuous_text_and_accounted_for_notes():
    furniture = re.compile(
        r"^(?:## Page \d+|\[No extractable text on this page\.\]|\d{1,3}|"
        r"Non-Precedent Decision of the Administrative Appeals Office)$", re.M
    )
    for entry in read_rows(INDEX):
        if entry.get("pdf_mode") != "clean":
            continue
        path = ROOT / entry["markdown_rel_path"]
        text = path.read_text(encoding="utf-8")
        body = text.split("---\n", 2)[2].split("\n\n", 1)[1].rstrip()
        assert body and len(body) == entry["chars"], path
        assert not furniture.search(body), path
        assert "\xad" not in body and "\n\n\n" not in body, path
        definitions = re.findall(r"^\[\^(\d+)\]: ", body, re.M)
        references = set(re.findall(r"\[\^(\d+)\]", re.sub(r"^\[\^\d+\]: ", "", body, flags=re.M)))
        assert len(definitions) == len(set(definitions)), path
        assert references <= set(definitions), path
        unlinked = sorted(map(int, set(definitions) - references))
        assert unlinked == entry.get("unlinked_footnotes", []), path


def test_dhanasar_continuation_stays_in_the_correct_note():
    path = ROOT / "markdown/Matter_of_Dhanasar.md"
    body, notes = path.read_text(encoding="utf-8").split("\n## Notes\n")
    assert "published materials that cite his work" in body
    assert "ORDER: The appeal is sustained and the petition is approved." in body
    assert re.findall(r"^\[\^(\d+)\]:", notes, re.M) == [str(n) for n in range(1, 12)]
    note_ten = notes.split("[^10]: ", 1)[1].split("\n", 1)[0]
    assert "entrepreneur or self-employed inventor" in note_ten


def test_reviewed_notes_match_published_source_versions():
    entries = {row["sha256"]: row for row in read_rows(MANIFEST)}
    seen = set()
    for correction in read_rows(ROOT / "crawler/manifests/verified_footnotes.jsonl"):
        source = entries[correction["sha256"]]
        assert source["file_name"] == correction["file_name"]
        path = ROOT / "markdown" / markdown_output_rel_path(source["rel_path"])
        text = path.read_text(encoding="utf-8")
        for number, note in correction["notes"].items():
            key = (source["rel_path"], number)
            assert key not in seen
            seen.add(key)
            assert f"[^{number}]: {note}\n" in text, key


def test_reviewed_passages_and_printed_tables():
    entries = {row["sha256"]: row for row in read_rows(MANIFEST)}
    for record in read_rows(ROOT / "crawler/manifests/verified_passages.jsonl"):
        source = entries[record["sha256"]]
        assert record["file_name"] == source["file_name"]
        md = ROOT / "markdown" / markdown_output_rel_path(source["rel_path"])
        text = md.read_text(encoding="utf-8").partition("## Notes")[0]
        for change in record["changes"]:
            assert change["after"] in text, (md, record["page"], change)
    for source in entries.values():
        if source["kind"] != "aao_nonprecedent_b5":
            continue
        md = ROOT / "markdown" / markdown_output_rel_path(source["rel_path"])
        for block in md.read_text(encoding="utf-8").split("\n\n"):
            if "| --- |" not in block:
                continue
            rows = block.splitlines()
            assert len(rows) >= 3 and rows[1].startswith("| --- |"), md
            assert len({line.count("|") for line in rows}) == 1, md


def test_review_metadata_matches_notes_and_first_page_dates():
    for row in read_rows(INDEX):
        if row.get("pdf_mode") != "clean":
            continue
        md = ROOT / row["markdown_rel_path"]
        text = md.read_text(encoding="utf-8")
        notes = text.partition("\n## Notes\n")[2]
        unidentified = sum(line.startswith("- ") for line in notes.splitlines())
        assert unidentified == row.get("unassigned_notes", 0), md
        if "pdf_date" in row:
            assert row["pdf_date"] != row["filename_date"]
            assert f'decision_date: "{row["filename_date"]}"' in text


def test_every_numbering_gap_and_placeholder_has_an_explanation():
    for row in read_rows(INDEX):
        if row.get("pdf_mode") != "clean":
            continue
        path = ROOT / row["markdown_rel_path"]
        text = path.read_text(encoding="utf-8")
        info = row.get("source_note_exceptions", {})
        if info:
            assert f"source_note_exceptions: {json.dumps(info, sort_keys=True)}" in text
        matches = re.findall(r"^\[\^(\d+)\]: (.+)$", text, re.M)
        labels = []
        for number, content in matches:
            if content.startswith("[No readable footnote text"):
                assert info.get(number) == "unavailable", path
            if content.strip(". ") == "[redacted]":
                assert info.get(number) in {"redacted", "redacted_gap"}, path
            labels.append(3 if info.get(number) == "printed_33" else int(number))
        if row.get("unassigned_notes"):
            assert info.get("unassigned") == "duplicate_3", path
            labels.insert(0, 1)
        assert labels == list(range(1, len(labels) + 1)), path
