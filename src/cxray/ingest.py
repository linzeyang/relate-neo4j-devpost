"""
ingest.py
Load extracted IR into a single Relate store and verify its counts.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import relate

from cxray.extract import extract_tree
from cxray.ir import CFunc, Extraction
from cxray.resolve import CallEdge, ExternalCall, resolve
from cxray.tables import CURATED_TYPES, DispatchEntry, SlotImpl, extract_dispatch

INDEXES: tuple[str, ...] = (
    "CREATE INDEX file_key FOR (n:File) ON (n.key)",
    "CREATE INDEX cfunc_key FOR (n:CFunction) ON (n.key)",
    "CREATE INDEX ctype_key FOR (n:CType) ON (n.key)",
    "CREATE INDEX ctype_name FOR (n:CType) ON (n.name)",
    "CREATE INDEX macro_key FOR (n:Macro) ON (n.key)",
    "CREATE INDEX external_key FOR (n:ExternalSymbol) ON (n.key)",
    "CREATE INDEX table_key FOR (n:DispatchTable) ON (n.key)",
)

METADATA_STATEMENT = "UNWIND $rows AS row CREATE (m:Meta) SET m = row"


@dataclass(frozen=True)
class IngestStats:
    nodes: dict[str, int]
    rels: dict[str, int]
    store_bytes: int


def ingest(
    db_path: Path,
    extraction: Extraction,
    calls: list[CallEdge],
    externals: list[ExternalCall],
    dispatch: list[DispatchEntry],
    slots: list[SlotImpl],
    meta: dict[str, str],
    *,
    batch: int = 5000,
) -> IngestStats:
    """
    Write the IR into one store, refusing to overwrite a non-empty file.
    """

    db_path: Path = Path(db_path)

    if db_path.exists() and db_path.stat().st_size > 0:
        raise FileExistsError(f"refusing to overwrite non-empty store: {db_path}")

    db_path.parent.mkdir(parents=True, exist_ok=True)

    node_writes: list[tuple[str, str, list[dict[str, str | int]]]] = _node_writes(
        extraction, externals, dispatch, slots
    )
    rel_writes: list[tuple[str, str, list[dict[str, str | int]]]] = _rel_writes(
        extraction, calls, externals, dispatch, slots
    )

    nodes: dict[str, int] = {}
    rels: dict[str, int] = {}

    with relate.connect(database=str(db_path)) as conn:
        for statement in INDEXES:
            conn.execute(query=statement)

        for label, statement, rows in node_writes:
            for chunk in _chunks(rows, size=batch):
                conn.execute(query=statement, params={"rows": chunk})

            nodes[label] = nodes.get(label, 0) + len(rows)

        for rel_type, statement, rows in rel_writes:
            for chunk in _chunks(rows, size=batch):
                conn.execute(query=statement, params={"rows": chunk})

            rels[rel_type] = rels.get(rel_type, 0) + len(rows)

        conn.execute(query=METADATA_STATEMENT, params={"rows": [dict(meta)]})
        nodes["Meta"] = 1

    return IngestStats(nodes=nodes, rels=rels, store_bytes=db_path.stat().st_size)


def ingest_from_corpus(
    corpus_root: Path,
    db_path: Path,
    meta: dict[str, str],
    *,
    batch: int = 5000,
    force: bool = False,
) -> IngestStats:
    """
    Extract, resolve and load a corpus tree into one store.
    """

    db_path: Path = Path(db_path)

    if force and db_path.exists():
        db_path.unlink()

    extraction: Extraction = extract_tree(corpus_root)
    dispatch, slots = extract_dispatch(corpus_root)
    calls, externals = resolve(extraction)

    return ingest(
        db_path,
        extraction,
        calls,
        externals,
        dispatch,
        slots,
        meta,
        batch=batch,
    )


def verify(db_path: Path, stats: IngestStats) -> list[str]:
    """
    Compare stored node and relationship counts against ``stats``.
    """

    problems: list[str] = []

    with relate.connect(database=str(db_path), read_only=True) as conn:
        for label, expected in stats.nodes.items():
            found: int = conn.execute(
                query=f"MATCH (n:{label}) RETURN count(n) AS n"
            ).single()["n"]

            if found != expected:
                problems.append(f"{label}: expected {expected}, found {found}")

        for rel_type, expected in stats.rels.items():
            found: int = conn.execute(
                query=f"MATCH ()-[r:{rel_type}]->() RETURN count(r) AS n"
            ).single()["n"]

            if found != expected:
                problems.append(f"{rel_type}: expected {expected}, found {found}")

    return problems


def _node_writes(
    extraction: Extraction,
    externals: list[ExternalCall],
    dispatch: list[DispatchEntry],
    slots: list[SlotImpl],
) -> list[tuple[str, str, list[dict]]]:
    tables, type_slots = _dispatch_tables(dispatch, slots)
    curated_types: list[dict[str, str | int]] = _curated_types(
        slots, dispatch, type_slots
    )

    files: list[dict[str, int | str]] = [
        {"key": item.path, "path": item.path, "lines": item.lines, "root": item.root}
        for item in extraction.files
    ]
    functions: list[dict[str, bool | int | str]] = [
        {
            "key": func.key,
            "name": func.name,
            "signature": func.signature,
            "file": func.file,
            "line": func.line,
            "end_line": func.end_line,
            "is_static": func.is_static,
        }
        for func in extraction.functions
    ]
    types: list[dict[str, int | str] | dict[str, str | Any]] = [
        {
            "key": item.key,
            "name": item.name,
            "kind": item.kind,
            "file": item.file,
            "line": item.line,
        }
        for item in extraction.types
    ] + [
        {
            "key": f"{item['file']}::{item['name']}",
            "name": item["name"],
            "kind": "type",
            "file": item["file"],
            "line": item["line"],
        }
        for item in curated_types
    ]
    macros: list[dict[str, int | str]] = [
        {
            "key": item.key,
            "name": item.name,
            "file": item.file,
            "line": item.line,
            "params": item.params or "",
        }
        for item in extraction.macros
    ]
    external_names: list[str] = sorted({external.name for external in externals})

    return [
        (
            "File",
            (
                "UNWIND $rows AS row CREATE (:File {key: row.key, path: row.path, "
                "lines: row.lines, root: row.root})"
            ),
            files,
        ),
        (
            "CFunction",
            (
                "UNWIND $rows AS row CREATE (:CFunction {key: row.key, name: row.name, "
                "signature: row.signature, file: row.file, line: row.line, "
                "end_line: row.end_line, is_static: row.is_static})"
            ),
            _dedupe(functions),
        ),
        (
            "CType",
            (
                "UNWIND $rows AS row CREATE (:CType {key: row.key, name: row.name, "
                "kind: row.kind, file: row.file, line: row.line})"
            ),
            _dedupe(types),
        ),
        (
            "Macro",
            (
                "UNWIND $rows AS row CREATE (:Macro {key: row.key, name: row.name, "
                "file: row.file, line: row.line, params: row.params})"
            ),
            _dedupe(macros),
        ),
        (
            "ExternalSymbol",
            "UNWIND $rows AS row CREATE (:ExternalSymbol {key: row.key, name: row.name})",
            [{"key": name, "name": name} for name in external_names],
        ),
        (
            "DispatchTable",
            (
                "UNWIND $rows AS row CREATE (:DispatchTable {key: row.key, name: row.name, "
                "kind: row.kind, file: row.file, line: row.line})"
            ),
            _dedupe(tables + type_slots),
        ),
    ]


def _dedupe(rows: list[dict]) -> list[dict]:
    """Keep the first row per ``key``.

    Preprocessor-heavy files (``Python/bytecodes.c``, platform blocks in
    ``Modules/posixmodule.c``) parse into several function definitions that
    share one ``file::name`` key. Keeping one node per key stops the
    ``MATCH … {key: …}`` relationship writers from multiplying edges.
    """

    seen: set[str] = set()
    unique: list[dict] = []

    for row in rows:
        key: str = row["key"]

        if key in seen:
            continue

        seen.add(key)
        unique.append(row)

    return unique


def _rel_writes(
    extraction: Extraction,
    calls: list[CallEdge],
    externals: list[ExternalCall],
    dispatch: list[DispatchEntry],
    slots: list[SlotImpl],
) -> list[tuple[str, str, list[dict]]]:
    tables, type_slots = _dispatch_tables(dispatch, slots)
    by_key: dict[str, CFunc] = {func.key: func for func in extraction.functions}

    defines: dict[str, list[dict[str, str | int]]] = {
        "CFunction": [],
        "CType": [],
        "Macro": [],
        "DispatchTable": [],
    }

    for func in extraction.functions:
        defines["CFunction"].append({"src": func.file, "dst": func.key})

    for item in extraction.types:
        defines["CType"].append({"src": item.file, "dst": item.key})

    for item in _curated_types(slots, dispatch, type_slots):
        defines["CType"].append(
            {"src": item["file"], "dst": f"{item['file']}::{item['name']}"}
        )
    for item in extraction.macros:
        defines["Macro"].append({"src": item.file, "dst": item.key})

    for item in tables + type_slots:
        defines["DispatchTable"].append({"src": item["file"], "dst": item["key"]})

    writes: list[tuple[str, str, list[dict]]] = [
        (
            "DEFINES",
            (
                "UNWIND $rows AS row MATCH (a:File {key: row.src}), "
                f"(b:{label} {{key: row.dst}}) CREATE (a)-[:DEFINES]->(b)"
            ),
            rows,
        )
        for label, rows in defines.items()
        if rows
    ]

    internal: dict[tuple[str, str], dict] = {}
    external_rows: list[dict] = []

    for edge in calls:
        pair: tuple[str, str] = (edge.src_key, edge.dst_key)

        if pair in internal:
            internal[pair]["count"] += 1
        else:
            internal[pair] = {
                "src": edge.src_key,
                "dst": edge.dst_key,
                "line": edge.line,
                "count": 1,
            }

    for external in externals:
        pair: tuple[str, str] = (external.src_key, external.name)
        found: dict | None = next(
            (row for row in external_rows if (row["src"], row["dst"]) == pair),
            None,
        )

        if found is not None:
            found["count"] += 1
        else:
            external_rows.append(
                {
                    "src": external.src_key,
                    "dst": external.name,
                    "line": external.line,
                    "count": 1,
                }
            )

    writes.append(
        (
            "CALLS",
            (
                "UNWIND $rows AS row MATCH (a:CFunction {key: row.src}), "
                "(b:CFunction {key: row.dst}) "
                "CREATE (a)-[:CALLS {line: row.line, count: row.count}]->(b)"
            ),
            list(internal.values()),
        )
    )
    writes.append(
        (
            "CALLS",
            (
                "UNWIND $rows AS row MATCH (a:CFunction {key: row.src}), "
                "(b:ExternalSymbol {key: row.dst}) "
                "CREATE (a)-[:CALLS {line: row.line, count: row.count}]->(b)"
            ),
            external_rows,
        )
    )

    includes: list[dict[str, int | str]] = [
        {"src": item.source_file, "dst": item.target, "line": item.line}
        for item in extraction.includes
    ]
    writes.append(
        (
            "INCLUDES",
            (
                "UNWIND $rows AS row MATCH (a:File {key: row.src}), (b:File {key: row.dst}) "
                "CREATE (a)-[:INCLUDES {line: row.line}]->(b)"
            ),
            includes,
        )
    )

    table_keys: set[int | str] = {item["key"] for item in tables}
    has_entry: list[dict[str, str | int]] = []

    for entry in dispatch:
        target: CFunc | None = _resolve_function(
            name=entry.c_func,
            file=entry.file,
            by_key=by_key,
            functions=extraction.functions,
        )

        if target is None:
            continue

        has_entry.append(
            {
                "src": f"{entry.file}::{entry.table}",
                "dst": target.key,
                "name": entry.py_name,
                "index": entry.index,
            }
        )

    writes.append(
        (
            "HAS_ENTRY",
            (
                "UNWIND $rows AS row MATCH (a:DispatchTable {key: row.src}), "
                "(b:CFunction {key: row.dst}) "
                "CREATE (a)-[:HAS_ENTRY {name: row.name, index: row.index}]->(b)"
            ),
            [row for row in has_entry if row["src"] in table_keys],
        )
    )

    for_type: list[dict[str, str | int]] = []

    for item in tables + type_slots:
        if item["for_type"]:
            for_type.append({"src": item["key"], "type_name": item["for_type"]})

    writes.append(
        (
            "FOR_TYPE",
            (
                "UNWIND $rows AS row MATCH (a:DispatchTable {key: row.src}), "
                "(b:CType {name: row.type_name}) CREATE (a)-[:FOR_TYPE]->(b)"
            ),
            for_type,
        )
    )

    implements: list[dict[str, str]] = []

    for slot in slots:
        target: CFunc | None = _resolve_function(
            name=slot.c_func,
            file=slot.file,
            by_key=by_key,
            functions=extraction.functions,
        )

        if target is None:
            continue

        implements.append(
            {"type_name": slot.type_name, "dst": target.key, "slot": slot.slot}
        )

    writes.append(
        (
            "IMPLEMENTS_SLOT",
            (
                "UNWIND $rows AS row MATCH (a:CType {name: row.type_name}), "
                "(b:CFunction {key: row.dst}) "
                "CREATE (a)-[:IMPLEMENTS_SLOT {slot: row.slot}]->(b)"
            ),
            implements,
        )
    )

    return [write for write in writes if write[2]]


def _dispatch_tables(
    dispatch: list[DispatchEntry], slots: list[SlotImpl]
) -> tuple[list[dict[str, str | int]], list[dict[str, str | int]]]:
    """
    Build method-table rows, and one type-slot table per curated type.
    """

    tables: dict[tuple[str, str], dict[str, str | int]] = {}

    for entry in dispatch:
        key: tuple[str, str] = (entry.file, entry.table)
        row: dict[str, str | int] = tables.setdefault(
            key,
            {
                "key": f"{entry.file}::{entry.table}",
                "name": entry.table,
                "kind": "method_table",
                "file": entry.file,
                "line": entry.line,
                "for_type": entry.for_type,
            },
        )
        row["line"] = min(row["line"], entry.line)

    type_slots: dict[str, dict[str, str | int]] = {}

    for slot in slots:
        row: dict[str, str | int] = type_slots.setdefault(
            slot.type_name,
            {
                "key": f"{slot.file}::{CURATED_TYPES[slot.type_name]}",
                "name": CURATED_TYPES[slot.type_name],
                "kind": "type_slots",
                "file": slot.file,
                "line": slot.line,
                "for_type": slot.type_name,
            },
        )
        row["line"] = min(row["line"], slot.line)

    return list(tables.values()), list(type_slots.values())


def _curated_types(
    slots: list[SlotImpl], dispatch: list[DispatchEntry], type_slots: list[dict]
) -> list[dict[str, str | int]]:
    """
    One synthetic ``CType`` per curated Python type that the corpus defines.
    """

    located: dict[str, dict[str, str | int]] = {}

    for row in type_slots:
        located[row["for_type"]] = {
            "name": row["for_type"],
            "file": row["file"],
            "line": row["line"],
        }

    for entry in dispatch:
        if entry.for_type and entry.for_type not in located:
            located[entry.for_type] = {
                "name": entry.for_type,
                "file": entry.file,
                "line": entry.line,
            }

    for slot in slots:
        located.setdefault(
            slot.type_name,
            {"name": slot.type_name, "file": slot.file, "line": slot.line},
        )

    return [located[name] for name in sorted(located)]


def _resolve_function(
    name: str, file: str, by_key: dict[str, CFunc], functions: list[CFunc]
) -> CFunc | None:
    """
    Resolve a function name to a definition, preferring the same file.
    """

    same_file: CFunc | None = by_key.get(f"{file}::{name}")

    if same_file is not None:
        return same_file

    matches: list[CFunc] = [func for func in functions if func.name == name]

    if len(matches) == 1:
        return matches[0]


def _chunks(rows: list[dict], size: int) -> list[list[dict]]:
    return [rows[start : start + size] for start in range(0, len(rows), size)]
