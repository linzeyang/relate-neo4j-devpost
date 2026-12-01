"""
test_fetch.py

Tests for the pinned CPython source fetch.
"""

from __future__ import annotations

import hashlib
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest

from cxray.fetch import DEFAULT_TAG, KNOWN_SHA256, Source, fetch_archive, fetch_cpython


@dataclass(frozen=True)
class TinyArchive:
    url: str
    sha256: str


@pytest.fixture
def tiny_tar(tmp_path: Path) -> TinyArchive:
    inner: Path = tmp_path / "payload" / f"Python-{DEFAULT_TAG}" / "Include"
    inner.mkdir(parents=True)
    inner.joinpath("a.h").write_text("/* a */\n", encoding="utf-8")

    archive: Path = tmp_path / "tiny.tgz"

    with tarfile.open(archive, mode="w:gz") as tar:
        tar.add(inner.parent, arcname=f"Python-{DEFAULT_TAG}")

    return TinyArchive(
        url=archive.as_uri(),
        sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
    )


def test_correct_hash_extracts_and_returns_root(
    tmp_path: Path, tiny_tar: TinyArchive
) -> None:
    dest: Path = tmp_path / "out"

    root: Path = fetch_archive(url=tiny_tar.url, sha256=tiny_tar.sha256, dest_dir=dest)
    assert root == dest

    extracted: Path = root / f"Python-{DEFAULT_TAG}" / "Include" / "a.h"
    assert extracted.read_text(encoding="utf-8") == "/* a */\n"


def test_wrong_hash_is_rejected(tmp_path: Path, tiny_tar: TinyArchive) -> None:
    dest: Path = tmp_path / "out"

    with pytest.raises(ValueError, match="checksum"):
        fetch_archive(url=tiny_tar.url, sha256="0" * 64, dest_dir=dest)

    assert not dest.exists()


def test_cache_reuse_skips_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached: Path = tmp_path / DEFAULT_TAG / f"Python-{DEFAULT_TAG}"
    cached.mkdir(parents=True)

    def boom(*args: object, **kwargs: object) -> Path:
        raise AssertionError("fetch_archive must not run when the cache is warm")

    monkeypatch.setattr("cxray.fetch.fetch_archive", boom)

    source: Source = fetch_cpython(cache=tmp_path)

    assert source.root == cached
    assert source.tag == DEFAULT_TAG
    assert source.sha256 == KNOWN_SHA256[DEFAULT_TAG]
