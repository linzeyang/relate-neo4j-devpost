"""
test_extract_core.py

Tests for the core C extractor: files, functions, calls, includes.
"""

from __future__ import annotations

from pathlib import Path

from cxray.extract import extract_tree
from cxray.ir import CFunc, Extraction


def test_functions_and_lines(corpus: Path) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)

    sort: CFunc = next(f for f in ex.functions if f.name == "list_sort")

    assert sort.file == "Objects/listobject.c"
    assert sort.line == 41 and sort.end_line >= sort.line
    assert sort.is_static is True


def test_calls_record_caller_and_line(corpus: Path) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)

    callee_names: set[str] = {
        c.callee_name for c in ex.calls if c.caller_key.endswith("::list_sort")
    }

    assert "list_sort_impl" in callee_names


def test_includes_resolved_inside_corpus(corpus: Path) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)

    assert any(i.target == "Include/listobject.h" for i in ex.includes)


def test_modules_top_level_only(corpus: Path) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)

    names: set[str] = {f.file for f in ex.functions}

    assert any(p.startswith("Modules/_stub.c") for p in names)


def test_parse_error_is_recorded_not_raised(corpus: Path) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)

    assert any(p == "Objects/broken.c" for p, _ in ex.parse_errors)
    assert ex.functions != []  # the rest of the corpus still parsed
