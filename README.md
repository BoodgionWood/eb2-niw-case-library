# EB-2 NIW Case Library

Explore how USCIS evaluates national interest waiver (NIW) petitions. Read a decision, compare the evidence with the legal standard, and check the wording against the original source.

[Browse cases by year](markdown/cases/) · [Read Dhanasar](markdown/Matter_of_Dhanasar.md) · [Read the Policy Manual](markdown/USCIS_Policy_Manual_6_F_5.md) · [Open the offline reader](#compare-text-with-the-original)

## Why AAO decisions matter

The Administrative Appeals Office (AAO) reviews appeals of certain U.S. Citizenship and Immigration Services (USCIS) decisions. Its written decisions show what evidence an applicant or petitioner presented, which questions mattered, and how the AAO reached its conclusion. They can help a reader distinguish a dispute about qualifications from one about the proposed work or the evidence supporting it.

This collection brings together **5,330 published B5 decisions**, the *Matter of Dhanasar* precedent, and the relevant USCIS Policy Manual chapter. Each has a readable Markdown file. The B5 collection includes advanced-degree and exceptional-ability cases as well as national interest waiver (NIW) cases.

Most AAO decisions are **non-precedent**. Their reasoning concerns a particular record. A precedent decision carries a different legal weight. USCIS explains the distinction in [AAO Decisions](https://www.uscis.gov/administrative-appeals/aao-decisions). The published appeals are a selected set of cases. An approval rate calculated from them would not describe all petitions.

## Start with the two references

| Reference | Read the text | Check the source |
| --- | --- | --- |
| *Matter of Dhanasar*, 26 I&N Dec. 884 (AAO 2016) | [Markdown](markdown/Matter_of_Dhanasar.md) | [Original DOJ PDF](pdfs/Matter_of_Dhanasar.pdf) · [DOJ publication](https://www.justice.gov/eoir/page/file/920996/dl) |
| USCIS Policy Manual, Volume 6, Part F, Chapter 5 | [Markdown](markdown/USCIS_Policy_Manual_6_F_5.md) | [Local print PDF](pdfs/USCIS_Policy_Manual_6_F_5.pdf) · [USCIS chapter](https://www.uscis.gov/policy-manual/volume-6-part-f-chapter-5) |

### What Dhanasar asks

In December 2016, the AAO set out a three-part framework for deciding whether to waive the job offer and labor certification requirements in the national interest. Section II introduces the framework. Section III shows how the AAO applied it to the petitioner's proposed research and teaching.

1. **The work.** Does the specific proposed endeavor have substantial merit and national importance?
2. **The person.** Is the person well positioned to advance that endeavor?
3. **The balance.** Considering the circumstances, would the United States benefit from waiving the job offer and labor certification requirements?

### How the Policy Manual fits

Chapter 5 covers advanced-degree professionals, exceptional ability, professional athletes, and national interest waivers. **Section D** explains why EB-2 eligibility is a separate question from the waiver. It then discusses the three prongs, STEM work, letters from government entities, and entrepreneurs. [Read Section D on USCIS](https://www.uscis.gov/policy-manual/volume-6-part-f-chapter-5#S-D).

USCIS publishes the chapter as HTML. The 27-page PDF here is a local print of that HTML, including its footnotes and Resources tab. The [saved chapter](crawler/sources/USCIS_Policy_Manual_6_F_5.html) retains the source links. Its page numbers belong to this print layout. Check the live chapter for later policy changes.

## Read the cases

Browse [the cases by year](markdown/cases/) or open [an example from November 23, 2026](markdown/cases/2026/NOV232026_01B5203.md). In that appeal, the record described a hospitality consulting business and later focused on construction and renovation. The AAO explained why the change prevented it from applying the first prong to a consistent proposed endeavor. Reading the analysis before the final order reveals why the appeal was dismissed. [Check the published decision](https://www.uscis.gov/sites/default/files/err/B5%20-%20Members%20of%20the%20Professions%20holding%20Advanced%20Degrees%20or%20Aliens%20of%20Exceptional%20Ability/Decisions_Issued_in_2026/NOV232026_01B5203.pdf).

When comparing cases, start with the petition caption and whether the document decides an appeal or a motion. Record the underlying EB-2 finding, the endeavor, the evidence the AAO discussed, the prongs it actually reached, and the final order. Keep an issue the AAO reserved separate from an adverse finding.

### What a Markdown file contains

A `.md` file is plain text with headings, lists, tables, and footnote links. Open it in a browser on GitHub, a Markdown reader, or a text editor. Each decision is continuous across printed pages. The opening metadata between `---` lines includes the source URL, date, and file hash. For analysis, keep the metadata as a separate record and read the body and notes together.

- A marker such as `[^2]` points to its definition under **Notes**. The [footnote audit](crawler/manifests/footnote_audit.csv) maps labels to physical starting pages. For example, `2@3` means note 2 starts on PDF page 3.
- `[redacted]` marks content concealed in the published source. The text preserves visible information from agency decisions, which may include names and identifiers.
- [The index](markdown/index.jsonl) contains one JSON object per document. Paths start at the project root. Use the complete path or source hash as the identifier. A filename can occur in two USCIS year folders.

### Compare text with the original

Download and unzip the library, then double-click [crawler/review.html](crawler/review.html) in a current browser. A repository's online file preview may show HTML code. The reader opens in **All decisions** with the current text displayed. No server, account, or Python installation is needed.

1. Choose **References** to open Dhanasar or the Policy Manual beside the extracted text. Use the contents list, **Jump to section**, or the footnote menu. Both reference PDFs are embedded.
2. Choose **All decisions** to search by filename, case number, date, or opening words. **Compare** highlights changes between extractions. **After** shows the current reading. **Show PDF** opens a local PDF when available. For a missing case, open **USCIS PDF**, save the original, and use **Choose PDF** to compare it in the same window. The viewer checks the file's hash locally.
3. **Review list** collects 78 decisions with unresolved links, note numbering, or date discrepancies. **Scan** shows the relevant printed area. The original 74-case list is available as a filter.
4. Check boxes to create a shortlist. Select a passage to quote it, add comments, or choose a preferred reading. Reviews stay in browser storage. Use **Export feedback** to save JSON for backup and import, CSV for a spreadsheet, or a short summary for chat.

The 4.3 GB case PDF archive stays separate. The Markdown, reference PDFs, and flagged page scans work offline. To retrieve one case or more for the full local comparison, see the [crawler guide](crawler/README.md).

## Coverage and quality

The December 14, 2026 snapshot covers the [USCIS B5 non-precedent collection](https://www.uscis.gov/administrative-appeals/aao-decisions/aao-non-precedent-decisions) from December 28, 2016. The latest filename date is November 23, 2026. USCIS may publish older decisions later. The index records discrepancies between printed dates and filename dates.

Across 5,331 decision PDFs, the audit records 16,076 numbered entries. Of these, 16,000 have body references and 76 have no confidently located reference. The total includes 10 fully redacted entries and 4 explicit placeholders for unavailable source text. Three more note texts are preserved separately because a printed number conflicts with another note. The Policy Manual has 104 additional notes, all linked. [See the audit method and limitations](crawler/README.md#footnote-audit).

OCR can misread words, figures, and citations. Verify important quotations and legal conclusions against the official sources. This independent collection is for research and does not provide individual legal advice.
