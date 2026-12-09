"""
conftest.py
Shared pytest fixtures.
"""

from pathlib import Path

import pytest
import relate
from relate.connection import Connection

from cxray.ingest import ingest_from_corpus

CORPUS: Path = Path(__file__).parent / "fixtures" / "corpus"


@pytest.fixture
def corpus() -> Path:
    """The miniature C corpus used by the extractor tests."""

    return CORPUS


@pytest.fixture(scope="session")
def db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Path to a store built once from the fixture corpus."""

    path: Path = tmp_path_factory.mktemp("cli-store") / "cpython.rl"
    ingest_from_corpus(
        corpus_root=CORPUS, db_path=path, meta={"tag": "test", "version": "3.15.2"}
    )

    return path


@pytest.fixture(scope="session")
def db(tmp_path_factory: pytest.TempPathFactory):
    """A read-only connection to a store built from the fixture corpus."""

    path: Path = tmp_path_factory.mktemp("store") / "cpython.rl"
    ingest_from_corpus(
        corpus_root=CORPUS, db_path=path, meta={"tag": "test", "version": "3.15.2"}
    )

    connection: Connection = relate.connect(database=str(path), read_only=True)

    try:
        yield connection
    finally:
        connection.close()
