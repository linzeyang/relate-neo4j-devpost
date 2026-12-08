"""
test_resolve.py
"""

from cxray.ir import CallSite, CFunc, Extraction
from cxray.resolve import resolve


def _func(file: str, name: str, *, is_static: bool = False) -> CFunc:
    return CFunc(
        key=f"{file}::{name}",
        name=name,
        signature="",
        file=file,
        line=1,
        end_line=2,
        is_static=is_static,
    )


def _call(caller_key: str, callee: str) -> CallSite:
    return CallSite(
        caller_key=caller_key,
        callee_name=callee,
        file=caller_key.split("::")[0],
        line=10,
    )


EX_ONE_FILE = Extraction(
    functions=[
        _func("Objects/listobject.c", "list_sort"),
        _func("Objects/listobject.c", "list_sort_impl", is_static=True),
    ],
    calls=[_call("Objects/listobject.c::list_sort", "list_sort_impl")],
)

EX_STATIC_ELSEWHERE = Extraction(
    functions=[
        _func("Objects/listobject.c", "list_sort"),
        _func("Objects/listobject_impl.c", "list_sort_impl", is_static=True),
    ],
    calls=[_call("Objects/listobject.c::list_sort", "list_sort_impl")],
)

EX_TWO_ELF_FILES = Extraction(
    functions=[
        _func("Python/pyhash.c", "elf_hash"),
        _func("Modules/_hashopenssl.c", "elf_hash"),
        _func("Objects/callers.c", "call_elf"),
    ],
    calls=[_call("Objects/callers.c::call_elf", "elf_hash")],
)

EX_MALLOC = Extraction(
    functions=[_func("Objects/listobject.c", "list_sort")],
    calls=[_call("Objects/listobject.c::list_sort", "malloc")],
)


def test_same_file_static_resolves() -> None:
    edges, _ = resolve(extraction=EX_ONE_FILE)  # list_sort -> list_sort_impl, same file

    assert edges[0].dst_key == "Objects/listobject.c::list_sort_impl"
    assert not edges[0].ambiguous


def test_static_calls_do_not_cross_files() -> None:
    edges, ext = resolve(
        extraction=EX_STATIC_ELSEWHERE
    )  # only a static def exists elsewhere

    assert edges == [] and ext[0].name == "list_sort_impl"


def test_ambiguous_calls_are_flagged() -> None:
    edges, _ = resolve(extraction=EX_TWO_ELF_FILES)  # same non-static name in two files

    assert len(edges) == 2 and all(e.ambiguous for e in edges)


def test_unknown_callee_becomes_external() -> None:
    edges, ext = resolve(extraction=EX_MALLOC)

    assert ext[0].name == "malloc" and edges == []
