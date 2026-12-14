# Maintain the EB-2 NIW Case Library

For reading and comparing documents, start with the [collection guide](../README.md). The commands below are for maintaining a local copy. Run them from the project root. The scripts also resolve their default paths relative to the project when launched from another working directory.

## Set up Python

Use Python 3.10 or later. This snapshot was prepared with Python 3.11, PyMuPDF 1.27.2.3, markdownify 1.2.2, and WeasyPrint 69.0. For printing, WeasyPrint uses system fonts and Pango. The supplied print copy uses Liberation Serif and Liberation Sans.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r crawler/requirements.txt
python -m pytest -q
```

The offline tests use the published files and synthetic examples. They do not need the multi-gigabyte source archive.

## Get PDFs for comparison

The [download manifest](manifests/manifest_downloaded_all.jsonl) contains the original URL, relative path, byte count, and SHA-256 hash for each source. To retrieve the case used in the collection guide, run the following command and reopen **Show PDF** in the [library reader](review.html).

```bash
python crawler/restore_pdfs.py 2026/NOV232026_01B5203
```

The restore command also accepts a Markdown path or several filenames. If a filename occurs twice, specify its USCIS folder year. Existing matching files are reused. A different local or downloaded version is left out of the restore so the two extractions remain comparable. The manifests and Markdown are unchanged.

```bash
# Preview just the 2025 folder
python crawler/restore_pdfs.py --year 2025 --list

# Restore the 2025 folder
python crawler/restore_pdfs.py --year 2025

# Restore or verify all 5,330 decisions, about 4.3 GiB
python crawler/restore_pdfs.py --all
```

The case originals go in `pdfs/YYYY/`. The [Dhanasar decision](../pdfs/Matter_of_Dhanasar.pdf) and [policy print copy](../pdfs/USCIS_Policy_Manual_6_F_5.pdf) ship directly in `pdfs/`. Readers without Python can also open **Show PDF → USCIS PDF**, save the file and select it with **Choose PDF**. That comparison lasts for the current tab.

## Update and rebuild

The crawler covers B5 non-precedent decisions from December 28, 2016. It checks yearly listing totals, deduplicates overlapping pages, and checks smaller periods when counts differ. It rechecks old years for late additions. A listing that cannot be reconciled stops the update before the combined manifests are replaced. Use modest download concurrency.

```bash
# Verify the source listings and download missing cases
python crawler/crawl_aao_niw.py --update --workers 2 --delay 0.6

# Optional refresh of the three reference downloads only
python crawler/crawl_aao_niw.py --skip-b5 --force

# Refresh the saved chapter and its print copy
python crawler/policy.py

# Convert, rebuild the viewer and verify the source pages
OMP_THREAD_LIMIT=1 python crawler/pdf_to_markdown.py --workers 16
OMP_THREAD_LIMIT=1 python crawler/build_review.py --workers 12
python crawler/audit_footnotes.py --sources --workers 12 --write
python -m pytest -q
```

The crawler puts source listings, raw policy HTML, and OCR data in the ignored `crawler/data/` directory. The [planned](manifests/manifest_planned_all.jsonl) and [downloaded](manifests/manifest_downloaded_all.jsonl) manifests are distinct. Use `--index-only --skip-fixed` with the crawler to check a plan without downloading case PDFs. The planned manifest is rewritten on that run. Reserve `--force` for intentional replacement of cached downloads.

The converter writes [one index record per reading](../markdown/index.jsonl). Two USCIS HTML downloads cover the same policy chapter. The chapter page contains the Resources tab, while the [full book export](https://www.uscis.gov/book/export/html/68600) provides an independent copy of the guidance and notes. The print tool compares those texts when both downloads are present. It builds a [script-free chapter snapshot](sources/USCIS_Policy_Manual_6_F_5.html) and a PDF directly from the HTML. A copy without the raw downloads can reprint the saved snapshot. Rebuild the viewer after reprinting because fonts and pagination may change.

### Optional scan repair

For the visual pass used in this collection, install the English recognition data before conversion. The SHA-256 of the model used here is `8280aed0782fe27257a68ea10fe7ef324ca0f8d85bd2fd145d1c2b560bcb66ba`.

```bash
mkdir -p crawler/data/tessdata
curl --fail --location https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/eng.traineddata --output crawler/data/tessdata/eng.traineddata
sha256sum crawler/data/tessdata/eng.traineddata
```

The converter automatically uses this directory. You can also specify `--tessdata`. OCR rereads selected damaged lines locally and caches its readings by PDF and model hash. It leaves blocked text concealed. The separate `--ocr-if-empty` fallback uses an installed `ocrmypdf` for files without a usable text layer. Without the recognition data, the layout logic still works but some readings will differ.

### Try a separate output tree

Use separate roots for a sample or a different extraction format. Each conversion run creates an index of just its selected inputs.

```bash
python crawler/crawl_aao_niw.py --out data_smoke --limit 5 --max-pages 2 --workers 1
python crawler/pdf_to_markdown.py --data data_smoke --workers 2
python crawler/pdf_to_markdown.py --pdf-mode raw --page-headings --limit 5 --markdown-root markdown_smoke
```

The default cleaner joins wrapped lines, removes running headers and page numbers, reconstructs lists and tables, and moves definitions under **Notes**. Use `--footnote-placement local` for notes near the citing paragraphs. The PDF options `--page-headings` and `--drop-footnotes` change the reading format. Use the default continuous format for the shared collection and reviewer.

## Footnote audit

The [audit CSV](manifests/footnote_audit.csv) associates each document with its source hash and the first PDF page of each note. Run `python crawler/audit_footnotes.py` to check the published files offline. Add `--sources` to validate the local PDFs and inspect the page images.

The December 2026 check covered 25,242 physical pages across 5,330 B5 decisions and Dhanasar. It compared the Markdown definitions and body references, examined horizontal separators in rendered scans and vector drawings, checked small raised digits and note text, and inspected suspected omissions on page images. The audit script repeats the structural checks and a search for unexpected small labels near printed margins. A line or a digit is a candidate for review. These signals alone cannot establish the number of notes or guarantee word-for-word OCR accuracy.

| Field | Meaning |
| --- | --- |
| `numbered_entries` | Definitions in the Markdown, including placeholders |
| `linked_entries` | Distinct labels referenced in the body |
| `unlinked_labels` | A note is present but its reference position is uncertain |
| `unassigned_entries` | Note text preserved without assigning a conflicting number |
| `fully_redacted_labels` | A redaction occupies the entire note |
| `unavailable_labels` | No readable note text was found in the source |
| `note_at_page` | Label and starting page, with `?` for an unassigned label |
| `source_exceptions` | The specific source limitation, also recorded in the Markdown metadata |

In the exceptions, `redacted` means a visible marker and a hidden note. `redacted_gap` means the blocked area also obscures the number, with its place indicated by surrounding labels or body references. `obscured_label` identifies partially readable notes whose own label is obscured. `unavailable` records a reference without readable source text. `printed_33` and `duplicate_3` retain numbering discrepancies. The [exceptions file](manifests/source_note_exceptions.jsonl) ties these findings to exact PDF versions.

The [verified line boundaries](manifests/verified_note_lines.jsonl), [note readings](manifests/verified_footnotes.jsonl), and [passages](manifests/verified_passages.jsonl) record corrections checked against printed pages. They apply to matching source bytes and locations. A line correction additionally requires an exact unique text match. Review new flags against the PDF. Do not infer concealed names or values.

## Review and share

The [original list of 74 decisions](manifests/extraction_review_2026-12-14.csv) and [692 additions](manifests/b5_additions_2026-12-14.csv) are dated snapshots. The current viewer reads flags from the index. It keeps previous comparison blocks by document hash. The frozen [earlier extraction algorithm](legacy_extract.py) reconstructs **Before** for new PDFs. For policy, **Before** shows the same source text with inline notes. The two references are embedded. Full B5 comparisons use local PDFs when available.

Both text views preserve visible source information, including any identifiers the agency published. Review the original before quoting. The library leaves agency redactions in place.

After reviewing and committing the intended files in a Git checkout, run `python crawler/build_release.py`. It packages the committed file tree in `dist/eb2-niw-case-library.zip` with no Git database, commit comment, hidden editor state, browser feedback, local caches, or case PDF archive. It prints a SHA-256 checksum. Verify the unpacked contents before sharing, especially after adding sources.
