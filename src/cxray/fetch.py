"""
fetch.py

Fetch and checksum-pin the CPython source tree.

The corpus comes from python.org's gzipped source tarball. Its SHA-256 is pinned in
this module — the value python.org publishes for that file — verified after download,
and never discovered at runtime. The extracted tree lives in a cache directory and is
never vendored into the repository.
"""

from __future__ import annotations

import hashlib
import shutil
import tarfile
import tempfile
import urllib.request
from _hashlib import HASH
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TAG = "3.15.2"

ARCHIVE_URL = "https://www.python.org/ftp/python/{tag}/Python-{tag}.tgz"

# SHA-256 of the gzipped source tarball, from
# https://www.python.org/downloads/release/python-3152/
KNOWN_SHA256: dict[str, str] = {
    "3.15.2": "f74e1db0eabd651cd01e4e2a00201bd41866abe74869ab716f9bf33cbbaa0943",
}

DEFAULT_CACHE: Path = Path.home() / ".cache" / "cxray"


@dataclass(frozen=True)
class Source:
    """An extracted CPython tree, identified by its release tag and archive digest."""

    root: Path
    tag: str
    sha256: str


def fetch_archive(url: str, sha256: str, dest_dir: Path) -> Path:
    """Download ``url``, verify its digest, and extract it into ``dest_dir``."""

    with tempfile.TemporaryDirectory() as scratch:
        archive: Path = Path(scratch) / "archive.tgz"

        with (
            urllib.request.urlopen(url, timeout=120) as response,
            archive.open(mode="wb") as handle,
        ):
            shutil.copyfileobj(response, handle)

        digest: str = _sha256(path=archive)

        if digest != sha256:
            raise ValueError(
                f"checksum mismatch for {url}: expected {sha256}, got {digest}"
            )

        dest_dir.mkdir(parents=True, exist_ok=True)

        try:
            with tarfile.open(archive, mode="r:gz") as tar:
                tar.extractall(dest_dir, filter="data")
        except tarfile.TarError:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise

    return dest_dir


def fetch_cpython(tag: str | None = None, cache: Path | None = None) -> Source:
    """Return the extracted CPython ``tag`` tree, downloading it once if needed."""

    tag = tag or DEFAULT_TAG

    if tag not in KNOWN_SHA256:
        raise KeyError(
            f"no pinned checksum for CPython {tag!r}; "
            "add it to KNOWN_SHA256 in cxray/fetch.py"
        )

    digest: str = KNOWN_SHA256[tag]
    base: Path = cache or DEFAULT_CACHE
    root: Path = base / tag / f"Python-{tag}"

    if not root.is_dir():
        fetch_archive(
            url=ARCHIVE_URL.format(tag=tag), sha256=digest, dest_dir=base / tag
        )

        if not root.is_dir():
            raise RuntimeError(f"archive for {tag} did not contain {root.name}/")

    return Source(root=root, tag=tag, sha256=digest)


def _sha256(path: Path) -> str:
    digest: HASH = hashlib.sha256()

    with path.open(mode="rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)

    return digest.hexdigest()
