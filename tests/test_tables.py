"""
test_tables.py
"""

from cxray.tables import CURATED_TYPES, DispatchEntry, extract_dispatch


def test_method_table_entries(corpus) -> None:
    entries, _ = extract_dispatch(corpus_root=corpus)
    sort: DispatchEntry = next(e for e in entries if e.py_name == "sort")

    assert (sort.table, sort.for_type, sort.c_func) == (
        "list_methods",
        "list",
        "list_sort",
    )
    assert sort.index == 0


def test_type_slot_edges(corpus) -> None:
    _, slots = extract_dispatch(corpus_root=corpus)
    pairs: set[tuple[str, str, str]] = {(s.type_name, s.slot, s.c_func) for s in slots}

    assert ("list", "tp_dealloc", "list_dealloc") in pairs
    assert ("list", "tp_repr", "list_repr") in pairs


def test_uncurated_type_gets_no_slots(corpus) -> None:
    _, slots = extract_dispatch(corpus_root=corpus)

    assert all(s.type_name in CURATED_TYPES for s in slots)
