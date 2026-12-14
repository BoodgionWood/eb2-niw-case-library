import hashlib

import fitz
import pytest

from audit_footnotes import REPORT, check_source, inspect_document


def test_note_audit_rejects_unexplained_missing_definition(tmp_path):
    path = tmp_path / "example.md"
    sha = "a" * 64
    paragraphs = ["The decision.[^2]", "## Notes", "[^1]: Text."]
    meta = {"id": str(path), "sha":sha, "pages":1, "notes":1}

    def run():
        path.write_text(f'---\nsha256: "{sha}"\n---\n# Case\n\n' + "\n\n".join(paragraphs))
        return inspect_document(meta, {"a":paragraphs, "page":{"a":[1, None, 1]}})

    with pytest.raises(ValueError, match="undefined"):
        run()
    paragraphs[0] = "The decision.[^1]"
    assert run()["linked_entries"] == 1
    paragraphs[-1] = "[^1]: [redacted]"
    with pytest.raises(ValueError, match="redaction"):
        run()
    meta["exceptions"] = {"1":"redacted"}
    assert run()["fully_redacted_labels"] == "1"


def test_independent_header_rule_and_marker_check(tmp_path):
    path = tmp_path / "test.pdf"
    with fitz.open() as pdf:
        p = pdf.new_page(width=612, height=792)
        p.draw_line((72, 660), (216, 660))
        p.insert_text((72,670), "2", fontsize=6)
        p.insert_text((83,674), "A note on this page.", fontsize=10)
        p.insert_text((120,692), "11", fontsize=6)
        pdf.save(path)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    assert check_source((path, sha, 1, {"2"})) == (1, 1, 1, [])
    assert "candidate 2" in check_source((path, sha, 1, {"1"}))[-1][0]


def test_report_includes_all_published_readings():
    import csv
    from layout import INDEX
    import json
    with REPORT.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    index = [json.loads(line) for line in INDEX.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == len(index)
    assert {r["markdown_path"] for r in rows} == {r["markdown_rel_path"] for r in index}
    for row in rows:
        assert int(row["numbered_entries"]) == int(row["linked_entries"]) + len(row["unlinked_labels"].split())
        assert len(row["note_at_page"].split()) == int(row["numbered_entries"]) + int(row["unassigned_entries"])
