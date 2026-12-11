"""cli.py"""

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import click
import relate
from relate.connection import Connection
from relate.result_summary import ResultSummary

from cxray import __version__, queries
from cxray.fetch import DEFAULT_TAG, Source, fetch_cpython
from cxray.ingest import IngestStats, ingest_from_corpus
from cxray.scope import classify

DEFAULT_DATABASE = "store/cpython.rl"

EXIT_RUNTIME = 1
EXIT_STORAGE_LOCKED = 5
EXIT_REJECTED = 6


class CliError(Exception):
    """An expected failure that carries its own exit code."""

    def __init__(self, message: str, exit_code: int = EXIT_RUNTIME) -> None:
        super().__init__(message)
        self.exit_code: int = exit_code


def _store_options(func: Any) -> Any:
    func = click.option(
        "--database", default=DEFAULT_DATABASE, show_default=True, help="Store path."
    )(func)

    func = click.option("--json", "as_json", is_flag=True, help="Emit JSON.")(func)

    return func


def _limited(func: Any) -> Any:
    return click.option(
        "--limit", default=25, show_default=True, type=int, help="Maximum rows."
    )(func)


def _open(database: str) -> Connection:
    path = Path(database)

    if not path.exists():
        raise CliError(
            f"store not found: {path}\nbuild it with: cxray ingest --database {path}",
            EXIT_RUNTIME,
        )

    return relate.connect(database=str(path), read_only=True)


def _emit(data: Any) -> None:
    click.echo(message=json.dumps(data, indent=2, default=str))


def _emit_rows(rows: list[dict[str, Any]]) -> None:
    if not rows:
        click.echo(message="no rows")
        return

    _emit(data=rows)


@click.group()
@click.version_option(__version__, prog_name="cxray", message="%(prog)s %(version)s")
def cli() -> None:
    """Query CPython's C core as a graph, with file:line citations"""


@cli.command(name="ask")
@click.argument("symbol")
@_store_options
@_limited
def ask_cmd(symbol: str, database: str, as_json: bool, limit: int) -> None:
    """Classify a symbol and show its implementation."""

    with _open(database) as db:
        result: queries.AskResult = queries.ask(db, symbol, limit=limit)

    if as_json:
        _emit(data=asdict(result))
        return

    click.echo(message=f"{result.kind}: {result.symbol}")

    for location in result.locations:
        click.echo(
            message=f"  {location['name']}  {location['file']}:{location['line']}"
        )

    for entry in result.dispatch:
        click.echo(message=f"  dispatch {entry['table']} -> {entry['type']}")

    if result.callees:
        click.echo(message="callees:")

        for callee in result.callees:
            click.echo(message=f"  {callee['name']}  {callee['file']}:{callee['line']}")

    if result.note:
        click.echo(message=f"note: {result.note}")


@cli.command(name="callers")
@click.argument("symbol")
@click.option("--through-slots", is_flag=True, help="Include dispatch entry points.")
@_store_options
@_limited
def callers_cmd(
    symbol: str, through_slots: bool, database: str, as_json: bool, limit: int
) -> None:
    """Functions that call SYMBOL."""

    with _open(database) as db:
        rows: list[dict[str, int | str]] = queries.callers(
            db, symbol, limit=limit, through_slots=through_slots
        )

    _before: list[dict[str, int | str]] = rows

    if as_json:
        _emit_rows(rows=_before)
        return

    for row in _before:
        click.echo(message=f"{row['name']}  {row['file']}:{row['line']}")


@cli.command(name="callees")
@click.argument("symbol")
@_store_options
@_limited
def callees_cmd(symbol: str, database: str, as_json: bool, limit: int) -> None:
    """Functions that SYMBOL calls."""

    with _open(database) as db:
        rows: list[dict[str, int | str]] = queries.callees(db, symbol, limit=limit)

    if as_json:
        _emit_rows(rows=rows)
        return

    for row in rows:
        click.echo(message=f"{row['name']}  {row['file']}:{row['line']}")


@cli.command(name="path")
@click.argument("source")
@click.argument("dest")
@click.option("--max-hops", default=None, type=int, help="Depth cap.")
@_store_options
def path_cmd(
    source: str, dest: str, max_hops: int | None, database: str, as_json: bool
) -> None:
    """Shortest CALLS path from SOURCE to DEST."""

    with _open(database) as db:
        hops: list[dict[str, int | str]] = queries.path_between(
            db, a=source, b=dest, max_hops=max_hops
        )

    if as_json:
        _emit_rows(rows=hops)
        return

    if not hops:
        click.echo(message=f"no path from {source} to {dest}")
        return

    for hop in hops:
        click.echo(message=f"{hop['from']} -> {hop['to']}  line {hop['line']}")


@cli.command(name="slot")
@click.argument("type_name")
@click.argument("slot")
@_store_options
def slot_cmd(type_name: str, slot: str, database: str, as_json: bool) -> None:
    """The function TYPE_NAME installs in SLOT."""

    with _open(database) as db:
        rows: list[dict[str, int | str]] = queries.slot_impl(db, type_name, slot)

    if as_json:
        _emit_rows(rows=rows)
        return

    for row in rows:
        click.echo(message=f"{row['slot']}: {row['name']}  {row['file']}:{row['line']}")


@cli.command(name="search")
@click.argument("text")
@_store_options
@_limited
def search_cmd(text: str, database: str, as_json: bool, limit: int) -> None:
    """Find symbols by exact, prefix, then substring match."""

    with _open(database) as db:
        rows: list[dict[str, str | int]] = queries.search(db, text, limit=limit)

    if as_json:
        _emit_rows(rows=rows)
        return

    for row in rows:
        click.echo(message=f"{row['kind']} {row['name']}  {row['file']}:{row['line']}")


@cli.command(name="scope")
@click.argument("question")
@click.option(
    "--database", default=DEFAULT_DATABASE, show_default=True, help="Store path."
)
@click.option("--limit", default=5, show_default=True, type=int)
def scope_cmd(question: str, database: str, limit: int) -> None:
    """Decide whether a question is inside the indexed C core."""

    if Path(database).exists():
        with _open(database) as db:
            result: dict[str, Any] = classify(question, db, limit=limit)
    else:
        result: dict[str, Any] = classify(question, limit=limit)

    _emit(data=result)


@cli.command(name="cypher")
@click.argument("statement")
@_store_options
def cypher_cmd(statement: str, database: str, as_json: bool) -> None:
    """Run one read-only Cypher statement."""

    with _open(database) as db:
        summary: ResultSummary = db.classify(statement)

        if summary.query_type != "r":
            raise CliError(
                f"statement is not read-only (query_type={summary.query_type}); "
                "cxray cypher only runs reads",
                EXIT_REJECTED,
            )

        try:
            rows: list[dict[str, Any]] = [
                dict(row) for row in db.execute(query=statement, params={})
            ]
        except relate.Error as exc:
            raise CliError(str(exc), EXIT_REJECTED) from exc

    if as_json:
        _emit_rows(rows=rows)
        return

    for row in rows:
        click.echo(message=json.dumps(row, default=str))


@cli.command(name="stats")
@_store_options
def stats_cmd(database: str, as_json: bool) -> None:
    """Node and relationship counts."""

    with _open(database) as db:
        rows: list[dict[str, int | str]] = queries.graph_stats(db)

    if as_json:
        _emit_rows(rows)
        return

    for row in rows:
        click.echo(message=f"{row['kind']:<4} {row['label']:<16} {row['count']}")


@cli.command(name="ingest")
@click.option("--source", type=click.Path(path_type=Path), default=None)
@click.option("--tag", default=None, help="python.org release tag.")
@click.option("--force", is_flag=True, help="Rebuild an existing store.")
@click.option(
    "--database", default=DEFAULT_DATABASE, show_default=True, help="Store path."
)
def ingest_cmd(
    source: Path | None, tag: str | None, force: bool, database: str
) -> None:
    """Build the store from a source tree or a pinned release."""

    meta: dict[str, str]

    if source is None:
        release: Source = fetch_cpython(tag or DEFAULT_TAG)
        source = release.root
        meta = {"tag": release.tag, "sha256": release.sha256}
    else:
        meta = {"tag": tag or "local"}

    stats: IngestStats = ingest_from_corpus(
        corpus_root=source, db_path=Path(database), meta=meta, force=force
    )

    _emit(
        data={
            "store": database,
            "nodes": stats.nodes,
            "rels": stats.rels,
            "store_bytes": stats.store_bytes,
        }
    )


def main(argv: list[str] | None = None) -> int:
    try:
        cli.main(args=argv, prog_name="cxray", standalone_mode=False)
    except click.exceptions.Exit as exc:
        return exc.exit_code
    except click.exceptions.ClickException as exc:
        exc.show()

        return exc.exit_code
    except CliError as exc:
        click.echo(message=str(exc), err=True)

        return exc.exit_code
    except relate.Error as exc:
        click.echo(message=str(exc), err=True)

        return (
            EXIT_STORAGE_LOCKED
            if str(exc).startswith("storage locked:")
            else EXIT_RUNTIME
        )

    return 0
