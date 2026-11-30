"""test_engine_contract.py"""

from typing import Any

import relate


def test_unwind_parameter_batch_creates_rows() -> None:
    with relate.connect(database=":memory:") as conn:
        conn.execute(
            query="UNWIND $rows AS row CREATE (:T {k: row.k})",
            params={"rows": [{"k": 1}, {"k": 2}]},
        )
        assert conn.execute(query="MATCH (t:T) RETURN count(t) AS n").single()["n"] == 2


def test_merge_is_idempotent_with_params() -> None:
    q = "MERGE (n:S {k: $k})"
    with relate.connect(database=":memory:") as conn:
        conn.execute(query=q, params={"k": "x"})
        conn.execute(query=q, params={"k": "x"})
        assert conn.execute(query="MATCH (n:S) RETURN count(n) AS n").single()["n"] == 1


def test_shortest_path_returns_a_path() -> None:
    with relate.connect(database=":memory:") as conn:
        conn.execute(
            query="CREATE (a:A {k:'a'})-[:R]->(b:B {k:'b'})-[:R]->(c:C {k:'c'})"
        )
        rows: list[dict[str, Any]] = list(
            conn.execute(
                query="MATCH p = shortestPath((a:A {k:'a'})-[*]->(c:C {k:'c'})) RETURN length(p) AS n"
            )
        )
        assert rows and rows[0]["n"] == 2


def test_transaction_rollback_discards_writes() -> None:
    with relate.connect(database=":memory:") as conn:
        conn.autocommit = False
        conn.execute(query="CREATE (:X)")
        conn.rollback()
        assert conn.execute(query="MATCH (n:X) RETURN count(n) AS n").single()["n"] == 0


def test_index_ddl_is_accepted() -> None:
    with relate.connect(database=":memory:") as conn:
        conn.execute(query="CREATE INDEX t_k FOR (n:T) ON (n.k)")
