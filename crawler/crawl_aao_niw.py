#!/usr/bin/env python3
"""Download verified B5 decisions and the Dhanasar and Policy Manual references."""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import dataclasses
import datetime as dt
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import requests
from layout import ROOT, WORK, DHANASAR_PDF, PDFS, POLICY_PAGE, POLICY_EXPORT
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:  # optional fallback for sites that block non-browser TLS fingerprints
    from curl_cffi import requests as curl_requests  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    curl_requests = None

BASE_USCIS = "https://www.uscis.gov"
AAO_NONPRECEDENT_URL = (
    "https://www.uscis.gov/administrative-appeals/aao-decisions/"
    "aao-non-precedent-decisions"
)
POLICY_MANUAL_URL = "https://www.uscis.gov/policy-manual/volume-6-part-f-chapter-5"
# Search engines currently expose this Drupal book-export snapshot for the same chapter.
# If it stops working, the ordinary POLICY_MANUAL_URL is still saved.
POLICY_MANUAL_EXPORT_HTML_URL = "https://www.uscis.gov/book/export/html/68600"
DHANASAR_PDF_URL = "https://www.justice.gov/eoir/page/file/920996/dl"

B5_LABEL = "Members of the Professions holding Advanced Degrees or Aliens of Exceptional Ability"
B5_URI_FALLBACK = "18"
POST_DHANASAR_DEFAULT_START = "2016-12-28"

MONTHS = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}

PDF_LINK_RE = re.compile(r"https?://[^\s\"'<>]+?\.pdf(?:\?[^\s\"'<>]*)?", re.I)
B5_FILENAME_RE = re.compile(r"(?P<mon>[A-Z]{3})(?P<day>\d{2})(?P<year>\d{4})_\d{2}B5203\.pdf$", re.I)
YEAR_IN_PATH_RE = re.compile(r"Decisions_Issued_in_(\d{4})", re.I)


@dataclasses.dataclass(frozen=True)
class SourceRecord:
    kind: str
    source_url: str
    file_url: str
    file_name: str
    rel_path: str
    decision_date: Optional[str] = None
    decision_year: Optional[int] = None
    title: Optional[str] = None
    category_code: Optional[str] = None
    sha256: Optional[str] = None
    size_bytes: Optional[int] = None
    content_type: Optional[str] = None
    discovered_from: Optional[str] = None
    status: str = "planned"

    def to_json(self) -> Dict[str, object]:
        return dataclasses.asdict(self)

    def as_plan(self) -> SourceRecord:
        return dataclasses.replace(self, status="planned", sha256=None, size_bytes=None, content_type=None)


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_name(name: str, max_len: int = 180) -> str:
    name = re.sub(r"[\\/:*?\"<>|]+", "_", name)
    name = re.sub(r"\s+", "_", name.strip())
    return name[:max_len].strip("._") or "file"


def parse_date_from_filename(file_name: str) -> Optional[dt.date]:
    m = B5_FILENAME_RE.search(file_name.upper())
    if not m:
        return None
    month = MONTHS.get(m.group("mon").upper())
    if not month:
        return None
    try:
        return dt.date(int(m.group("year")), month, int(m.group("day")))
    except ValueError:
        return None


def parse_year_from_url(url: str) -> Optional[int]:
    m = YEAR_IN_PATH_RE.search(url)
    if m:
        return int(m.group(1))
    d = parse_date_from_filename(Path(urlparse(url).path).name)
    return d.year if d else None


def normalize_url(url: str, base: str = BASE_USCIS) -> str:
    url = urljoin(base, url)
    parsed = urlparse(url)
    # Drop fragments; leave query string in case the PDF endpoint needs it.
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, parsed.query, ""))


def canonical_pdf_url(url: str) -> str:
    """Remove common tracking query parameters while retaining meaningful query strings."""
    parsed = urlparse(url)
    keep_params = []
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        if k.lower().startswith("utm_"):
            continue
        keep_params.append((k, v))
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(keep_params), ""))


def make_requests_session(timeout: int = 60) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/125.0 Safari/537.36 "
                "AAO-NIW-research-crawler/1.0"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf;q=0.8,*/*;q=0.7",
            "Accept-Language": "en-US,en;q=0.9",
            "Connection": "keep-alive",
        }
    )
    retries = Retry(
        total=4,
        connect=4,
        read=4,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET", "HEAD"]),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retries, pool_connections=16, pool_maxsize=16)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


class Fetcher:
    def __init__(self, timeout: int = 60, delay: float = 0.4, use_curl_fallback: bool = True):
        self.session = make_requests_session(timeout=timeout)
        self.timeout = timeout
        self.delay = delay
        self.use_curl_fallback = use_curl_fallback and curl_requests is not None
        self._last_fetch = 0.0

    def _polite_sleep(self) -> None:
        elapsed = time.time() - self._last_fetch
        sleep_for = max(0.0, self.delay - elapsed) + random.uniform(0, min(self.delay, 0.4))
        if sleep_for > 0:
            time.sleep(sleep_for)
        self._last_fetch = time.time()

    def get(self, url: str, stream: bool = False) -> requests.Response:
        self._polite_sleep()
        resp = self.session.get(url, timeout=self.timeout, stream=stream, allow_redirects=True)
        if resp.status_code in (401, 403) and self.use_curl_fallback:
            # Retry with a browser-like TLS fingerprint. This is only for public USCIS pages
            # that occasionally block ordinary Python clients.
            self._polite_sleep()
            c_resp = curl_requests.get(  # type: ignore[union-attr]
                url,
                timeout=self.timeout,
                impersonate="chrome120",
                stream=stream,
                headers={
                    "User-Agent": self.session.headers["User-Agent"],
                    "Accept": self.session.headers["Accept"],
                    "Accept-Language": self.session.headers["Accept-Language"],
                },
            )
            return c_resp  # compatible enough for our usage
        return resp


def read_text_response(fetcher: Fetcher, url: str) -> Tuple[str, str]:
    resp = fetcher.get(url, stream=False)
    resp.raise_for_status()
    # requests guesses encoding badly on some gov pages; let apparent_encoding help.
    if not resp.encoding:
        resp.encoding = getattr(resp, "apparent_encoding", None) or "utf-8"
    return resp.text, resp.headers.get("content-type", "")


def write_jsonl(records: Iterable[SourceRecord], path: Path) -> None:
    ensure_dir(path.parent)
    tmp = path.with_suffix(".jsonl.part")
    with tmp.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec.to_json(), ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def append_jsonl(record: SourceRecord, path: Path) -> None:
    ensure_dir(path.parent)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record.to_json(), ensure_ascii=False, sort_keys=True) + "\n")


def discover_b5_uri_id(html: str) -> Optional[str]:
    """Try to discover the URI/category id for B5 from the page's select options."""
    soup = BeautifulSoup(html, "lxml")
    for opt in soup.find_all("option"):
        text = opt.get_text(" ", strip=True)
        value = opt.get("value")
        if not value:
            continue
        text_l = text.lower()
        if (
            "advanced degree" in text_l
            and "exceptional ability" in text_l
            and ("national interest" in text_l or "203(b)(2" in text_l or "b5" in text_l)
        ):
            return str(value)
    return None


def build_nonprecedent_listing_url(
    page: int, uri_id: str = B5_URI_FALLBACK, items_per_page: int = 100,
    *, year_id: str = "All", month: str = "All",
) -> str:
    params = {
        "items_per_page": str(items_per_page),
        "page": str(page),
        "uri_1": str(uri_id),
        "m": month,
        "y": year_id,
        "text-search-new-container": "",
        "search-btn-new-container": "Search",
    }
    return AAO_NONPRECEDENT_URL + "?" + urlencode(params)


def extract_pdf_links_from_html(html: str, page_url: str) -> List[Tuple[str, str]]:
    """Return a de-duplicated list of (pdf_url, link_text)."""
    soup = BeautifulSoup(html, "lxml")
    found: Dict[str, str] = {}

    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if ".pdf" not in href.lower():
            continue
        url = canonical_pdf_url(normalize_url(href, page_url))
        text = a.get_text(" ", strip=True) or Path(urlparse(url).path).name
        found.setdefault(url, text)

    # Some USCIS pages put URLs in scripts or escaped text.
    for m in PDF_LINK_RE.finditer(html):
        url = canonical_pdf_url(normalize_url(m.group(0), page_url))
        found.setdefault(url, Path(urlparse(url).path).name)

    return sorted(found.items())


def is_b5_pdf_url(url: str) -> bool:
    path = urlparse(url).path
    file_name = Path(path).name.upper()
    path_unquoted = path.replace("%20", " ").replace("%2F", "/")
    return (
        "B5203.PDF" in file_name
        or "/B5 - Members of the Professions" in path_unquoted
        or "/B5%20-%20Members%20of%20the%20Professions" in path
    )


def make_b5_record(pdf_url: str, source_page_url: str, link_text: str, out_root: Path) -> Optional[SourceRecord]:
    if not is_b5_pdf_url(pdf_url):
        return None
    path = urlparse(pdf_url).path
    file_name = safe_name(Path(path).name or "decision.pdf")
    decision_date = parse_date_from_filename(file_name)
    decision_year = parse_year_from_url(pdf_url)
    year_folder = str(decision_year or "unknown_year")
    rel_path = (PDFS / year_folder / file_name).as_posix()
    title = link_text.strip() or file_name
    return SourceRecord(
        kind="aao_nonprecedent_b5",
        source_url=source_page_url,
        file_url=pdf_url,
        file_name=file_name,
        rel_path=rel_path,
        decision_date=decision_date.isoformat() if decision_date else None,
        decision_year=decision_year,
        title=title,
        category_code="B5/I-140/EB-2/NIW",
        discovered_from=source_page_url,
    )


def crawl_b5_index(
    fetcher: Fetcher,
    out_root: Path,
    start_date: dt.date,
    max_pages: int,
    limit: Optional[int],
    items_per_page: int = 100,
    save_listing_html: bool = True,
    uri_id: Optional[str] = None,
) -> List[SourceRecord]:
    """Crawl USCIS B5 listing pages and build a planned download manifest."""
    listing_dir = out_root / WORK / "03_aao_nonprecedent_b5" / "listing_pages"
    if save_listing_html:
        ensure_dir(listing_dir)

    # First fetch page 0 without depending on discovered ID; then try to discover.
    effective_uri_id = uri_id or B5_URI_FALLBACK
    page0_url = build_nonprecedent_listing_url(0, effective_uri_id, items_per_page)
    try:
        page0_html, _ = read_text_response(fetcher, page0_url)
        discovered = discover_b5_uri_id(page0_html)
        if discovered and not uri_id and discovered != effective_uri_id:
            log(f"Discovered B5 uri_1={discovered} from USCIS page; replacing fallback {effective_uri_id}.")
            effective_uri_id = discovered
            page0_url = build_nonprecedent_listing_url(0, effective_uri_id, items_per_page)
            page0_html, _ = read_text_response(fetcher, page0_url)
    except Exception as e:
        raise RuntimeError(
            f"Could not fetch AAO non-precedent listing page. URL={page0_url!r}. "
            f"Original error: {e}"
        ) from e

    seen: Dict[str, SourceRecord] = {}
    consecutive_empty = 0

    for page in range(max_pages):
        page_url = build_nonprecedent_listing_url(page, effective_uri_id, items_per_page)
        if page == 0:
            html = page0_html
        else:
            try:
                html, _ = read_text_response(fetcher, page_url)
            except Exception as e:
                log(f"WARNING: failed to fetch listing page {page}: {e}")
                consecutive_empty += 1
                if consecutive_empty >= 3:
                    break
                continue

        if save_listing_html:
            (listing_dir / f"listing_page_{page:04d}.html").write_text(html, encoding="utf-8")

        raw_links = extract_pdf_links_from_html(html, page_url)
        page_new = 0
        page_b5 = 0
        for pdf_url, text in raw_links:
            rec = make_b5_record(pdf_url, page_url, text, out_root)
            if not rec:
                continue
            page_b5 += 1
            if rec.decision_date:
                try:
                    d = dt.date.fromisoformat(rec.decision_date)
                    if d < start_date:
                        continue
                except ValueError:
                    pass
            # If date could not be parsed, keep it; Codex can inspect later.
            if rec.file_url not in seen:
                seen[rec.file_url] = rec
                page_new += 1
                if limit and len(seen) >= limit:
                    log(f"Reached --limit={limit}; stopping index crawl.")
                    return sorted(seen.values(), key=lambda r: (r.decision_date or "9999", r.file_name))

        log(f"Listing page {page}: {page_b5} B5 PDF links, {page_new} new after start date.")
        if page_b5 == 0 or page_new == 0:
            consecutive_empty += 1
        else:
            consecutive_empty = 0
        # Usually pagination ends with empty/duplicate pages. Three in a row is enough.
        if consecutive_empty >= 3:
            log("Stopping index crawl after 3 consecutive empty/duplicate listing pages.")
            break

    return sorted(seen.values(), key=lambda r: (r.decision_date or "9999", r.file_name))


def crawl_b5_by_year(
    fetcher: Fetcher,
    out_root: Path,
    start_date: dt.date,
    max_pages: int,
    items_per_page: int = 100,
    uri_id: Optional[str] = None,
) -> List[SourceRecord]:
    """Reconcile distinct PDF links with USCIS's totals before updating the corpus.

    USCIS lists by posting order. Adjacent pages sometimes overlap even within
    a year, so retry a short year using smaller, independent month queries.
    The year option values are relative IDs, not the actual years.
    """
    listing_dir = out_root / WORK / "03_aao_nonprecedent_b5" / "listing_pages"
    ensure_dir(listing_dir)
    html, _ = read_text_response(fetcher, build_nonprecedent_listing_url(0, uri_id or B5_URI_FALLBACK))
    category = uri_id or discover_b5_uri_id(html)
    options = BeautifulSoup(html, "lxml").select('select[name="y"] option[value]')
    years = {int(opt.get_text(strip=True)): str(opt["value"]) for opt in options
             if re.fullmatch(r"\d{4}", opt.get_text(strip=True))}
    if not category or not years:
        raise RuntimeError("Could not identify the B5 category and years in the USCIS search form.")
    (listing_dir / "search_form.html").write_text(html, encoding="utf-8")
    pages_read = 0

    def fetch_period(year: int, month: str = "All") -> Tuple[Dict[str, SourceRecord], int]:
        nonlocal pages_read
        records: Dict[str, SourceRecord] = {}
        page = 0
        while True:
            if pages_read >= max_pages:
                raise RuntimeError("Incomplete update. Increase --max-pages to finish the listing scan.")
            url = build_nonprecedent_listing_url(
                page, category, items_per_page, year_id=years[year], month=month,
            )
            html, _ = read_text_response(fetcher, url)
            pages_read += 1
            path = listing_dir / f"listing_{year}_{month}_{page:04d}.html"
            path.write_text(html, encoding="utf-8")
            soup = BeautifulSoup(html, "lxml")
            counter = soup.select_one(".view__item-counter")
            total = re.search(r"\bof\s+([\d,]+)", counter.get_text(" ", strip=True)) if counter else None
            if not total:
                if page == 0 and soup.select_one(".view-empty, .view__empty"):
                    return {}, 0
                raise RuntimeError(f"Missing USCIS result count for {url}")
            expected = int(total.group(1).replace(",", ""))
            for pdf_url, title in extract_pdf_links_from_html(html, url):
                record = make_b5_record(pdf_url, url, title, out_root)
                if record:
                    records.setdefault(pdf_url, record)
            page += 1
            if page * items_per_page >= expected:
                return records, expected

    seen: Dict[str, SourceRecord] = {}
    for year in sorted(years, reverse=True):
        if year < start_date.year:
            break
        records, expected = fetch_period(year)
        if len(records) != expected:
            log(f"{year}: found {len(records)} of {expected} B5 links. Checking monthly listings.")
            for month in range(1, 13):
                monthly, _ = fetch_period(year, str(month))
                records.update(monthly)
                if len(records) == expected:
                    break
        if len(records) != expected:
            raise RuntimeError(f"Incomplete USCIS listing for {year}: {len(records)} distinct links, expected {expected}.")
        log(f"{year}: verified {expected} B5 PDF links.")
        for url, record in records.items():
            if not record.decision_date or record.decision_date >= start_date.isoformat():
                seen[url] = record
    return sorted(seen.values(), key=lambda r: (r.decision_date or "9999", r.file_name, r.rel_path))


def validate_pdf_bytes(data_start: bytes, content_type: str, url: str) -> None:
    if not data_start.startswith(b"%PDF"):
        # Some PDF servers may prepend a UTF-8 BOM or whitespace, so allow a short scan.
        if b"%PDF" not in data_start[:1024]:
            raise ValueError(
                f"Downloaded content from {url} does not look like a PDF. "
                f"content-type={content_type!r}, first_bytes={data_start[:40]!r}"
            )


def validate_pdf_file(path: Path, content_type: str, url: str) -> None:
    with path.open("rb") as source:
        validate_pdf_bytes(source.read(1024), content_type, url)
        source.seek(-min(path.stat().st_size, 4096), os.SEEK_END)
        if b"%%EOF" not in source.read():
            raise ValueError(f"PDF trailer missing, possible truncated download: {url}")


def download_binary(
    fetcher: Fetcher,
    url: str,
    dest: Path,
    force: bool = False,
    min_bytes: int = 200,
) -> Tuple[Path, str, int, str, str]:
    ensure_dir(dest.parent)
    if dest.exists() and dest.stat().st_size >= min_bytes and not force:
        try:
            if dest.suffix.lower() == ".pdf":
                validate_pdf_file(dest, "", url)
        except ValueError as e:
            log(f"Invalid cached file, retrying download: {e}")
        else:
            return dest, sha256_file(dest), dest.stat().st_size, "existing", ""

    tmp = dest.with_suffix(dest.suffix + ".part")
    resp = fetcher.get(url, stream=True)
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    try:
        with tmp.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 128):
                if chunk:
                    f.write(chunk)
        total = tmp.stat().st_size
        if total < min_bytes:
            raise ValueError(f"Downloaded file too small ({total} bytes): {url}")
        if dest.suffix.lower() == ".pdf":
            validate_pdf_file(tmp, content_type, url)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest, sha256_file(dest), total, "downloaded", content_type


def download_text(
    fetcher: Fetcher,
    url: str,
    dest: Path,
    force: bool = False,
) -> Tuple[Path, str, int, str, str]:
    ensure_dir(dest.parent)
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return dest, sha256_file(dest), dest.stat().st_size, "existing", ""
    html, content_type = read_text_response(fetcher, url)
    dest.write_text(html, encoding="utf-8")
    return dest, sha256_file(dest), dest.stat().st_size, "downloaded", content_type


def with_download_result(rec: SourceRecord, root: Path, result: Tuple[Path, str, int, str, str]) -> SourceRecord:
    _, sha, size, status, content_type = result
    return dataclasses.replace(rec, sha256=sha, size_bytes=size, status=status, content_type=content_type)


def download_record(fetcher: Fetcher, root: Path, rec: SourceRecord, force: bool = False) -> SourceRecord:
    dest = root / rec.rel_path
    if dest.suffix.lower() in {".html", ".htm", ".txt"}:
        result = download_text(fetcher, rec.file_url, dest, force=force)
    else:
        result = download_binary(fetcher, rec.file_url, dest, force=force)
    return with_download_result(rec, root, result)


def fixed_source_records(out_root: Path) -> List[SourceRecord]:
    return [
        SourceRecord(
            kind="precedent_dhanasar",
            source_url="https://www.justice.gov/eoir/page/file/920996/dl",
            file_url=DHANASAR_PDF_URL,
            file_name=DHANASAR_PDF.name,
            rel_path=DHANASAR_PDF.as_posix(),
            decision_date="2016-12-27",
            decision_year=2016,
            title="Matter of Dhanasar, 26 I&N Dec. 884 (AAO 2016)",
            category_code="AAO precedent decision / EB-2 NIW",
        ),
        SourceRecord(
            kind="policy_manual_eb2_niw",
            source_url=POLICY_MANUAL_URL,
            file_url=POLICY_MANUAL_URL,
            file_name=POLICY_PAGE,
            rel_path=(WORK / "policy" / POLICY_PAGE).as_posix(),
            title="USCIS Policy Manual, Volume 6, Part F, Chapter 5 - Advanced Degree or Exceptional Ability",
            category_code="USCIS Policy Manual / EB-2 / NIW",
        ),
        SourceRecord(
            kind="policy_manual_eb2_niw_export_html",
            source_url=POLICY_MANUAL_EXPORT_HTML_URL,
            file_url=POLICY_MANUAL_EXPORT_HTML_URL,
            file_name=POLICY_EXPORT,
            rel_path=(WORK / "policy" / POLICY_EXPORT).as_posix(),
            title="USCIS Policy Manual, Volume 6, Part F, Chapter 5 - Drupal book export HTML",
            category_code="USCIS Policy Manual / EB-2 / NIW",
        ),
    ]


def download_many(
    records: Sequence[SourceRecord],
    out_root: Path,
    workers: int,
    force: bool,
    timeout: int,
    delay: float,
) -> List[SourceRecord]:
    ensure_dir(out_root)
    results: List[SourceRecord] = []
    # Reuse the session and its request delay across files on each worker.
    local = threading.local()

    def task(rec: SourceRecord) -> SourceRecord:
        if not hasattr(local, "fetcher"):
            local.fetcher = Fetcher(timeout=timeout, delay=delay)
        try:
            return download_record(local.fetcher, out_root, rec, force=force)
        except Exception as e:
            log(f"ERROR downloading {rec.file_url}: {e}")
            return dataclasses.replace(rec, status=f"error: {type(e).__name__}: {e}")

    if workers <= 1:
        for i, rec in enumerate(records, 1):
            log(f"[{i}/{len(records)}] {rec.file_name}")
            results.append(task(rec))
        return results

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(task, rec): rec for rec in records}
        done = 0
        for fut in cf.as_completed(futures):
            done += 1
            rec = futures[fut]
            try:
                result = fut.result()
            except Exception as e:  # should not happen because task catches
                result = dataclasses.replace(rec, status=f"error: {type(e).__name__}: {e}")
            log(f"[{done}/{len(records)}] {result.status}: {result.file_name}")
            results.append(result)
    return sorted(results, key=lambda r: (r.kind, r.decision_date or "", r.file_name))


def load_existing_manifest(path: Path) -> List[SourceRecord]:
    records = []
    if not path.exists():
        return records
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            d = json.loads(line)
            records.append(SourceRecord(**{k: d.get(k) for k in SourceRecord.__dataclass_fields__.keys()}))
    return records


def merge_b5_records(
    previous: Sequence[SourceRecord], discovered: Sequence[SourceRecord],
) -> List[SourceRecord]:
    """Keep first discovery URLs stable and retain previously archived decisions."""
    by_path = {rec.rel_path: rec for rec in previous if rec.kind == "aao_nonprecedent_b5"}
    for rec in discovered:
        existing = by_path.setdefault(rec.rel_path, rec)
        if existing.file_url != rec.file_url:
            raise ValueError(f"Multiple PDF URLs for {rec.rel_path}. Check the listing before overwriting.")
    return sorted(by_path.values(), key=lambda r: (r.decision_date or "9999", r.file_name, r.rel_path))


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Download NIW-related AAO/USCIS source corpus.")
    p.add_argument("--out", type=Path, default=ROOT, help="Distribution root. Defaults to the repository.")
    p.add_argument("--manifest-out", type=Path, help="Defaults to crawler/manifests under the output root.")
    p.add_argument("--start-date", default=POST_DHANASAR_DEFAULT_START, help="Earliest B5 decision date to include, YYYY-MM-DD. Default: 2016-12-28")
    p.add_argument("--max-pages", type=int, default=500, help="Max AAO listing pages to scan. Default: 500")
    p.add_argument("--items-per-page", type=int, default=100, help="AAO listing page size. Default: 100")
    p.add_argument("--limit", type=int, default=None, help="Limit B5 PDFs for smoke testing. Default: no limit")
    p.add_argument("--workers", type=int, default=3, help="Concurrent PDF downloads. Use 1 for most polite crawling. Default: 3")
    p.add_argument("--delay", type=float, default=0.45, help="Polite delay per session/request in seconds. Default: 0.45")
    p.add_argument("--timeout", type=int, default=90, help="Request timeout in seconds. Default: 90")
    p.add_argument("--force", action="store_true", help="Re-download existing files.")
    p.add_argument("--skip-fixed", action="store_true", help="Skip Dhanasar and Policy Manual fixed downloads.")
    p.add_argument("--skip-b5", action="store_true", help="Skip AAO B5 non-precedent crawl/download.")
    p.add_argument("--index-only", action="store_true", help="Build manifests but do not download B5 PDFs.")
    p.add_argument("--update", action=argparse.BooleanOptionalAction, default=None,
                   help="Verify B5 totals by year and retain archived records. Default for full crawls.")
    p.add_argument("--uri-id", default=None, help="Override USCIS AAO category query parameter uri_1. Default: auto/fallback 18.")
    args = p.parse_args(argv)
    if args.update is None:
        args.update = not args.skip_b5 and args.limit is None
    if args.update and (args.skip_b5 or args.limit):
        p.error("--update verifies a full B5 listing and cannot be combined with --skip-b5 or --limit")

    out_root = Path(args.out).expanduser().resolve()
    manifest_root = (args.manifest_out or out_root / "crawler/manifests").expanduser().resolve()
    ensure_dir(out_root)
    ensure_dir(manifest_root)
    start_date = dt.date.fromisoformat(args.start_date)

    all_planned: List[SourceRecord] = []
    all_downloaded: List[SourceRecord] = []
    previous = (load_existing_manifest(manifest_root / "manifest_downloaded_all.jsonl")
                if args.update or args.skip_b5 else [])
    if args.skip_fixed and args.update:
        all_downloaded.extend(r for r in previous if r.kind != "aao_nonprecedent_b5")
        all_planned.extend(r.as_plan() for r in all_downloaded)

    fetcher = Fetcher(timeout=args.timeout, delay=args.delay, use_curl_fallback=True)

    if not args.skip_fixed:
        fixed = fixed_source_records(out_root)
        log(f"Downloading fixed source set ({len(fixed)} files/pages): Dhanasar + Policy Manual snapshots.")
        fixed_results = []
        for rec in fixed:
            try:
                fixed_results.append(download_record(fetcher, out_root, rec, force=args.force))
            except Exception as e:
                # The export HTML is a nice-to-have fallback; ordinary policy page is primary.
                is_optional_export = rec.kind == "policy_manual_eb2_niw_export_html"
                level = "WARNING optional fixed source failed" if is_optional_export else "WARNING fixed source failed"
                log(f"{level}: {rec.file_url}: {e}")
                status_prefix = "optional_error" if is_optional_export else "error"
                fixed_results.append(dataclasses.replace(rec, status=f"{status_prefix}: {type(e).__name__}: {e}"))
        all_planned.extend(fixed)
        all_downloaded.extend(fixed_results)

    if args.skip_b5:
        # Refreshing just the references must not shrink a full download manifest.
        archived = [r for r in previous if r.kind == "aao_nonprecedent_b5"]
        all_planned.extend(r.as_plan() for r in archived)
        all_downloaded.extend(archived)
    else:
        log(f"Crawling AAO B5 listing pages from {args.start_date} onward.")
        if args.update:
            discovered = crawl_b5_by_year(fetcher, out_root, start_date, args.max_pages, args.items_per_page, args.uri_id)
            b5_records = merge_b5_records(previous, discovered)
            prior_count = sum(r.kind == "aao_nonprecedent_b5" for r in previous)
            log(f"Found {len(b5_records) - prior_count} new B5 records. Retaining {prior_count} archived records.")
            b5_records = [r.as_plan() for r in b5_records]
        else:
            b5_records = crawl_b5_index(
                fetcher=fetcher,
                out_root=out_root,
                start_date=start_date,
                max_pages=args.max_pages,
                limit=args.limit,
                items_per_page=args.items_per_page,
                save_listing_html=True,
                uri_id=args.uri_id,
            )
        log(f"Found {len(b5_records)} unique B5 PDF records after filtering by start date.")
        all_planned.extend(b5_records)
        b5_manifest_path = out_root / WORK / "03_aao_nonprecedent_b5" / "manifest_planned.jsonl"
        write_jsonl(b5_records, b5_manifest_path)
        if args.index_only:
            all_downloaded.extend([dataclasses.replace(r, status="planned_index_only") for r in b5_records])
        else:
            b5_results = download_many(
                b5_records,
                out_root,
                workers=args.workers,
                force=args.force,
                timeout=args.timeout,
                delay=args.delay,
            )
            all_downloaded.extend(b5_results)

    write_jsonl(all_planned, manifest_root / "manifest_planned_all.jsonl")
    if not args.index_only:
        # Preserve original content type and download status on cache hits.
        prior_by_path = {r.rel_path: r for r in previous}
        for i, rec in enumerate(all_downloaded):
            old = prior_by_path.get(rec.rel_path)
            if rec.status == "existing" and old and old.sha256 == rec.sha256 and old.file_url == rec.file_url:
                all_downloaded[i] = old
        if not args.skip_b5:
            write_jsonl((r for r in all_downloaded if r.kind == "aao_nonprecedent_b5"),
                        out_root / WORK / "03_aao_nonprecedent_b5" / "manifest_downloaded.jsonl")
        write_jsonl(all_downloaded, manifest_root / "manifest_downloaded_all.jsonl")

    ok = [r for r in all_downloaded if r.status in {"downloaded", "existing", "planned_index_only"}]
    err = [r for r in all_downloaded if r.status.startswith("error")]
    log(f"Done. OK/planned: {len(ok)}. Errors: {len(err)}.")
    log(f"Output root: {out_root}")
    log(f"Manifest root: {manifest_root}")
    return 0 if not err else 2


if __name__ == "__main__":
    raise SystemExit(main())
