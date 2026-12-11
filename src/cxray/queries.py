"""
queries.py
Read-only Cypher over one cxray store.
"""

from collections import deque
from dataclasses import dataclass, field
from typing import TypedDict

from relate.connection import Connection

DEFAULT_HOPS = 12

Edge = TypedDict("Edge", {"key": str, "from": str, "to": str, "line": int})

SYMBOL_LABELS: tuple[str, ...] = (
    "CFunction",
    "CType",
    "Macro",
    "DispatchTable",
    "ExternalSymbol",
)


@dataclass(frozen=True)
class AskResult:
    symbol: str
    kind: str
    locations: list[dict[str, str | int]] = field(default_factory=list)
    dispatch: list[dict[str, str | int]] = field(default_factory=list)
    callees: list[dict[str, str | int]] = field(default_factory=list)
    macros: list[dict[str, str | int]] = field(default_factory=list)
    note: str = ""


def ask(
    db: Connection, symbol: str, *, through_slots: bool = False, limit: int = 25
) -> AskResult:
    """
    Classify a symbol and return its implementation with citations.

    A dotted ``type.method`` resolves through the type's method table; a bare
    name resolves as function, type, macro, then type-slot table, exactly
    before case-insensitively.
    """

    type_part, _, method_part = symbol.rpartition(".")

    if type_part and method_part:
        rows: list[dict[str, int | str]] = _query(
            db,
            cypher=(
                "MATCH (c:CType {name: $type})<-[:FOR_TYPE]-(t:DispatchTable)"
                "-[e:HAS_ENTRY]->(f:CFunction) "
                "WHERE e.name = $method "
                "RETURN f.name AS name, f.file AS file, f.line AS line, "
                "t.name AS table, c.name AS type ORDER BY f.line LIMIT $limit"
            ),
            type=type_part,
            method=method_part,
            limit=limit,
        )

        if rows:
            first: dict[str, int | str] = rows[0]
            return AskResult(
                symbol=symbol,
                kind="method",
                locations=rows,
                dispatch=[{"table": first["table"], "type": first["type"]}],
                callees=callees(db, symbol=str(first["name"]), limit=limit),
                macros=_macro_rows(db, symbol=str(first["name"]), limit=limit)
                if through_slots
                else [],
                note="",
            )

    if type_part and method_part:
        fallback: list[dict[str, int | str]] = _by_name(
            db,
            label="CFunction",
            name=f"{type_part}_{method_part}",
            projection="f.name AS name, f.file AS file, f.line AS line",
            limit=limit,
        )

        if fallback:
            return AskResult(
                symbol=symbol,
                kind="method",
                locations=fallback,
                callees=callees(db, symbol=str(fallback[0]["name"]), limit=limit),
                note=(
                    f"method-table entry is an Argument Clinic macro; "
                    f"resolved CFunction {type_part}_{method_part}"
                ),
            )

    functions: list[dict[str, int | str]] = _by_name(
        db,
        label="CFunction",
        name=symbol,
        projection="f.name AS name, f.file AS file, f.line AS line",
        limit=limit,
    )

    if functions:
        return AskResult(
            symbol=symbol,
            kind="function",
            locations=functions,
            callees=callees(db, symbol=str(functions[0]["name"]), limit=limit),
            note="",
        )

    types: list[dict[str, int | str]] = _by_name(
        db,
        label="CType",
        name=symbol,
        projection="c.name AS name, c.file AS file, c.line AS line",
        limit=limit,
    )

    if types:
        return AskResult(symbol=symbol, kind="type", locations=types, note="")

    macros: list[dict[str, int | str]] = _by_name(
        db,
        label="Macro",
        name=symbol,
        projection="m.name AS name, m.file AS file, m.line AS line",
        limit=limit,
    )

    if macros:
        return AskResult(symbol=symbol, kind="macro", locations=macros, note="")

    tables: list[dict[str, int | str]] = _query(
        db,
        cypher=(
            "MATCH (t:DispatchTable {kind: 'type_slots'})-[:FOR_TYPE]->(c:CType) "
            "WHERE t.name = $name OR toLower(t.name) = toLower($name) "
            "RETURN t.name AS table, c.name AS name, c.file AS file, c.line AS line "
            "LIMIT $limit"
        ),
        name=symbol,
        limit=limit,
    )

    if tables:
        return AskResult(
            symbol=symbol,
            kind="type",
            locations=[
                {"name": row["name"], "file": row["file"], "line": row["line"]}
                for row in tables
            ],
            dispatch=[{"table": row["table"], "type": row["name"]} for row in tables],
            note=f"type slot table {tables[0]['table']}",
        )

    return AskResult(
        symbol=symbol,
        kind="unknown",
        note=(
            "no C function, type, macro or dispatch table with that name; "
            "try cxray search, or check that the symbol is not in Lib/ or Tools/"
        ),
    )


def callers(
    db: Connection, symbol: str, *, limit: int = 50, through_slots: bool = False
) -> list[dict[str, str | int]]:
    """
    One hop up the CALLS graph, optionally through slot implementations.
    """

    rows: list[dict[str, int | str]] = _query(
        db,
        cypher=(
            "MATCH (c:CFunction)-[r:CALLS]->(f:CFunction) "
            "WHERE f.name = $name OR f.key = $name "
            "RETURN c.name AS name, c.file AS file, r.line AS line, "
            "c.line AS def_line ORDER BY c.file, r.line LIMIT $limit"
        ),
        name=symbol,
        limit=limit,
    )

    if through_slots:
        slot_rows: list[dict[str, int | str]] = _query(
            db,
            cypher=(
                "MATCH (t:DispatchTable)-[e:HAS_ENTRY]->(f:CFunction) "
                "WHERE f.name = $name "
                "RETURN e.name AS name, t.file AS file, e.index AS line "
                "LIMIT $limit"
            ),
            name=symbol,
            limit=limit,
        )
        rows.extend({**row, "via": "dispatch"} for row in slot_rows)

    return rows


def callees(
    db: Connection, symbol: str, *, limit: int = 50
) -> list[dict[str, str | int]]:
    """
    One hop down the CALLS graph.
    """

    return _query(
        db,
        cypher=(
            "MATCH (f:CFunction)-[r:CALLS]->(g:CFunction) "
            "WHERE f.name = $name OR f.key = $name "
            "RETURN g.name AS name, g.file AS file, r.line AS line "
            "ORDER BY g.file, r.line LIMIT $limit"
        ),
        name=symbol,
        limit=limit,
    )


def path_between(
    db: Connection, a: str, b: str, *, max_hops: int | None = None
) -> list[dict[str, str | int]]:
    """
    Shortest CALLS path from ``a`` to ``b``, one row per hop.
    """

    limit: int = max_hops or DEFAULT_HOPS
    starts: list[str] = _keys(db, name=a)
    goals: set[str] = set(_keys(db, name=b))

    if not starts or not goals:
        return []

    queue: deque[tuple[str, list[dict[str, str | int]]]] = deque(
        (key, []) for key in starts
    )
    seen: set[str] = set(starts)

    while queue:
        key, hops = queue.popleft()

        if key in goals and hops:
            return hops

        if len(hops) >= limit:
            continue

        for edge in _edges_from(db, key):
            if edge["key"] in seen:
                continue
            seen.add(edge["key"])
            hops_to: dict[str, int | str] = {
                "from": edge["from"],
                "to": edge["to"],
                "rel": "CALLS",
                "line": edge["line"],
            }
            queue.append((edge["key"], hops + [hops_to]))

    return []


def slot_impl(db: Connection, type_name: str, slot: str) -> list[dict[str, str | int]]:
    """
    The function a curated type installs in one C slot.
    """

    return _query(
        db,
        cypher=(
            "MATCH (c:CType {name: $type})-[r:IMPLEMENTS_SLOT]->(f:CFunction) "
            "WHERE r.slot = $slot "
            "RETURN f.name AS name, f.file AS file, f.line AS line, r.slot AS slot "
            "ORDER BY f.line LIMIT 25"
        ),
        type=type_name,
        slot=slot,
    )


def search(db: Connection, text: str, *, limit: int = 20) -> list[dict[str, str | int]]:
    """
    Exact, then prefix, then substring matches across symbol labels.
    """

    rows: list[dict[str, str | int]] = []
    seen: set[tuple[str, str, str]] = set()

    for label in SYMBOL_LABELS:
        for predicate in ("=", "STARTS WITH", "CONTAINS"):
            matches: list[dict[str, int | str]] = _query(
                db,
                cypher=(
                    f"MATCH (n:{label}) WHERE n.name {predicate} $text "
                    "RETURN n.name AS name, n.file AS file, n.line AS line "
                    "LIMIT $limit"
                ),
                text=text,
                limit=limit,
            )

            for row in matches:
                identity: tuple[str, str, str] = (
                    label,
                    str(row["name"]),
                    str(row["file"]),
                )

                if identity in seen:
                    continue

                seen.add(identity)
                rows.append({**row, "kind": label})

                if len(rows) >= limit:
                    return rows

    return rows


def graph_stats(db: Connection) -> list[dict[str, str | int]]:
    """
    Node and relationship counts by label and type.
    """

    rows: list[dict[str, str | int]] = []

    for label in SYMBOL_LABELS + ("File", "Meta"):
        found: int = db.execute(
            query=f"MATCH (n:{label}) RETURN count(n) AS n"
        ).single()["n"]
        rows.append({"kind": "node", "label": label, "count": found})

    for rel_type in (
        "CALLS",
        "DEFINES",
        "INCLUDES",
        "HAS_ENTRY",
        "FOR_TYPE",
        "IMPLEMENTS_SLOT",
    ):
        found: int = db.execute(
            query=f"MATCH ()-[r:{rel_type}]->() RETURN count(r) AS n"
        ).single()["n"]
        rows.append({"kind": "rel", "label": rel_type, "count": found})

    return rows


def _by_name(
    db: Connection, label: str, name: str, projection: str, limit: int
) -> list[dict[str, str | int]]:
    alias: str = {"CFunction": "f", "CType": "c", "Macro": "m"}[label]
    rows: list[dict[str, int | str]] = _query(
        db,
        cypher=(
            f"MATCH ({alias}:{label}) WHERE {alias}.name = $name "
            f"RETURN {projection} ORDER BY {alias}.file, {alias}.line LIMIT $limit"
        ),
        name=name,
        limit=limit,
    )

    if rows:
        return rows

    return _query(
        db,
        cypher=(
            f"MATCH ({alias}:{label}) "
            f"WHERE toLower({alias}.name) = toLower($name) "
            f"RETURN {projection} ORDER BY {alias}.file, {alias}.line LIMIT $limit"
        ),
        name=name,
        limit=limit,
    )


def _keys(db: Connection, name: str) -> list[str]:
    return [
        str(row["key"])
        for row in _query(
            db,
            cypher=(
                "MATCH (f:CFunction) WHERE f.name = $name OR f.key = $name "
                "RETURN f.key AS key ORDER BY f.key"
            ),
            name=name,
        )
    ]


def _edges_from(db: Connection, key: str) -> list[Edge]:
    rows: list[dict[str, int | str]] = _query(
        db,
        cypher=(
            "MATCH (f:CFunction {key: $key})-[r:CALLS]->(g:CFunction) "
            "RETURN g.key AS key, f.name AS from, g.name AS to, r.line AS line "
            "ORDER BY g.key"
        ),
        key=key,
    )

    return [
        {
            "key": str(row["key"]),
            "from": str(row["from"]),
            "to": str(row["to"]),
            "line": int(row["line"]),
        }
        for row in rows
    ]


def _macro_rows(
    db: Connection, symbol: str, *, limit: int
) -> list[dict[str, str | int]]:
    return _by_name(
        db,
        label="Macro",
        name=symbol,
        projection="m.name AS name, m.file AS file, m.line AS line",
        limit=limit,
    )


def _query(db: Connection, cypher: str, **params) -> list[dict[str, int | str]]:
    return [dict(row) for row in db.execute(query=cypher, params=params)]
