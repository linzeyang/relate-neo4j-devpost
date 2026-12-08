"""
test_ingest.py
"""

from pathlib import Path

import pytest
import relate

from cxray.ingest import IngestStats, ingest_from_corpus, verify


def test_fixture_corpus_ingests_and_verifies(corpus: Path, tmp_path: Path) -> None:
    db: Path = tmp_path / "cpython.rl"
    stats: IngestStats = ingest_from_corpus(
        corpus_root=corpus, db_path=db, meta={"tag": "test", "version": "3.15.2"}
    )

    assert stats.nodes["CFunction"] >= 4
    assert stats.rels["CALLS"] >= 1
    assert verify(db_path=db, stats=stats) == []

    with relate.connect(
        database=str(db)
    ) as conn:  # read-only open in the real CLI; writable here
        assert (
            conn.execute(query="MATCH (m:Meta) RETURN m.tag AS t").single()["t"]
            == "test"
        )


def test_existing_store_is_refused_and_force_rebuilds(
    corpus: Path, tmp_path: Path
) -> None:
    db: Path = tmp_path / "cpython.rl"
    first: IngestStats = ingest_from_corpus(
        corpus_root=corpus, db_path=db, meta={"tag": "test"}
    )

    with pytest.raises(FileExistsError):
        ingest_from_corpus(corpus_root=corpus, db_path=db, meta={"tag": "test"})

    rebuilt: IngestStats = ingest_from_corpus(
        corpus_root=corpus, db_path=db, meta={"tag": "test"}, force=True
    )

    assert rebuilt.nodes == first.nodes
    assert rebuilt.rels == first.rels
