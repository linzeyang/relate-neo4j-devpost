"""
test_extract_types.py
"""

from cxray.extract import extract_tree
from cxray.ir import Extraction


def test_struct_and_typedef_types(corpus) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)
    names: dict[str, str] = {t.name: t.kind for t in ex.types}
    assert names["_listobject"] == "struct" and names["PyListObject"] == "typedef"


def test_object_like_macro(corpus) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)
    m = next(m for m in ex.macros if m.name == "MIN_RUN")
    assert m.params is None and m.file == "Include/listobject.h"


def test_function_like_macro_records_params(corpus) -> None:
    ex: Extraction = extract_tree(corpus_root=corpus)
    m = next(m for m in ex.macros if m.name == "Py_INCREF")
    assert m.params is not None and "op" in m.params
