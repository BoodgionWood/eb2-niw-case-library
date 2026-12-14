import datetime as dt
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crawl_aao_niw import (  # noqa: E402
    build_nonprecedent_listing_url,
    discover_b5_uri_id,
    extract_pdf_links_from_html,
    is_b5_pdf_url,
    make_b5_record,
    parse_date_from_filename,
)
from pdf_to_markdown import markdown_output_rel_path  # noqa: E402
from pdf_to_markdown import (  # noqa: E402
    PdfTextBlock,
    append_footnote_chunks,
    apply_footnote_refs,
    extract_footnote_numbers,
    format_footnote_text,
    format_footnote_texts,
    format_pdf_block_text,
    html_markdown_with_local_footnotes,
    insert_footnotes_after_references,
    is_footnote_block,
    merge_cross_page_paragraphs,
    is_page_number_block,
    remove_footnote_refs,
)


def test_parse_date_from_filename():
    assert parse_date_from_filename("JUL302024_01B5203.pdf") == dt.date(2024, 7, 30)
    assert parse_date_from_filename("MAR182026_01B5203.pdf") == dt.date(2026, 3, 18)
    assert parse_date_from_filename("not_a_case.pdf") is None


def test_discover_uri_id():
    html = '''
    <select name="uri_1">
      <option value="All">- Any -</option>
      <option value="9">Immigrant Petition for Alien Worker (Advanced Degree, Exceptional Ability, National Interest Waiver)</option>
    </select>
    '''
    assert discover_b5_uri_id(html) == "9"


def test_extract_and_make_b5_record():
    page_url = "https://www.uscis.gov/administrative-appeals/aao-decisions/aao-non-precedent-decisions?items_per_page=100&uri_1=9"
    pdf = "https://www.uscis.gov/sites/default/files/err/B5%20-%20Members%20of%20the%20Professions%20holding%20Advanced%20Degrees%20or%20Aliens%20of%20Exceptional%20Ability/Decisions_Issued_in_2024/JUL302024_01B5203.pdf"
    html = f'<a href="{pdf}">JUL. 30, 2024</a>'
    links = extract_pdf_links_from_html(html, page_url)
    assert len(links) == 1
    url, text = links[0]
    assert is_b5_pdf_url(url)
    rec = make_b5_record(url, page_url, text, Path("data"))
    assert rec is not None
    assert rec.decision_date == "2024-07-30"
    assert rec.decision_year == 2024
    assert rec.file_name == "JUL302024_01B5203.pdf"
    assert rec.rel_path == "pdfs/2024/JUL302024_01B5203.pdf"


def test_build_listing_url_has_expected_params():
    url = build_nonprecedent_listing_url(page=2, uri_id="9", items_per_page=100)
    assert "items_per_page=100" in url
    assert "page=2" in url
    assert "uri_1=9" in url


def test_markdown_output_path_drops_format_layer():
    assert str(markdown_output_rel_path("pdfs/2024/JUL302024_01B5203.pdf")) == (
        "cases/2024/JUL302024_01B5203.md"
    )
    assert str(markdown_output_rel_path("crawler/data/policy/uscis_policy_manual_vol6_partf_ch5.html")) == (
        "USCIS_Policy_Manual_6_F_5.md"
    )


def test_format_pdf_block_text_unwraps_paragraphs_and_bullets():
    text = "The Petitioner submitted evidence\nthat supports the proposed endeavor.\n"
    assert format_pdf_block_text(text) == "The Petitioner submitted evidence that supports the proposed endeavor."

    bullets = "\u2022\nThe proposed endeavor has merit;\n     \u2022 The individual is well positioned.\n"
    assert format_pdf_block_text(bullets) == (
        "- The proposed endeavor has merit;\n"
        "- The individual is well positioned."
    )


def test_format_footnote_text_uses_markdown_footnotes():
    footnote = "2 The record contains additional evidence\nthat was considered.\n"
    assert format_footnote_text(footnote) == "[^2]: The record contains additional evidence that was considered."

    combined = "3 First note text. 4 Second note text continues\non the next extracted line."
    assert extract_footnote_numbers(combined) == ["3", "4"]
    assert format_footnote_text(combined) == (
        "[^3]: First note text.\n\n"
        "[^4]: Second note text continues on the next extracted line."
    )


def test_footnote_continuation_is_appended_to_previous_note():
    footnotes = []
    append_footnote_chunks(footnotes, format_footnote_texts("1 The first note begins"))
    append_footnote_chunks(
        footnotes,
        format_footnote_texts("_______________________________ and continues on the next page. 2 Another note starts."),
    )
    assert footnotes == [
        "[^1]: The first note begins and continues on the next page.",
        "[^2]: Another note starts.",
    ]


def test_lower_page_numbered_note_is_detected_when_page_font_is_skewed():
    block = PdfTextBlock(
        text="8 Deficiency based on Part 6, Item 15 or Item 16 of the Form I-140.\n"
        "9 Deficiency based on Part 6, Item 17 of the Form I-140.",
        bbox=(72.0, 506.0, 540.0, 548.0),
        font_size=9.3,
        page_width=612.0,
        page_height=792.0,
    )
    assert is_footnote_block(block, body_font_size=9.3)

    table_block = PdfTextBlock(
        text="2012 2013 2014 2015\nGross receipts 401,388 414,488 634,105 836,780",
        bbox=(72.0, 506.0, 540.0, 548.0),
        font_size=9.3,
        page_width=612.0,
        page_height=792.0,
    )
    assert not is_footnote_block(table_block, body_font_size=9.3)


def test_footnotes_are_inserted_after_referencing_paragraphs():
    pages, remaining = insert_footnotes_after_references(
        ["The first paragraph cites law.[^1]\n\nThe second cites the record.[^2]"],
        ["[^1]: Law note.", "[^2]: Record note."],
    )
    assert pages == [
        "The first paragraph cites law.[^1]\n\n"
        "[^1]: Law note.\n\n"
        "The second cites the record.[^2]\n\n"
        "[^2]: Record note."
    ]
    assert remaining == []


def test_unmatched_footnotes_fall_back_to_source_page():
    pages, remaining = insert_footnotes_after_references(
        ["A table row has a damaged marker 1J.\n\nNext paragraph."],
        ["[^13]: Damaged table marker note."],
        [0],
    )
    assert pages == [
        "A table row has a damaged marker 1J.\n\n"
        "Next paragraph.\n\n"
        "[^13]: Damaged table marker note."
    ]
    assert remaining == []


def test_footnote_text_recovers_common_extraction_marker_errors():
    assert format_footnote_text(
        "12 First deficiency. u Second deficiency. 14 Fourth deficiency."
    ) == (
        "[^12]: First deficiency.\n\n"
        "[^13]: Second deficiency.\n\n"
        "[^14]: Fourth deficiency."
    )
    assert format_footnote_text("19 Earlier note. 2° Current assets consist of cash.") == (
        "[^19]: Earlier note.\n\n"
        "[^20]: Current assets consist of cash."
    )
    assert format_footnote_text("23 Prior note. 24 USCIS will consider separately.") == (
        "[^23]: Prior note.\n\n"
        "[^24]: USCIS will consider separately."
    )
    assert format_footnote_text("1 First note. 2 A request starts with an article.") == (
        "[^1]: First note.\n\n"
        "[^2]: A request starts with an article."
    )
    assert format_footnote_text("5 Earlier note. 6 20 C.F.R. § 656.10(d) states:") == (
        "[^5]: Earlier note.\n\n"
        "[^6]: 20 C.F.R. § 656.10(d) states:"
    )


def test_remove_footnote_refs_preserves_markdown_structure():
    text = (
        "### I. LAW\n\n"
        "The point is meritorious2 proposed and important. 3\n\n"
        'The term "governance."4 See generally 6 USCIS Policy Manual, and 8 U.S.C. remains.\n\n'
        "Next paragraph."
    )
    assert remove_footnote_refs(text, {"2", "3"}) == (
        "### I. LAW\n\n"
        "The point is meritorious proposed and important.\n\n"
        'The term "governance."4 See generally 6 USCIS Policy Manual, and 8 U.S.C. remains.\n\n'
        "Next paragraph."
    )
    assert remove_footnote_refs(text, {"2", "3", "4", "8"}) == (
        "### I. LAW\n\n"
        "The point is meritorious proposed and important.\n\n"
        'The term "governance." See generally 6 USCIS Policy Manual, and 8 U.S.C. remains.\n\n'
        "Next paragraph."
    )


def test_apply_footnote_refs_handles_pdf_punctuation_markers():
    text = (
        'same minimum qualifications.”5 Id. Finally, benefit the United States.7 We continue. '
        'the evidence:8 (1) first prong;10 discretion2, grant. End. 3'
    )
    assert apply_footnote_refs(text, {"2", "3", "5", "7", "8", "10"}) == (
        'same minimum qualifications.”[^5] Id. Finally, benefit the United States.[^7] We continue. '
        'the evidence:[^8] (1) first prong;[^10] discretion[^2], grant. End.[^3]'
    )


def test_page_number_block_detection():
    block = PdfTextBlock(
        text="5",
        bbox=(312.0, 742.0, 320.0, 756.0),
        font_size=10.0,
        page_width=612.0,
        page_height=792.0,
    )
    assert is_page_number_block(block)


def test_cross_page_paragraphs_merge_before_footnote_placement():
    pages = merge_cross_page_paragraphs(
        [
            "The paragraph has a reference.[^5] A footnote",
            "to this statement continues the same paragraph.[^6]\n\n### II. NEXT",
        ]
    )
    assert pages == [
        "The paragraph has a reference.[^5] A footnote to this statement continues the same paragraph.[^6]",
        "### II. NEXT",
    ]


def test_policy_manual_html_footnotes_are_placed_locally():
    html = """
    <main>
      <p>The beneficiary<a class="ck-anchor" id="footnotelink-1"></a><a class="ck-anchor" href="#footnote-1"><strong><sup>[1]</sup></strong></a> must qualify.</p>
      <h2>Footnotes</h2>
      <hr/>
      <p><a class="ck-anchor" id="footnote-1"></a><a class="ck-anchor" href="#footnotelink-1">[^ 1]</a> This section uses the term beneficiary.</p>
    </main>
    """
    assert html_markdown_with_local_footnotes(html) == (
        "The beneficiary[^1] must qualify.\n\n"
        "[^1]: This section uses the term beneficiary."
    )
