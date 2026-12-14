import hashlib
from dataclasses import replace

import pytest

from crawl_aao_niw import SourceRecord
from restore_pdfs import restore, select


def sample():
    data = b"%PDF-1.7\n" + b"x" * 230 + b"\n%%EOF\n"
    r = SourceRecord(kind="aao_nonprecedent_b5", source_url="https://www.uscis.gov",
                     file_url="https://www.uscis.gov/sample.pdf", file_name="JAN032024_03B5203.pdf",
                     rel_path="pdfs/2024/JAN032024_03B5203.pdf", status="downloaded",
                     sha256=hashlib.sha256(data).hexdigest())
    return data, r


def test_pick_the_right_folder_with_a_duplicate_name():
    _, r = sample()
    later = replace(r, rel_path=r.rel_path.replace("/2024/", "/2025/"))
    with pytest.raises(ValueError, match="2 matches"):
        select([r, later], [r.file_name])
    assert select([r, later], ["markdown/cases/2024/JAN032024_03B5203.md"]) == [r]
    assert select([r, later], ["2025/JAN032024_03B5203"]) == [later]
    assert select([r, later], [r.file_name], 2024) == [r]


def test_restore_validates_bytes_before_installing(tmp_path):
    data, r = sample()

    class Response:
        headers = {"content-type": "application/pdf"}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield data

    class Fetcher:
        def get(self, *args, **kwargs):
            return Response()

    path = tmp_path / r.rel_path
    with pytest.raises(ValueError, match="different version"):
        restore(replace(r, sha256="0" * 64), tmp_path, Fetcher())
    assert not path.exists()
    assert restore(r, tmp_path, Fetcher()) == "restored"
    assert restore(r, tmp_path, None) == "verified"
    assert path.read_bytes() == data
    path.write_bytes(b"other file")
    with pytest.raises(ValueError, match="unchanged"):
        restore(r, tmp_path, None)
    assert path.read_bytes() == b"other file"
    for rel_path in ["../outside.pdf", "pdfs/2026/../../test", "/abc.pdf"]:
        with pytest.raises(ValueError):
            restore(replace(r, rel_path=rel_path), tmp_path, None)
