"""Checks for the offline reviewer. These do not require the raw PDF archive."""

import base64
import gzip
import json
import struct

import fitz
import pytest

import build_review as review


def decode(data):
    return json.loads(gzip.decompress(base64.b64decode(data, validate=True)))


def test_reader_preserves_text_and_does_not_embed_source_as_html():
    sha = "d" * 64
    blocks = ["In Re: 123456", "A <tag> and </script>\nsecond line", "### ORDER"]
    text = f'---\nsha256: "{sha}"\n---\n# Title\n\n' + "\n\n".join(blocks) + "\n"
    assert review.split_document(text) == (sha, blocks)
    encoded = review.encode(blocks)
    assert "<" not in encoded
    assert decode(encoded) == blocks
    with pytest.raises(ValueError):
        review.split_document(text.replace(sha, "wrong"))


def test_reflow_aligns_two_paragraphs_and_moves_the_correct_note():
    before = ["The decision refers to", "[^1]: First note.", "an earlier opinion.[^1]", "ORDER: Denied."]
    after = ["The decision refers to an earlier opinion.[^1]", "ORDER: Denied.", "## Notes", "[^1]: First note."]
    joined, unchanged, note = review.compare(before, after)
    assert (joined["b"], joined["a"]) == ([0, 2], [0])
    [(old_start, old_end)], [(start, end)] = joined["diff"]
    assert (before[0] + "\n\n" + before[2])[old_start:old_end] == "to\n\nan"
    assert after[0][start:end] == "to an"
    assert unchanged == {"b": [3], "a": [1]}
    assert note == {"b": [1], "a": [3], "note": "1", "moved": True}


def test_duplicate_and_unnumbered_note_text_survives_comparison():
    old = ["Ruling", "[^3]: First.", "[^3]: Another."]
    new = ["Ruling", "## Notes", "- 3 First.", "[^3]: Another."]
    rows = review.compare(old, new)
    assert {r.get("note") for r in rows} == {None, "3", "unassigned"}
    assert sorted(i for r in rows for i in r["a"]) == [0, 2, 3]
    assert sorted(i for r in rows for i in r["b"]) == [0, 1, 2]
    assert review.issues_for({"pdf_date": "2025-01-02", "unlinked_footnotes": [2, 3],
                              "unassigned_notes": 1}) == ["date", "unassigned", "2", "3"]


def test_difference_offsets_cover_spaces_and_browser_unicode():
    assert review.differences("one,two", "one, two") == ([[3, 7]], [[3, 8]])
    assert review.differences("𝛼 15", "𝛼 150") == ([[3, 5]], [[3, 6]])
    assert review.differences("one", "one") == ([], [])


def test_legacy_pages_are_metadata_and_edited_paragraphs_are_not_guessed():
    blocks, pages = review.legacy_pages(["## Page 1", "Start", "## Page 2", "ORDER: Granted.",
                                        "[^1]: Note", "## Page 3", "[No extractable text on this page.]"])
    assert blocks == ["Start", "ORDER: Granted.", "[^1]: Note", "[No extractable text on this page.]"]
    assert pages == [1, 2, 2, 3]
    assert review.map_pages(["Start", "Edited", "[^1]: Note"], blocks, pages) == [1, None, 2]


def test_position_match_uses_the_known_pdf_page_and_skips_ambiguous_text(tmp_path):
    path = tmp_path / "case.pdf"
    with fitz.open() as pdf:
        pdf.new_page(width=612, height=792).insert_text((50, 150), "A shared phrase.")
        page = pdf.new_page(width=612, height=792)
        page.insert_text((50, 80), "A shared phrase.")
        page.insert_text((50, 300), "A shared phrase.")
        page.insert_text((50, 700), "1 The applicant qualifies under the statute.")
        pdf.save(path)
    doc = {"a": ["A shared phrase.", "## Notes", "[^1]: The applicant qualifies under the statute."],
           "b": ["A shared phrase."], "page": {"a": [2, None, 2], "b": [1]}}
    review.add_positions(path, doc)
    assert doc["dims"] == [[612, 792], [612, 792]]
    assert doc["y"]["a"][:2] == [0, 0]
    assert 670 < doc["y"]["a"][2] <= 700
    assert 120 < doc["y"]["b"][0] <= 150


HTML = review.REVIEW


def embedded_parts():
    with HTML.open(encoding="utf-8") as f:
        for line in f:
            if line.startswith('<script type="application/octet-stream" id="'):
                name, blob = line.split('id="', 1)[1].split('">', 1)
                yield name, decode(blob.split("<", 1)[0])


@pytest.mark.skipif(not HTML.exists(), reason="Offline viewer has not been built")
def test_offline_viewer_includes_every_decision_and_flagged_page():
    index = {r["markdown_rel_path"]: r for r in review.json_lines(review.ROOT / "markdown/index.jsonl")
             if r["status"] == "converted"}
    # Read the catalog first, then check each batch without retaining all texts in memory.
    with HTML.open(encoding="utf-8") as f:
        line = next(line for line in f if line.startswith('<script type="application/octet-stream" id="catalog">'))
    catalog = decode(line.split(">", 1)[1].split("<", 1)[0])
    entries = catalog["cases"]
    assert catalog["baseline"] == review.BASELINE
    assert len(index) == len(entries) > 0
    seen = set()
    for n, (name, batch) in enumerate(embedded_parts()):
        if name == "catalog":
            break
        assert name == f"part-{n}"
        assert len(batch) == min(catalog["size"], len(entries) - len(seen))
        for doc in batch:
            case = entries[len(seen)]
            path = case["id"]
            assert path not in seen
            seen.add(path)
            row = index[path]
            assert case["pdf"] == row.get("print_copy", row["source_rel_path"])
            if case["kind"] in {review.POLICY, review.DHANASAR}:
                assert base64.b64decode(doc["referencePdf"], validate=True) == (review.ROOT / case["pdf"]).read_bytes()
            else:
                assert "referencePdf" not in doc
            assert case["flags"] == review.issues_for(row), path
            assert (case["sha"], doc["a"]) == review.split_document((review.ROOT / path).read_text(encoding="utf-8")), path
            assert doc["b"] and doc["a"]
            assert len(doc["dims"]) == row.get("page_count", case["pages"]) == case["pages"], path
            for side in ("a", "b"):
                used = sorted(i for pair in doc["rows"] for i in pair[side])
                assert used == [i for i, t in enumerate(doc[side]) if t != "## Notes"], path
                assert len(doc[side]) == len(doc["page"][side]) == len(doc["y"][side]), path
                for i in used:
                    page = doc["page"][side][i]
                    assert 1 <= page <= case["pages"], path
                    assert 0 <= doc["y"][side][i] <= doc["dims"][page-1][1], path
            assert sorted(flag for s in doc["scans"] for flag in s["flags"]) == sorted(case["flags"]), path
            for scan in doc["scans"]:
                assert 1 <= scan["page"] <= row["page_count"], path
                for flag in scan["flags"]:
                    if flag == "date":
                        assert scan["page"] == 1, path
                    else:
                        prefix = "- " if flag == "unassigned" else f"[^{flag}]:"
                        index_start = doc["a"].index("## Notes") + 1
                        note = next(i for i in range(index_start, len(doc["a"])) if doc["a"][i].startswith(prefix))
                        assert doc["page"]["a"][note] == scan["page"], path
                png = base64.b64decode(scan["image"], validate=True)
                assert png.startswith(b"\x89PNG\r\n\x1a\n")
                w, h = struct.unpack(">II", png[16:24])
                x, y, width, height = scan["crop"]
                assert 0 <= x < x + width <= w and 0 <= y < y + height <= h, path
    assert seen == index.keys()
