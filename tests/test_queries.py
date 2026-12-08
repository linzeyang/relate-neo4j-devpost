"""
test_queries.py
"""

from cxray.queries import (
    AskResult,
    ask,
    callers,
    graph_stats,
    path_between,
    slot_impl,
)


def test_ask_returns_implementation_and_callees(db) -> None:
    r: AskResult = ask(db, symbol="list.sort")

    assert r.kind == "method"
    assert r.locations[0]["name"] == "list_sort"
    assert {c["name"] for c in r.callees} >= {"list_sort_impl"}


def test_ask_resolves_macro_and_type(db) -> None:
    assert ask(db, symbol="MIN_RUN").kind == "macro"
    assert ask(db, symbol="PyList_Type").kind == "type"


def test_ask_unknown_returns_hint_not_exception(db) -> None:
    r: AskResult = ask(db, symbol="no_such_symbol_xyz")

    assert r.kind == "unknown" and r.note


def test_callers_lists_direct_callers(db) -> None:
    names: set[int | str] = {c["name"] for c in callers(db, symbol="list_sort_impl")}

    assert names == {"list_sort", "PyList_Check"}


def test_path_between_reports_every_hop(db) -> None:
    hops: list[dict[str, int | str]] = path_between(db, a="list_sort", b="binarysort")

    assert hops and hops[0]["from"] != hops[-1]["to"]


def test_slot_query(db) -> None:
    rows: list[dict[str, int | str]] = slot_impl(db, type_name="list", slot="tp_repr")

    assert rows[0]["name"] == "list_repr"


def test_graph_stats_reports_nodes_and_rels(db) -> None:
    counts: dict[tuple[str, str], int] = {
        (str(row["kind"]), str(row["label"])): int(row["count"])
        for row in graph_stats(db)
    }

    assert counts[("node", "CFunction")] >= 4
    assert counts[("rel", "CALLS")] >= 1
