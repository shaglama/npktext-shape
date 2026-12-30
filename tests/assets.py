#!/usr/bin/env python3
"""The fonts and test data from elsewhere, below ~/.cache/npktext-shape/assets. tests/assets.lock names each: a SHA-256,
where it comes from, and its folder. Run this script to fetch what is missing. No test uses the network.

A source is an archive, whose own SHA-256 is given, or `git+URL@COMMIT#FOLDER`, where the SHA-256 covers the
files of that folder. `assets.py --hash FOLDER` prints that sum."""

import atexit
from concurrent.futures import ThreadPoolExecutor
import functools
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile

LOCK = Path(__file__).resolve().with_name("assets.lock")
ASSETS = Path.home() / ".cache/npktext-shape/assets"
STAMP = ".sha256"       # what the folder was made from
ONE = threading.Lock()


def lock() -> dict[str, tuple[str, str]]:
    """folder -> SHA-256, source"""
    rows = [line.split() for line in LOCK.read_text().splitlines() if line and line[0] != "#"]
    return {folder: (digest, source) for digest, source, folder in rows}


def folder_hash(folder: Path) -> str:
    total = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.name != STAMP):
        data = path.read_bytes()
        total.update(f"{path.relative_to(folder)} {len(data)}\n".encode() + data)
    return total.hexdigest()


def asset(name: str) -> Path:
    """The folder of an asset, or an exit that says how to get it."""
    folder = ASSETS / name
    stamp = folder / STAMP
    if not stamp.is_file() or stamp.read_text() != lock()[name][0]:
        sys.exit(f"SKIPPED: {name} is not in {ASSETS}: run python3 tests/assets.py")
    return folder


@functools.cache
def clone(url: str, commit: str) -> Path:
    folder = Path(tempfile.mkdtemp(prefix="npktext-shape-assets-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    git = ["git", "-C", folder]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "fetch", "-q", "--depth", "1", url, commit], check=True)
    subprocess.run([*git, "checkout", "-q", "FETCH_HEAD"], check=True)
    shutil.rmtree(folder / ".git")
    return folder


def checkout(url: str, commit: str) -> Path:
    """The files of a repository. Several assets can come from one, which is fetched once."""
    with ONE:
        return clone(url, commit)


def fetch(name: str) -> None:
    digest, source = lock()[name]
    ASSETS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ASSETS) as tmp:
        made = Path(tmp) / "made"
        if source.startswith("git+"):
            url, _, rest = source[4:].rpartition("@")
            commit, _, inside = rest.partition("#")
            shutil.copytree(checkout(url, commit) / inside, made)
            found = folder_hash(made)
        else:
            with urllib.request.urlopen(source, timeout=120) as answer:
                data = answer.read()
            found = hashlib.sha256(data).hexdigest()
            if found == digest:
                made.mkdir()
                if source.endswith(".zip"):
                    zipfile.ZipFile(io.BytesIO(data)).extractall(made)
                elif source.endswith((".tgz", ".tar.gz")):
                    tarfile.open(fileobj=io.BytesIO(data)).extractall(made, filter="data")
                else:
                    (made / urllib.parse.unquote(source.rpartition("/")[2])).write_bytes(data)
        assert found == digest, f"{name}: {source} has SHA-256 {found}, and assets.lock wants {digest}"
        (made / STAMP).write_text(digest)
        shutil.rmtree(ASSETS / name, ignore_errors=True)
        shutil.move(made, ASSETS / name)


def main() -> None:
    if sys.argv[1:2] == ["--hash"]:
        print(folder_hash(Path(sys.argv[2])))
        return
    rows = lock()
    gone = [name for name, (digest, _) in rows.items()
            if not (ASSETS / name / STAMP).is_file() or (ASSETS / name / STAMP).read_text() != digest]
    with ThreadPoolExecutor(6) as jobs:
        list(jobs.map(fetch, gone))
    print(f"assets: {len(gone)} fetched, {len(rows) - len(gone)} were there already")


if __name__ == "__main__":
    main()
