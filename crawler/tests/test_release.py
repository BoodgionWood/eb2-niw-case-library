import pytest

from build_release import is_public


@pytest.mark.parametrize("name", [
    ".git/config", ".env", ".idea/workspace.xml", "dist/eb2-niw-case-library.zip",
    "review.html", "Matter_of_Dhanasar.pdf", "USCIS_Policy_Manual_6_F_5.pdf", "pdfs/other.pdf",
    "markdown/.obsidian/workspace.json", "markdown/cases/2019/.hidden.md",
    "pdfs/2017/a.pdf", "crawler/data/ocr_cache/value.json",
    "crawler/manifests/aao-review-2026-12-14.csv", "crawler/../secrets.py",
    "crawler/.env.txt", "/outside/example.md", "crawler/tests/conftest.pyc",
])
def test_release_excludes_local_files(name):
    assert not is_public(name)


@pytest.mark.parametrize("name", [
    "crawler/review.html", "pdfs/Matter_of_Dhanasar.pdf", "pdfs/USCIS_Policy_Manual_6_F_5.pdf", "markdown/index.jsonl",
    "markdown/cases/2016/DEC292016_01B5203.md", "markdown/USCIS_Policy_Manual_6_F_5.md",
    "crawler/tests/test_review.py", "crawler/manifests/footnote_audit.csv",
])
def test_distribution_contains_maintenance_code_and_reader_files(name):
    assert is_public(name)
