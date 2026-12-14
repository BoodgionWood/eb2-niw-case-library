#!/usr/bin/env python3
"""Build a history-free ZIP from the committed public files."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path, PurePosixPath
import subprocess
import zipfile

from layout import DHANASAR_NAME, DHANASAR_PDF, LIBRARY_SLUG, POLICY_NAME, POLICY_PDF, REVIEW, ROOT

REQUIRED = {"README.md", REVIEW.relative_to(ROOT).as_posix(), DHANASAR_PDF.as_posix(), POLICY_PDF.as_posix(),
            ".gitignore", ".gitattributes"}
TOOL_TYPES = {
    "": {".py", ".css", ".md", ".ini", ".txt"},
    "tests": {".py"},
    "manifests": {".jsonl", ".csv"},
    "sources": {".html"},
    "review_app": {".html", ".css", ".js"},
}


def is_public(name: str) -> bool:
    """Allow only collection outputs, documentation and maintained tool files."""
    if name in REQUIRED:
        return True
    p = PurePosixPath(name)
    if (p.is_absolute() or "\\" in name or any(part.startswith(".") for part in p.parts)
            or p.name.startswith("aao-review-")):
        return False
    if p.parts[:2] == ("markdown", "cases"):
        return len(p.parts) == 4 and p.parts[2].isdigit() and p.suffix == ".md"
    if p.parent == PurePosixPath("markdown"):
        return p.name in {"index.jsonl", DHANASAR_NAME + ".md", POLICY_NAME + ".md"}
    if not p.parts or p.parts[0] != "crawler":
        return False
    subdir = "/".join(p.parts[1:-1])
    return p.suffix in TOOL_TYPES.get(subdir, set())


def tracked_files():
    # Read tree contents directly. Git archive on a commit can put its commit
    # ID in the ZIP comment. Omit history, author metadata and local extras.
    top = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=ROOT, text=True)
    if Path(top.strip()).resolve() != ROOT:
        raise ValueError("Run this command from a checkout of the collection.")
    tree = subprocess.check_output(["git", "ls-tree", "-rz", "HEAD"], cwd=ROOT)
    files = []
    for record in tree.split(b"\0"):
        if not record:
            continue
        info, raw_name = record.split(b"\t", 1)
        mode, kind, oid = info.split()
        name = raw_name.decode("utf-8")
        if mode not in (b"100644", b"100755") or kind != b"blob" or not is_public(name):
            raise ValueError(f"Unexpected tracked file, review before including it: {name}")
        files.append((oid, name))
    if not REQUIRED.issubset({name for _, name in files}):
        raise ValueError("Missing a reference PDF or a required project file.")
    with subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as git:
        for oid, name in files:
            git.stdin.write(oid + b"\n")
            git.stdin.flush()
            found, kind, size = git.stdout.readline().split()
            if found != oid or kind != b"blob":
                raise ValueError(f"Unexpected object for {name}")
            data = git.stdout.read(int(size))
            if len(data) != int(size) or git.stdout.read(1) != b"\n":
                raise ValueError(f"Incomplete read for {name}")
            yield name, data
        git.stdin.close()
        if git.wait():
            raise RuntimeError("Could not read committed files")


def build(dest):
    dest.parent.mkdir(exist_ok=True, parents=True)
    temp = dest.with_suffix(".zip.part")
    try:
        with zipfile.ZipFile(temp, "w") as out:
            for name, data in tracked_files():
                # ZipInfo defaults to a fixed date and carries no owner, host or source path.
                entry = zipfile.ZipInfo(f"{LIBRARY_SLUG}/{name}")
                entry.external_attr = 0o100644 << 16
                out.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(temp) as archive:
            if archive.comment or archive.testzip():
                raise ValueError("Archive validation failed")
            count = len(archive.infolist())
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    digest = hashlib.sha256(dest.read_bytes()).hexdigest()
    print(f"Packed {count:,} committed files into {dest.name} ({dest.stat().st_size/1048576:.1f} MiB)")
    print(f"SHA-256  {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist" / f"{LIBRARY_SLUG}.zip")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".zip":
        parser.error("--out must be a ZIP filename")
    build(args.out)
