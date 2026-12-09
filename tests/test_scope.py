"""
test_scope.py
"""

from typing import Any

from cxray.scope import classify


def test_lib_paths_are_out_of_scope() -> None:
    r: dict[str, Any] = classify(question="how does Lib/typing.py work?")

    assert r["status"] == "out_of_scope" and r["reason"] == "path_not_indexed"
    assert r["covered_roots"] and not r.get("answer")


def test_pure_python_module_names_are_out_of_scope() -> None:
    assert (
        classify(question="explain asyncio event loop internals")["status"]
        == "out_of_scope"
    )


def test_c_symbol_question_is_in_scope_candidate() -> None:
    assert (
        classify(question="what does list_sort_impl call?")["status"]
        == "in_scope_candidate"
    )


def test_no_tokens_is_insufficient_signal() -> None:
    assert classify(question="???")["reason"] == "insufficient_signal"


def test_partial_hits_come_from_symbol_search(db) -> None:
    hits: list[dict] = classify(question="where is list_sort used", db=db)[
        "partial_hits"
    ]

    assert hits and all({"name", "file", "line"} <= set(h) for h in hits)
