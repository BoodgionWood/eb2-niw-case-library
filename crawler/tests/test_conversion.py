import json
from pathlib import Path

import fitz
import pytest

import pdf_to_markdown as convert
from pdf_layout import Line, form_rows
from pdf_scan import choose_reading, empty_boxes, gray_redactions


def make_decision(root: Path) -> convert.ManifestRecord:
    record = convert.ManifestRecord(
        kind="aao_nonprecedent_b5", title="A decision (PDF, 15 KB)",
        decision_date="2026-01-22", source_url="https://www.uscis.gov/list",
        file_url="https://www.uscis.gov/test.pdf", file_name="test.pdf",
        rel_path="cases/pdf/2026/test.pdf", status="downloaded",
    )
    path = root / record.rel_path
    path.parent.mkdir(parents=True)
    with fitz.open() as doc:
        p = doc.new_page(width=612, height=792)
        p.insert_text((360, 100), "Non-Precedent Decision of the", fontsize=12)
        p.insert_text((360, 114), "Administrative Appeals Office", fontsize=12)
        p.insert_text((130, 100), "U.S. Citizenship", fontsize=12)
        p.insert_text((130, 114), "and Immigration", fontsize=12)
        p.insert_text((130, 128), "Services", fontsize=12)
        p.insert_text((72, 173), "In Re: 12345678", fontsize=12)
        p.insert_text((360, 173), "Date: JAN. 21, 2026", fontsize=12)
        p.insert_text((72, 240), "I. LAW", fontsize=12)
        p.insert_text((72, 268), "The applicant met the standard.", fontsize=12)
        p.insert_text((241, 263), "1", fontsize=7)
        p.insert_text((248, 268), "The proof of", fontsize=12)
        p.insert_text((72, 282), "eligibility includes full-", fontsize=12)
        p.draw_line((72, 680), (216, 680))
        p.insert_text((72, 691), "1", fontsize=6)
        p.insert_text((79, 695), "A note with a citation to 8 U.S.C. 1153 and", fontsize=10)
        p.insert_text((310, 751), "1", fontsize=11)
        p = doc.new_page(width=612, height=792)
        p.insert_text((72, 52), "Matter of A-B-, Inc.", fontsize=11)
        p.insert_text((72, 83), "time work and training.", fontsize=12)
        p.insert_text((72, 111), "II. ANALYSIS", fontsize=12)
        p.insert_text((72, 139), "The record also contains", fontsize=12)
        p.draw_line((72, 680), (216, 680))
        p.insert_text((72, 695), "additional evidence from abroad.", fontsize=10)
        p.insert_text((310, 751), "2", fontsize=11)
        p = doc.new_page(width=612, height=792)
        p.insert_text((72, 83), "an expert opinion.", fontsize=12)
        p.insert_text((72, 111), "ORDER:", fontsize=12)
        p.insert_text((144, 111), "The appeal is sustained.", fontsize=12)
        p.insert_text((310, 751), "3", fontsize=11)
        p = doc.new_page(width=612, height=792)
        p.insert_text((310, 751), "4", fontsize=11)
        doc.save(path)
    return record


def render(root: Path, rec: convert.ManifestRecord, **options):
    dest = root / "md"
    row = convert.convert_pdf_to_markdown(rec, root, dest, **options)
    assert row["status"] == "converted", row
    text = (dest / "cases/2026/test.md").read_text()
    return text.split("---\n", 2)[-1], row


def test_exported_paths_do_not_expose_the_checkout_or_an_external_directory(tmp_path):
    rec = make_decision(tmp_path)
    dest = tmp_path / "result"
    row = convert.convert_pdf_to_markdown(rec, tmp_path, dest)
    assert row["markdown_rel_path"] == "cases/2026/test.md"
    pdf_md = (dest / row["markdown_rel_path"]).read_text()
    assert str(tmp_path) not in pdf_md and rec.rel_path in pdf_md
    rec = convert.ManifestRecord(kind="html", file_name="test.html", rel_path="policy/html/test.html",
                                 source_url="https://www.uscis.gov", file_url="https://www.uscis.gov")
    src = tmp_path / rec.rel_path
    src.parent.mkdir(parents=True)
    src.write_text("<main><p>Example.</p></main>")
    row = convert.convert_html_to_markdown(rec, tmp_path, dest)
    assert row["markdown_rel_path"] == "policy/test.md"
    html_md = (dest / row["markdown_rel_path"]).read_text()
    assert str(tmp_path) not in html_md and rec.rel_path in html_md


def test_continuous_decision_links_cross_page_notes_and_omits_empty_pages(tmp_path):
    text, row = render(tmp_path, make_decision(tmp_path))
    assert row["page_count"] == 4
    assert (row["filename_date"], row["pdf_date"]) == ("2026-01-22", "2026-01-21")
    assert "unlinked_footnotes" not in row
    assert text.startswith("# A decision\n\nIn Re: 12345678 Date: JAN. 21, 2026")
    assert "### I. LAW" in text and "### II. ANALYSIS" in text
    assert "standard.[^1] The proof of eligibility includes full-time work and training." in text
    assert "The record also contains an expert opinion." in text
    assert "ORDER: The appeal is sustained.\n\n## Notes" in text
    assert text.endswith("[^1]: A note with a citation to 8 U.S.C. 1153 and additional evidence from abroad.\n")
    for artifact in ("## Page", "No extractable", "Appeals Office", "Matter of A-B-", "\n3\n", "\n4\n"):
        assert artifact not in text


def test_physical_location_of_wrapped_note_does_not_change_text(tmp_path):
    pdf = tmp_path / make_decision(tmp_path).rel_path
    locations = {}
    regular = convert.pdf_markdown_pages(pdf)
    assert convert.pdf_markdown_pages(pdf, note_locations=locations) == regular
    assert locations == {"1": 1}


def test_reviewed_marker_requires_the_pdf_hash_page_and_exact_unique_line(tmp_path, monkeypatch):
    import hashlib
    source = tmp_path / "decision.pdf"
    source.write_bytes(b"reviewed original")
    reading = {"file_name": source.name, "page": 2, "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
               "changes": [{"before": "R New note.", "after": "[^8] New note."}]}
    monkeypatch.setattr(convert, "verified_note_index", lambda name: {source.name: [reading]})

    def block():
        return convert.PdfTextBlock("R New note.", (72, 680, 190, 692), 10, 612, 792, False)

    pages = [[block()], [block()]]
    convert.apply_verified_note_lines(source, pages)
    assert pages[0][0] == block()
    assert pages[1][0].note_area and pages[1][0].text == "[^8] New note."
    pages[1] = [block(), block()]
    convert.apply_verified_note_lines(source, pages)
    assert pages[1] == [block(), block()]
    source.write_bytes(b"different original")
    pages[1] = [block()]
    convert.apply_verified_note_lines(source, pages)
    assert pages[1][0] == block()


def test_local_notes_raw_and_explicit_page_boundaries(tmp_path):
    rec = make_decision(tmp_path)
    local, _ = render(tmp_path, rec, footnote_placement="local")
    assert local.index("full-time work") < local.index("[^1]:") < local.index("### II.")
    assert "## Notes" not in local
    short, _ = render(tmp_path, rec, drop_footnotes=True)
    assert "[^" not in short and "abroad." not in short
    assert "eligibility includes full-time work" in short
    marked, _ = render(tmp_path, rec, page_headings=True)
    assert "full-\n\n## Page 2\n\ntime work" in marked
    raw, _ = render(tmp_path, rec, pdf_mode="raw", page_headings=True)
    assert raw.count("## Page ") == 4
    assert "Administrative Appeals Office" in raw


def test_cli_defaults_and_compatibility_flag(tmp_path):
    rec = make_decision(tmp_path)
    (tmp_path / "manifest_downloaded_all.jsonl").write_text(json.dumps(vars(rec)) + "\n")
    dest = tmp_path / "output"
    args = ["--workers", "1", "--manifest-root", str(tmp_path), "--data", str(tmp_path),
            "--markdown-root", str(dest)]
    for options in ([], ["--no-page-headings"], ["--page-headings"]):
        assert convert.main(args + options) == 0
        text = (dest / "cases/2026/test.md").read_text()
        assert ("## Page 1" in text) == (options == ["--page-headings"])
        assert json.loads((dest / "index.jsonl").read_text())["page_count"] == 4


def test_join_many_pages_and_preserve_structure():
    pages = convert.merge_cross_page_paragraphs([
        "An uninterrupted", "sentence that", "", "runs across\n\n### II. ANALYSIS",
        "Findings:\n\n- First\n- The second", "item continues.\n\nThe next point cites 8 U.S.C.",
        "§ 1153.\n\nThe decision", "ORDER: Denied.",
    ])
    assert pages == [
        "An uninterrupted sentence that runs across", "", "", "### II. ANALYSIS",
        "Findings:\n\n- First\n- The second item continues.",
        "The next point cites 8 U.S.C. § 1153.", "The decision", "ORDER: Denied.",
    ]


@pytest.mark.parametrize("left, right, joined", [
    ("employment-", "based", "employment-based"),
    ("EB\u00ad", "2", "EB-2"),
    ("posi-", "tion", "position"),
    ("https://www.uscis.gov/policy-", "manual/", "https://www.uscis.gov/policy-manual/"),
    ("8 U.S.C. § 1 l 53(b )(2)", "ofthe Act", "8 U.S.C. § 1153(b)(2) of the Act"),
])
def test_prose_repairs(left, right, joined):
    assert convert.join_wrapped_lines([left, right]) == joined


def test_caption_preserves_discrepancies_and_avoids_inventing_a_date():
    assert convert.clean_case_header("InRe: 123 DA TE: WL Y 1 7, 2024") == "In Re: 123 Date: JULY 17, 2024"
    assert convert.clean_case_header("In Re: 123") == "In Re: 123"
    assert convert.clean_case_header("DATE: JAN.l2.2018") == "Date: JAN. 12, 2018"


def test_scan_guard_preserves_digits_citations_and_intact_words():
    assert choose_reading("Letters from I I in 2008.", "Letters from [redacted] in 2008.") == (
        "Letters from [redacted] in 2008."
    )
    assert choose_reading("A ce1iification letter.", "A certification letter.") == "A certification letter."
    for old, new in [
        ("Total 300,000 in wages.", "Total 800,000 in [redacted] wages."),
        ("8 C.F.R. § 204.5(k)(i).", "8 C.F.R. § 204.5(k)(1)."),
        ("Expert letter from ABC Industries.", "Expert letter from [redacted]."),
        ("We did not find merit.", "We did [redacted] find merit."),
    ]:
        assert choose_reading(old, new) == old


def test_empty_rectangle_detection_distinguishes_text_from_redactions():
    with fitz.open() as doc:
        page = doc.new_page(width=612, height=792)
        page.draw_rect((200, 180, 300, 198))
        page.draw_rect((200, 220, 300, 238))
        page.insert_text((210, 234), "An amount")
        page.draw_rect((200, 280, 300, 298), color=None, fill=(.84,) * 3)
        image = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        scan = doc.new_page(width=612, height=792)
        scan.insert_image(scan.rect, pixmap=image)
        boxes = empty_boxes(scan)
        assert len(boxes) == 1 and abs(boxes[0][1] - 180) < 1
        assert len(gray_redactions(scan, [194, 234, 294])[2]) == 1


def test_wrapped_form_questions_do_not_interleave_answers():
    def line(x, y, text):
        return Line(text, x, y - 12, x + 30, y + 3, y, 12, 1)
    rows = [
        [line(90, 100, "H.8"), line(130, 100, "Is an alternate"), line(370, 100, "No")],
        [line(130, 114, "occupation acceptable?")],
        [line(90, 128, "H.9"), line(130, 128, "Is training required?"), line(370, 128, "Yes")],
    ]
    assert [row.text for row in form_rows(rows)] == [
        "H.8 Is an alternate occupation acceptable? No", "H.9 Is training required? Yes",
    ]


def test_alternate_ocr_requires_matching_words_and_numeric_punctuation():
    assert choose_reading("users concluded the petition", "USCIS concluded the petition") == (
        "USCIS concluded the petition"
    )
    assert choose_reading("The users, investors and clients", "The users, investors and clients") == (
        "The users, investors and clients"
    )
    assert choose_reading("paid I I $21,888 in wages", "paid [redacted] $21.888 in wages") == (
        "paid I I $21,888 in wages"
    )
    assert choose_reading("ABC company was paid.", "XYZ company was paid.") == "ABC company was paid."


def test_review_flags_do_not_override_mismatched_note_label(tmp_path):
    rec = make_decision(tmp_path)
    text = "In Re: 98765 Date: JAN. 21, 2026\n\nClaim.[^3]\n\n## Notes\n\n[^33]: The printed number differs."
    assert convert.pdf_review_fields(text, rec) == {
        "filename_date": "2026-01-22", "pdf_date": "2026-01-21", "unlinked_footnotes": [33],
    }


def test_reflow_handles_fragments_without_collapsing_headings_or_lists():
    blocks = ["### II. ANALYSIS", "The applicant provided a", "signed letter.",
              "- Wages", "- Benefits", "and other compensation.", "ORDER: Remanded."]
    assert convert.compose_body(blocks) == (
        "### II. ANALYSIS\n\nThe applicant provided a signed letter.\n\n"
        "- Wages\n- Benefits and other compensation.\n\nORDER: Remanded."
    )


def test_reflow_joins_both_ends_of_a_footnote_across_pages():
    notes = []
    convert.append_footnote_chunks(notes, ["[^9]: This is an employment-"])
    convert.append_footnote_chunks(notes, ["based petition under 8 C.F.R. § 204.5."])
    assert notes == ["[^9]: This is an employment-based petition under 8 C.F.R. § 204.5."]


def test_standalone_years_and_body_numbers_are_not_page_numbers():
    for text, y in [("2018", 746), ("2", 431), ("Table 5", 746)]:
        block = convert.PdfTextBlock(text, (309, y, 316, y + 10), 11, 612, 792)
        assert not convert.is_page_number_block(block)


def test_agency_continuation_is_distinct_from_a_sentence_ending_in_us():
    assert convert.merge_cross_page_paragraphs(["The agency is U.S.", "Citizenship and Immigration Services."]) == [
        "The agency is U.S. Citizenship and Immigration Services.", "",
    ]
    assert convert.merge_cross_page_paragraphs(["She works in the U.S.", "The next issue follows."]) == [
        "She works in the U.S.", "The next issue follows.",
    ]
    assert convert.merge_cross_page_paragraphs(["See 429 U.S.", "24, 25 (1976)."]) == [
        "See 429 U.S. 24, 25 (1976).", "",
    ]


def test_headings_and_table_rows_are_distinct():
    assert convert.format_pdf_block_text("Ill. CONCLUSION") == "### III. CONCLUSION"
    assert convert.format_pdf_block_text("11. ANALYSIS") == "### II. ANALYSIS"
    assert convert.format_pdf_block_text("H.8. Training required? No.") == "H.8. Training required? No."
    assert convert.format_pdf_block_text("A. B. $90,000 $32,000") == "A. B. $90,000 $32,000"
    rows = ["| 2024 | $5,000 | None |", "| 2025 | $6,000 | $800 |"]
    assert convert.compose_body(rows).endswith("\n".join(rows))


def test_fallback_markers_do_not_consume_legal_or_numeric_information():
    text = "8 C.F.R. § 103.3 Appeals. See 8 U.S.C. § 1153 and 537 n.2 (AAO 2015). CO2 and $3.5 million."
    assert convert.apply_footnote_refs(text, {"2", "3", "5", "8"}) == text
    assert convert.remove_footnote_refs(text, {"2", "3", "5", "8"}) == text


def test_notes_can_be_repaired_without_losing_the_printed_label():
    new = choose_reading(
        ",....[^1]....::T~h:c::.e...!.P-=.e.tit:!ioner submitted a copy of the market report",
        "! The Petitioner submitted a copy of the market report",
    )
    assert new == "[^1] The Petitioner submitted a copy of the market report"


def test_repair_preserves_formula_and_ordinary_list_figures():
    from pdf_layout import read_line

    # Misleading superscript flags are common on the OCR text next to a box.
    line = {"bbox": (70, 100, 550, 115), "spans": [
        {"origin": (72, 112), "size": 11.7, "text": "The authors received 10, 10, ", "flags": 5},
        {"origin": (290, 112), "size": 11.6, "text": "7, ", "flags": 5},
        {"origin": (306, 112), "size": 11.7, "text": "and 6 citations.", "flags": 5},
    ]}
    assert read_line(line, 0).text == "The authors received 10, 10, 7, and 6 citations."


def test_capped_words_and_damaged_scans_are_not_fused():
    original = "[redacted] will affect the industry on a nation._a_l_o_r_g_l_o_b_a_l_sc_a_l_e__________."
    reread = "[redacted] will affect the industry on a national or global scale."
    assert choose_reading(original, reread) == reread
    assert convert.clean_pdf_prose("An officer offering an official opinion ofthe matter.") == (
        "An officer offering an official opinion of the matter."
    )


def test_verified_notes_require_identical_bytes_and_keep_source_order(tmp_path, monkeypatch):
    import hashlib

    pdf = tmp_path / "case.pdf"
    pdf.write_bytes(b"first source")
    item = {
        "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "page": 2, "notes": {"2": "Id.", "3": "The visible sentence."},
    }
    monkeypatch.setattr(convert, "verified_note_index", lambda: {pdf.name: [item]})
    notes, pages = ["[^1]: First.", "[^3]: OCR error.", "[^4]: Final."], [0, 1, 2]
    convert.apply_verified_notes(pdf, notes, pages)
    assert notes == ["[^1]: First.", "[^2]: Id.", "[^3]: The visible sentence.", "[^4]: Final."]
    assert pages == [0, 1, 1, 2]
    pdf.write_bytes(b"new source with the same filename")
    notes, pages = ["[^3]: Revised content."], [1]
    convert.apply_verified_notes(pdf, notes, pages)
    assert notes == ["[^3]: Revised content."] and pages == [1]


def test_table_across_pages_keeps_header_and_numeric_columns():
    header = "| Year | Wages paid | Difference |\n| --- | --- | --- |"
    first = header + "\n| 2014 | $20,000 | $600 |"
    next_page = "| | | |\n| --- | --- | --- |\n| 2015 | $21,750[^8] | None |"
    pages = convert.merge_cross_page_paragraphs([first, next_page + "\n\nNew paragraph."])
    assert pages == [first + "\n| 2015 | $21,750[^8] | None |", "New paragraph."]
    assert convert.clean_table_amounts("| $1 15,000.00 | $I 0,328.00[^7] |") == (
        "| $115,000.00 | $10,328.00[^7] |"
    )


def test_table_headers_reflow_with_their_own_columns():
    from pdf_layout import financial_rows

    def row(y, *cells):
        return [Line(s, x, y - 12, x + 30, y + 3, y, 12, 0) for x, s in cells]

    lines = financial_rows([
        row(100, (90, "Year"), (140, "Wages paid"), (235, "Difference between")),
        row(114, (232, "wages and payments")),
        row(128, (90, "2025"), (140, "$25,000"), (235, "$1,200")),
        row(142, (90, "2026"), (140, "$29,300"), (235, "None")),
    ])
    assert convert.compose_body([line.text for line in lines]) == (
        "| Year | Wages paid | Difference between wages and payments |\n"
        "| --- | --- | --- |\n"
        "| 2025 | $25,000 | $1,200 |\n"
        "| 2026 | $29,300 | None |"
    )


def test_verified_passages_require_a_unique_match_and_valid_note(tmp_path, monkeypatch):
    import hashlib

    path = tmp_path / "test.pdf"
    path.write_bytes(b"source")
    record = {
        "page": 1, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "changes": [{"before": "research.1", "after": "research.[^1]"}],
    }
    monkeypatch.setattr(convert, "verified_note_index", lambda _: {path.name: [record]})
    pages = ["research.1 research.1"]
    convert.apply_verified_passages(path, pages, {"1"})
    assert pages == ["research.1 research.1"]
    pages = ["research.1"]
    convert.apply_verified_passages(path, pages, set())
    assert pages == ["research.1"]
    convert.apply_verified_passages(path, pages, {"1"})
    assert pages == ["research.[^1]"]


def test_citation_repairs_only_change_numeric_positions():
    assert convert.clean_pdf_prose("8 C.F.R. § 204.S(k)(l) and § 204.5(l)") == (
        "8 C.F.R. § 204.5(k)(1) and § 204.5(l)"
    )
    assert convert.clean_pdf_prose("8 C.F.R. § 103.S(a)(l)(iv)") == "8 C.F.R. § 103.5(a)(1)(iv)"


def test_verified_passages_are_bound_to_source_page_and_matching_text(tmp_path, monkeypatch):
    import hashlib

    pdf = tmp_path / "trial.pdf"
    pdf.write_bytes(b"exact bytes")
    row = {
        "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "page": 2, "changes": [{"before": "wages.7", "after": "wages.[^7]"}],
    }
    monkeypatch.setattr(convert, "verified_note_index", lambda name: {pdf.name: [row]})
    pages = ["wages.7", "wages.7"]
    convert.apply_verified_passages(pdf, pages, {"7"})
    assert pages == ["wages.7", "wages.[^7]"]
    pdf.write_bytes(b"replacement")
    pages = ["wages.7", "wages.7"]
    convert.apply_verified_passages(pdf, pages, {"7"})
    assert pages == ["wages.7", "wages.7"]


def test_note_may_start_one_page_after_its_superscript(monkeypatch):
    def para(text, note=False):
        return convert.PdfTextBlock(text, (75, 600, 533, 634), 10 if note else 12, 612, 792, note)
    raw = [
        [para("A continuing paragraph[^1] and")],
        [para("its final words."), para("[^1] The note on the next page.", True)],
    ]
    monkeypatch.setattr(convert, "extract_pdf_layout_pages", lambda *args: (raw, 2))
    pages, _, notes = convert.pdf_markdown_pages(Path("imaginary.pdf"))
    assert pages == ["A continuing paragraph[^1] and its final words.", ""]
    assert notes == ["[^1]: The note on the next page."]
