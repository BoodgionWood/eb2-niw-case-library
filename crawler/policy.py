"""Prepare the chapter and its print copy from USCIS HTML, independently of Markdown."""
from __future__ import annotations

import hashlib
import argparse
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment

from layout import ROOT, WORK, POLICY_PDF, POLICY_PAGE, POLICY_EXPORT, POLICY_SNAPSHOT

URL = "https://www.uscis.gov/policy-manual/volume-6-part-f-chapter-5"
TITLE = "Advanced Degree or Exceptional Ability"
CAPTION = "USCIS Policy Manual · Volume 6, Part F, Chapter 5"
BLOCKS = ("#guidance p, #guidance h2, #guidance h3, #guidance table, #guidance li, "
          "#resources p, #resources h2, #resources h3")
TAGS = set("div h2 h3 h4 p span a strong em sup sub u ul li ol table thead tbody th tr td br hr blockquote".split())


def chapter(html: str, *, export: bool = False) -> BeautifulSoup:
    """Keep the chapter and its resources. Discard site scripts, forms and tracking markup."""
    page = BeautifulSoup(html, "lxml")
    if export:
        item = next((n for n in page.select("article.book-node-depth-4")
                     if n.find("h1") and TITLE in n.h1.get_text()), None)
        if not item:
            raise ValueError("Could not locate the policy chapter in the book export")
        item.h1.decompose()
        body = item
    else:
        body = page.select_one("article.node--type-book .field--name-body")
    if not body or not body.find(id="S-D"):
        raise ValueError("Expected Volume 6, Part F, Chapter 5 with Section D")
    resources = None if export else page.select_one("div#resources")
    if resources:
        for subhead in resources.select(".pm-resource__header"):
            subhead.name = "h3"
    soup = BeautifulSoup(str(body) + (str(resources) if resources else ""), "lxml")
    for node in soup.select("script,style,iframe,object,svg,form,button,nav"):
        node.decompose()
    for comment in soup.find_all(string=lambda s: isinstance(s, Comment)):
        comment.extract()
    for tag in soup.body.find_all(True):
        if tag.name not in TAGS:
            tag.unwrap()
            continue
        keep = {}
        if tag.get("id"):
            keep["id"] = tag["id"]
        if tag.get("href"):
            target = tag["href"].strip()
            if not target.startswith("#"):
                target = urljoin(URL, target)
                if urlsplit(target).scheme not in ("https", "http"):
                    raise ValueError("Unexpected chapter link")
            keep["href"] = target
        for key in ("colspan", "rowspan"):
            if key in tag.attrs:
                keep[key] = tag[key]
        tag.attrs = keep
    for heading in soup.select("h2,h3"):
        if not heading.get_text(strip=True):
            heading.decompose()
    for hr in soup.select("hr"):
        hr.decompose()
    if not export:
        soup.body.div["id"] = "guidance"
    refs = [link["href"][10:] for link in soup.select('a[href^="#footnote-"]')]
    definitions = [link["id"][9:] for link in soup.select('a[id^="footnote-"]')]
    if not definitions or sorted(set(refs)) != sorted(definitions):
        raise ValueError("Missing or duplicate policy note anchors")
    return soup


def words(node):
    return " ".join(node.stripped_strings).split()


def check_export(primary, book):
    """USCIS's full-book export omits the chapter's Resources tab."""
    if words(primary.find(id="guidance")) != words(book.body):
        raise ValueError("The HTML chapter and full-book export differ. Check the publication versions.")


def snapshot(soup, digest: str) -> str:
    """Create a standalone, script-free copy with a traceable source hash."""
    content = soup.body.decode_contents()
    return f'''<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="source-sha256" content="{digest}">
<title>{TITLE} | USCIS Policy Manual, 6 USCIS-PM F.5</title>
<link rel="canonical" href="{URL}">
<style>
body {{ max-width: 48rem; margin: 3rem auto; padding: 0 1.5rem; font: 18px/1.55 Georgia, serif; color: #15263b; }}
header, h1, h2, h3 {{ font-family: system-ui, sans-serif; }}
header {{ font-size: .9rem; color: #405570; }}
h1 {{ font-size: 2rem; }}
h2 {{ font-size: 1.45rem; margin-top: 2rem; }}
h3 {{ font-size: 1.12rem; }}
a {{ color: #164e86; overflow-wrap: anywhere; }}
table {{ border-collapse: collapse; }}
td, th {{ padding: .45rem; border: 1px solid #c7d4e3; }}
:target {{ background: #fff3c7; }}
</style></head>
<body>
<header>{CAPTION}<br>Local copy of the <a href="{URL}">USCIS chapter</a> and Resources tab.</header>
<h1>{TITLE}</h1>
{content}
</body></html>
'''


def print_chapter(source: str, path: Path) -> None:
    """Typeset the source HTML. No Markdown or browser profile is involved."""
    from weasyprint import HTML, CSS
    soup = BeautifulSoup(source, "lxml")
    soup.style.decompose()
    for num, tag in enumerate(soup.select(BLOCKS), 1):
        if tag.find("a", id=re.compile(r"^footnote-\d+$")):
            tag["class"] = "note"
        if tag.name == "h2" and tag.get_text(strip=True) == "Footnotes":
            tag["id"] = "notes"
        if not tag.get("id"):
            tag["id"] = f"block-{num}"
    # Keep the original visible note numbers as clickable links, without the caret used by the website.
    for link in soup.select('a[href^="#footnotelink-"]'):
        link.string = "[" + link["href"].split("-")[-1] + "]"
    css = CSS(filename=str(Path(__file__).with_name("policy_print.css")))
    result = HTML(string=str(soup)).write_pdf(stylesheets=[css])
    path.parent.mkdir(parents=True, exist_ok=True)
    dest = path.with_suffix(".pdf.part")
    dest.write_bytes(result)
    dest.replace(path)


def plain_markdown(text: str) -> str:
    """Keep reference numbers visible while rendering Markdown for source checks."""
    from markdown_it import MarkdownIt
    text = re.sub(r"\[\^(\d+)\]", r" [\1] ", text)
    fragment = MarkdownIt().enable("table").render(text)
    return BeautifulSoup(fragment, "lxml").get_text(" ")


def page_origins(snapshot, pdf, payload):
    """Match the rendered Markdown to named destinations in the independent HTML print."""
    import fitz
    import unicodedata

    def clean(text):
        return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).casefold())

    with fitz.open(pdf) as doc:
        names = doc.resolve_names()
        payload["dims"] = [[round(p.rect.width), round(p.rect.height)] for p in doc]
    candidates = []
    for i, tag in enumerate(snapshot.select(BLOCKS), 1):
        anchor = tag.get("id", f"block-{i}")
        if tag.name == "h2" and tag.get_text(strip=True) == "Footnotes":
            anchor = "notes"
        if anchor not in names:
            raise ValueError(f"Missing print destination {anchor}")
        candidates.append((clean(tag.get_text(" ")), anchor))
    payload["page"], payload["y"] = {}, {}
    for side in ("a", "b"):
        pages, tops = [], []
        pos = 0
        for block in payload[side]:
            marker = re.match(r"^\[\^(\d+)\]:", block)
            if marker:
                target = "footnote-" + marker[1]
            elif block == "## Notes":
                target = "notes"
            else:
                value = clean(plain_markdown(block))
                matches = [(j,k) for j,(t,k) in enumerate(candidates) if t and j >= pos and
                           (t == value or (block.startswith("- ") and value.startswith(t)))]
                if not matches:
                    raise ValueError(f"Could not locate a chapter passage in the print copy: {block[:75]}")
                idx, target = matches[0]
                pos = idx + 1
            dest = names[target]
            page = dest["page"]
            pages.append(page + 1)
            tops.append(round(payload["dims"][page][1] - dest["to"][1]))
        payload["page"][side], payload["y"][side] = pages, tops


def prepare(root: Path = ROOT) -> None:
    folder = root / WORK / "policy"
    dest = root / POLICY_SNAPSHOT
    if not (folder / POLICY_PAGE).is_file() and dest.is_file():
        print_chapter(dest.read_text(encoding="utf-8"), root / POLICY_PDF)
        print("Printed the saved HTML chapter.")
        return
    raw = (folder / POLICY_PAGE).read_bytes()
    primary = chapter(raw.decode("utf-8"))
    if (folder / POLICY_EXPORT).is_file():
        book = chapter((folder / POLICY_EXPORT).read_text(encoding="utf-8"), export=True)
        check_export(primary, book)
    cleaned = snapshot(primary, hashlib.sha256(raw).hexdigest())
    dest.parent.mkdir(parents=True, exist_ok=True)
    print_chapter(cleaned, root / POLICY_PDF)
    dest.write_text(cleaned, encoding="utf-8")
    print(f"Printed {len(primary.select('a[id^=footnote-]'))} notes from the USCIS chapter.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="Distribution root")
    prepare(parser.parse_args().root)
