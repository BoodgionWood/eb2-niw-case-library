import datetime as dt
from dataclasses import replace
from urllib.parse import parse_qs, urlparse

import pytest

import crawl_aao_niw as crawl


def listing(total, *names):
    links = "".join(f'<a href="/{name}.pdf">{name}</a>' for name in names)
    return f'<div class="view__item-counter"><span>1 - 2</span> of {total} total rows</div>{links}'


def test_yearly_update_recovers_overlapping_results_and_uses_year_option(monkeypatch, tmp_path):
    form = """
        <select name="uri_1"><option value="18">Advanced Degree, Exceptional Ability, National Interest Waiver</option></select>
        <select name="y"><option value="3">2024</option><option value="4">2023</option></select>
    """
    jan, feb, late = "JAN112024_01B5203", "FEB012024_02B5203", "JAN262024_01B5203"
    queries = []

    def fetch(_fetcher, url):
        query = parse_qs(urlparse(url).query)
        if query["y"] == ["All"]:
            return form, ""
        assert query["uri_1"] == ["18"]
        assert query["y"] == ["3"]
        queries.append((query["m"][0], query["page"][0]))
        return {
            ("All", "0"): listing(3, jan, feb),
            ("All", "1"): listing(3, feb),
            ("1", "0"): listing(2, jan, late),
        }[queries[-1]], ""

    monkeypatch.setattr(crawl, "read_text_response", fetch)
    records = crawl.crawl_b5_by_year(None, tmp_path, dt.date(2024, 1, 20), 10, items_per_page=2)
    assert [r.file_name for r in records] == [late + ".pdf", feb + ".pdf"]
    assert queries == [("All", "0"), ("All", "1"), ("1", "0")]
    assert "m=1&y=3" in records[0].source_url


def test_failed_verification_leaves_previous_manifests_untouched(tmp_path, monkeypatch):
    def fetch(_fetcher, url):
        if "y=All" in url:
            return '<select name="y"><option value="1">2026</option></select>', ""
        return listing(2, "FEB112026_01B5203"), ""

    monkeypatch.setattr(crawl, "read_text_response", fetch)
    previous = crawl.fixed_source_records(tmp_path)[0]
    path = tmp_path / "manifest_downloaded_all.jsonl"
    crawl.write_jsonl([previous], path)
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match="Incomplete USCIS listing"):
        crawl.main(["--out", str(tmp_path), "--manifest-out", str(tmp_path), "--update",
                    "--uri-id", "18", "--skip-fixed"])
    assert path.read_bytes() == before
    assert not (tmp_path / "manifest_planned_all.jsonl").exists()


def test_merge_keeps_first_discovery_and_distinct_year_paths(tmp_path):
    first = crawl.make_b5_record("https://www.uscis.gov/Decisions_Issued_in_2021/JUN082021_01B5203.pdf",
                                 "listing1", "first", tmp_path)
    second = crawl.make_b5_record("https://www.uscis.gov/Decisions_Issued_in_2022/JUN082021_01B5203.pdf",
                                  "listing2", "second", tmp_path)
    again = replace(first, source_url="later")
    assert crawl.merge_b5_records([first], [second, again]) == [first, second]
    assert crawl.merge_b5_records([first, second], []) == [first, second]


def test_update_index_only_preserves_download_history_and_fixed_records(tmp_path, monkeypatch):
    existing = crawl.fixed_source_records(tmp_path)[0]
    path = tmp_path / "manifest_downloaded_all.jsonl"
    crawl.write_jsonl([existing], path)
    before = path.read_bytes()
    record = crawl.make_b5_record("https://www.uscis.gov/MAR192026_01B5203.pdf", "page", "new", tmp_path)
    monkeypatch.setattr(crawl, "crawl_b5_by_year", lambda *args: [record])
    result = crawl.main(["--out", str(tmp_path), "--manifest-out", str(tmp_path),
                         "--update", "--index-only", "--skip-fixed"])
    assert result == 0
    assert path.read_bytes() == before
    plan = crawl.load_existing_manifest(tmp_path / "manifest_planned_all.jsonl")
    assert [r.kind for r in plan] == ["precedent_dhanasar", "aao_nonprecedent_b5"]
    assert plan[1] == record


def test_incomplete_pdf_never_replaces_a_good_copy(tmp_path):
    class Response:
        headers = {"content-type": "application/pdf"}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"%PDF-1.7\n" + b"x" * 256

    class Fetcher:
        def get(self, *args, **kwargs):
            return Response()

    dest = tmp_path / "case.pdf"
    original = b"%PDF-1.7\n" + b"o" * 256 + b"\n%%EOF\n"
    dest.write_bytes(original)
    with pytest.raises(ValueError, match="PDF trailer"):
        crawl.download_binary(Fetcher(), "https://www.uscis.gov/case.pdf", dest, force=True)
    assert dest.read_bytes() == original
    assert not dest.with_suffix(".pdf.part").exists()
    assert crawl.download_binary(Fetcher(), "url", dest)[3] == "existing"


def test_reference_only_refresh_preserves_the_decision_archive(tmp_path, monkeypatch):
    root = tmp_path / "collection"
    path = root / "crawler/manifests/manifest_downloaded_all.jsonl"
    case = crawl.make_b5_record("https://www.uscis.gov/JAN152024_01B5203.pdf", "listing", "example", root)
    stored = replace(case, status="downloaded", sha256="a" * 64)
    crawl.write_jsonl([stored], path)
    monkeypatch.setattr(crawl, "download_record", lambda f, d, rec, force: replace(rec, status="downloaded"))
    assert crawl.main(["--out", str(root), "--skip-b5", "--force"]) == 0
    rows = crawl.load_existing_manifest(path)
    assert rows[-1] == stored
    assert [r.rel_path for r in rows[:-1]] == [r.rel_path for r in crawl.fixed_source_records(root)]
