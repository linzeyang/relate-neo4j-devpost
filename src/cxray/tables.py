"""
tables.py
Resolve PyMethodDef tables and curated PyTypeObject slot implementations.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import tree_sitter

from cxray.extract import LANGUAGE, iter_sources

CURATED_TYPES: dict[str, str] = {
    "list": "PyList_Type",
    "dict": "PyDict_Type",
    "str": "PyUnicode_Type",
    "int": "PyLong_Type",
}

CURATED_TYPE_NAMES: dict[str, str] = {
    c_name: py_name for py_name, c_name in CURATED_TYPES.items()
}

SKIPPED_SLOTS: frozenset[str] = frozenset(
    {"tp_name", "tp_methods", "tp_base", "tp_basicsize"}
)

# Field order of ``struct _typeobject`` in CPython 3.15
# (``Include/cpython/object.h``), used when a type object is initialised
# positionally: ``PyList_Type`` writes ``"list", sizeof(...), ...`` with only
# ``/* tp_name */`` comments, so the slot names come from this order.
SLOT_ORDER: tuple[str, ...] = (
    "name",
    "basicsize",
    "itemsize",
    "dealloc",
    "vectorcall_offset",
    "getattr",
    "setattr",
    "as_async",
    "repr",
    "as_number",
    "as_sequence",
    "as_mapping",
    "hash",
    "call",
    "str",
    "getattro",
    "setattro",
    "as_buffer",
    "flags",
    "doc",
    "traverse",
    "clear",
    "richcompare",
    "weaklistoffset",
    "iter",
    "iternext",
    "methods",
    "members",
    "getset",
    "base",
    "dict",
    "descr_get",
    "descr_set",
    "dictoffset",
    "init",
    "alloc",
    "new",
    "free",
    "is_gc",
    "bases",
    "mro",
    "cache",
    "subclasses",
    "weaklist",
    "del",
    "version_tag",
    "finalize",
    "vectorcall",
)

MIN_POSITIONAL_SLOTS: int = 20


@dataclass(frozen=True)
class DispatchEntry:
    table: str
    for_type: str
    py_name: str
    c_func: str
    index: int
    file: str
    line: int


@dataclass(frozen=True)
class SlotImpl:
    type_name: str
    slot: str
    c_func: str
    file: str
    line: int


def extract_dispatch(corpus_root: Path) -> tuple[list[DispatchEntry], list[SlotImpl]]:
    """
    Extract dispatch table entries and slot implementations from the corpus.

    Tables are recorded once every element looks like a method entry. Type
    objects contribute slots only for the curated types, and a table's
    ``for_type`` is filled from the curated type object that references it.
    Unrecognized initializer shapes are skipped, never raised.
    """

    corpus_root: Path = Path(corpus_root)
    parser: tree_sitter.Parser = tree_sitter.Parser(LANGUAGE)

    raw_tables: list[tuple[str, str, list[tuple[str, str, int, int]]]] = []
    slots: list[SlotImpl] = []
    table_types: dict[str, str] = {}

    for path in iter_sources(corpus_root=corpus_root):
        rel: str = path.relative_to(corpus_root).as_posix()
        tree: tree_sitter.Tree = parser.parse(path.read_bytes())

        for node in _nodes(root=tree.root_node):
            if node.type != "declaration":
                continue

            name, value = _init_name_and_value(node=node)

            if name is None or value is None or value.type != "initializer_list":
                continue

            if name in CURATED_TYPE_NAMES:
                type_name, type_slots, methods_table = _parse_type_object(
                    value=value, rel=rel
                )
                slots.extend(type_slots)

                if type_name is not None and methods_table is not None:
                    table_types[methods_table] = type_name
            else:
                entries: list[tuple[str, str, int, int]] | None = _parse_method_table(
                    value=value, rel=rel
                )

                if entries is not None:
                    raw_tables.append((name, rel, entries))

    dispatch: list[DispatchEntry] = []

    for table, rel, entries in raw_tables:
        for py_name, c_func, index, line in entries:
            dispatch.append(
                DispatchEntry(
                    table=table,
                    for_type=table_types.get(table, ""),
                    py_name=py_name,
                    c_func=c_func,
                    index=index,
                    file=rel,
                    line=line,
                )
            )

    return dispatch, slots


def _parse_type_object(
    value: tree_sitter.Node, rel: str
) -> tuple[str | None, list[SlotImpl], str | None]:
    """
    Read ``tp_name``, slot pairs and ``tp_methods`` from a type initializer.

    ``PyVarObject_HEAD_INIT(...)`` is not expanded by the parser, so the
    initializer that follows it arrives as an assignment on a field
    expression rather than an ``initializer_pair``. Both shapes are read.
    """

    type_name: str | None = None
    methods_table: str | None = None
    raw_slots: list[tuple[str, str, int]] = []

    pairs: list[tuple[str | None, tree_sitter.Node | None, int]] = [
        _type_pair(node=child) for child in value.children
    ]
    designated: set[str] = {pair[0] for pair in pairs if pair[0] is not None}

    if "tp_name" in designated:
        for slot, pair_value, line in pairs:
            if slot is None:
                continue

            if slot == "tp_name":
                if pair_value is not None and pair_value.type == "string_literal":
                    type_name = _string_value(node=pair_value)
            elif slot == "tp_methods":
                methods_table = _identifier(node=pair_value)
            elif slot.startswith("tp_") and slot not in SKIPPED_SLOTS:
                c_func: str | None = _identifier(node=pair_value)
                if c_func is not None:
                    raw_slots.append((slot, c_func, line))
    else:
        type_name, methods_table, raw_slots = _positional_type_object(value=value)

    if type_name is None:
        return None, [], methods_table

    slots: list[SlotImpl] = [
        SlotImpl(type_name=type_name, slot=slot, c_func=c_func, file=rel, line=line)
        for slot, c_func, line in raw_slots
    ]

    return type_name, slots, methods_table


def _type_pair(
    node: tree_sitter.Node,
) -> tuple[str | None, tree_sitter.Node | None, int]:
    """
    Read one ``.slot = value`` pair, whether parsed as a pair or an assignment.
    """

    line: int = node.start_point[0] + 1

    if node.type == "initializer_pair":
        designator: tree_sitter.Node | None = node.child_by_field_name("designator")

        if designator is None:
            return None, None, line

        return (
            _text(node=designator).lstrip("."),
            node.child_by_field_name("value"),
            line,
        )

    if node.type == "assignment_expression":
        left: tree_sitter.Node | None = node.child_by_field_name("left")
        if left is not None and left.type == "field_expression":
            field: tree_sitter.Node | None = left.child_by_field_name("field")
            if field is not None and field.type == "field_identifier":
                return _text(node=field), node.child_by_field_name("right"), line

    return None, None, line


def _positional_type_object(
    value: tree_sitter.Node,
) -> tuple[str | None, str | None, list[tuple[str, str, int]]]:
    """
    Read a type initializer whose slots are positional rather than designated.

    CPython 3.15 writes ``PyList_Type`` as ``PyVarObject_HEAD_INIT(...), "list",
    sizeof(...), ...`` with comment-only slot names, so each element is mapped
    through ``SLOT_ORDER``. Returns ``(None, None, [])`` when the shape does not
    look like a full type object.
    """

    elements: list[tree_sitter.Node] = [
        child
        for child in value.children
        if child.type not in {"{", "}", ",", "comment"}
    ]

    if elements and "PyVarObject_HEAD_INIT" in _text(node=elements[0]):
        elements = elements[1:]

    if len(elements) < MIN_POSITIONAL_SLOTS:
        return None, None, []

    type_name: str | None = None
    methods_table: str | None = None
    raw_slots: list[tuple[str, str, int]] = []

    for field, element in zip(SLOT_ORDER, elements):
        line: int = element.start_point[0] + 1

        if field == "name":
            if element.type == "string_literal":
                type_name = _string_value(node=element)
            continue

        if field == "methods":
            methods_table = _identifier(node=element)
            continue

        slot: str = f"tp_{field}"

        if slot in SKIPPED_SLOTS:
            continue

        c_func: str | None = _identifier(node=element)

        if c_func is not None:
            raw_slots.append((slot, c_func, line))

    return type_name, methods_table, raw_slots


def _parse_method_table(
    value: tree_sitter.Node, rel: str
) -> list[tuple[str, str, int, int]] | None:
    """
    Read ``{"name", func, flags, "doc"}`` entries from a method table.

    Returns None when the initializer is not a method table, or when any
    element deviates from that shape.
    """

    elements: list[tree_sitter.Node] = [
        child for child in value.children if child.type == "initializer_list"
    ]

    if not elements:
        return

    entries: list[tuple[str, str, int, int]] = []

    for element in elements:
        items: list[tree_sitter.Node] = [
            child for child in element.children if child.type not in {"{", "}", ","}
        ]

        if items and _text(node=items[0]).strip() == "NULL":
            break

        if len(items) < 2 or items[0].type != "string_literal":
            continue

        c_func: str | None = _identifier(node=items[1])

        if c_func is None:
            continue

        entries.append(
            (
                _string_value(node=items[0]),
                c_func,
                len(entries),
                element.start_point[0] + 1,
            )
        )

    return entries or None


def _init_name_and_value(
    node: tree_sitter.Node,
) -> tuple[str | None, tree_sitter.Node | None]:
    """
    Get the declared name and initializer of a ``declaration`` node.
    """

    init: tree_sitter.Node | None = node.child_by_field_name("declarator")

    if init is None:
        return None, None

    value: tree_sitter.Node | None = init.child_by_field_name("value")
    declarator: tree_sitter.Node | None = init.child_by_field_name("declarator")

    while declarator is not None and declarator.type != "identifier":
        declarator = declarator.child_by_field_name("declarator")

    return (_text(node=declarator) if declarator is not None else None), value


def _identifier(node: tree_sitter.Node | None) -> str | None:
    """
    Unwrap casts and parentheses down to a bare identifier.
    """

    if node is None:
        return

    if node.type == "identifier":
        return _text(node=node)

    if node.type == "cast_expression":
        return _identifier(node=node.child_by_field_name("value"))

    if node.type == "pointer_expression":
        return _identifier(node=node.child_by_field_name("argument"))

    if node.type == "parenthesized_expression":
        inner: list[tree_sitter.Node] = [
            child for child in node.children if child.type not in {"(", ")"}
        ]

        if len(inner) == 1:
            return _identifier(node=inner[0])


def _string_value(node: tree_sitter.Node) -> str:
    return _text(node=node).strip('"')


def _nodes(root: tree_sitter.Node) -> list[tree_sitter.Node]:
    stack: list[tree_sitter.Node] = [root]
    found: list[tree_sitter.Node] = []

    while stack:
        node: tree_sitter.Node = stack.pop()
        found.append(node)
        stack.extend(reversed(node.children))

    return found


def _text(node: tree_sitter.Node) -> str:
    raw: bytes | None = node.text
    return raw.decode(encoding="utf-8", errors="replace") if raw is not None else ""
