"""
test_cli.py
"""

import json
from pathlib import Path

import relate

from cxray.cli import main


def test_ask_renders_file_and_line(capsys, db_path: Path) -> None:
    assert main(["ask", "list.sort", "--database", str(db_path)]) == 0

    out = capsys.readouterr().out

    assert "list_sort" in out and "listobject.c:" in out


def test_json_mode_is_parseable(capsys, db_path: Path) -> None:
    main(["ask", "list.sort", "--database", str(db_path), "--json"])

    assert json.loads(capsys.readouterr().out)["kind"] == "method"


def test_scope_exit_zero_and_envelope(capsys) -> None:
    main(["scope", "how does Lib/typing.py work?"])

    assert json.loads(capsys.readouterr().out)["status"] == "out_of_scope"


def test_storage_locked_maps_to_exit_5(monkeypatch, db_path: Path) -> None:
    monkeypatch.setattr(
        "cxray.cli.relate.connect",
        lambda *a, **k: (_ for _ in ()).throw(
            relate.Error("storage locked: store/cpython.rl")
        ),
    )

    assert main(["stats", "--database", str(db_path)]) == 5


def test_missing_store_exits_1_with_hint(capsys, tmp_path: Path) -> None:
    assert main(["stats", "--database", str(tmp_path / "nope.rl")]) == 1
    assert "cxray ingest" in capsys.readouterr().err


def test_cypher_rejects_writes_before_running(capsys, db_path: Path) -> None:
    assert main(["cypher", "CREATE (:Tmp)", "--database", str(db_path)]) == 6
    assert "read-only" in capsys.readouterr().err


def test_cypher_runs_read_statements(capsys, db_path: Path) -> None:
    statement = "MATCH (n:CFunction) RETURN count(n) AS n"

    assert main(["cypher", statement, "--database", str(db_path)]) == 0
    assert "n" in capsys.readouterr().out
