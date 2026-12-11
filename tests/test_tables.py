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


def test_positional_type_object_and_sentinel(tmp_path) -> None:
    """CPython 3.15 writes type objects positionally and ends tables with a sentinel."""

    values: list[str] = ["0"] * 27
    values[0] = '"list"'
    values[3] = "demo_dealloc"
    values[26] = "demo_methods"

    source: str = (
        "static PyMethodDef demo_methods[] = {\n"
        '    {"run", demo_run, METH_NOARGS, "doc"},\n'
        "    {NULL, NULL}\n"
        "};\n"
        "PyTypeObject PyList_Type = {\n"
        "    PyVarObject_HEAD_INIT(&PyType_Type, 0)\n"
        "    " + ",\n    ".join(values) + ",\n"
        "};\n"
    )
    objects = tmp_path / "Objects"
    objects.mkdir()
    (objects / "positional.c").write_text(source)

    entries, slots = extract_dispatch(corpus_root=tmp_path)
    pairs: set[tuple[str, str, str]] = {(s.type_name, s.slot, s.c_func) for s in slots}

    assert ("list", "tp_dealloc", "demo_dealloc") in pairs
    assert [(e.py_name, e.for_type, e.c_func) for e in entries] == [
        ("run", "list", "demo_run")
    ]
