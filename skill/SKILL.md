# CPython X-Ray (cxray)

Query CPython's C core as a graph. Every answer is a node or a traversal in the committed
`store/cpython.rl` store, and every fact you report must carry the `file` and `line` from the row
you read it from.

## When to use this

Use it when the question is about **CPython's C implementation**: what a C function does, where it
is defined, who calls it, what it calls, which function implements a type slot, or where a struct,
typedef or macro lives.

Do not use it for:

- Pure-Python sources (`Lib/`, `Tools/`) — they are not in the store. Return the `out_of_scope`
  envelope below instead of guessing.
- CPython build instructions, performance advice, release history, or `git blame`.
- Anything you would answer from memory. If the graph does not contain it, say so.

## Store

One file: `store/cpython.rl`, built from the CPython **3.15.2** source tarball (roots `Include/`,
`Objects/`, `Python/`, `Parser/`, `Modules/` top level only), written by Relate **1.6.0**.
Open it only read-only (`--read-only`); a store built by 1.6.0 is snapshot version 9 and older
Relate binaries refuse it, so the reader must be Relate 1.6.0 or newer.

### Schema

| Node             | Properties                                                                       |
| ---------------- | -------------------------------------------------------------------------------- |
| `File`           | `key`, `path`, `lines`, `root`                                                   |
| `CFunction`      | `key`, `name`, `signature`, `file`, `line`, `end_line`, `is_static`              |
| `CType`          | `key`, `name`, `kind` (`struct`/`union`/`enum`/`typedef`/`type`), `file`, `line` |
| `Macro`          | `key`, `name`, `file`, `line`, `params` (null for object-like macros)            |
| `DispatchTable`  | `key`, `name`, `kind` (`methods`/`type_slots`), `file`, `line`                   |
| `ExternalSymbol` | `key`, `name` — a callee outside the corpus, with no `file`/`line`               |
| `Meta`           | `tag`, `sha256` of the source tarball                                            |

| Relationship      | From → To                            | Properties      |
| ----------------- | ------------------------------------ | --------------- |
| `DEFINES`         | `File` → `CFunction`/`CType`/`Macro` | —               |
| `CALLS`           | `CFunction` → `CFunction`            | `line`, `count` |
| `INCLUDES`        | `File` → `File`                      | `line`          |
| `HAS_ENTRY`       | `DispatchTable` → `CFunction`        | `name`, `index` |
| `FOR_TYPE`        | `DispatchTable` → `CType`            | —               |
| `IMPLEMENTS_SLOT` | `CType` → `CFunction`                | `slot`          |

`key` is `<file>::<name>`. `CALLS` edges are aggregated: `line` is the first call site, `count` the
number of sites. A call to a symbol defined outside the corpus ends at an `ExternalSymbol`, which
has no `file`/`line` — do not cite one.

Over MCP the server exposes two tools: `read_cypher` (one read-only statement; writes and DDL are
rejected) and `get_schema` (labels with property keys and inferred types, and the relationship
types between them). Use `get_schema` before writing an unfamiliar query.

## Canonical queries

Always add `LIMIT`. Under an agent harness Relate caps a statement at **100 rows** and sets
`truncated` in the envelope; if you see `truncated: true`, narrow the pattern or page with a
smaller `LIMIT` and an offset, do not raise the `LIMIT`.

```cypher
// 1. where is a symbol implemented (function, then type)
MATCH (f:CFunction {name: 'list_sort'})
RETURN f.file AS file, f.line AS line, f.signature AS signature LIMIT 5

MATCH (c:CType {name: 'list'})
RETURN c.kind AS kind, c.file AS file, c.line AS line LIMIT 5
```

```cypher
// 2. callers of a function, with the call-site line
MATCH (caller:CFunction)-[r:CALLS]->(target:CFunction {name: 'list_sort_impl'})
RETURN caller.name AS caller, caller.file AS file, r.line AS line
ORDER BY caller.file, r.line LIMIT 25
```

```cypher
// 3. callees of a function
MATCH (f:CFunction {name: 'list_sort'})-[r:CALLS]->(callee:CFunction)
RETURN callee.name AS callee, callee.file AS file, r.line AS line
ORDER BY callee.file, r.line LIMIT 25
```

```cypher
// 4. call path between two functions (bounded)
MATCH p = (a:CFunction {name: 'list_sort'})-[rels:CALLS*..8]->(b:CFunction {name: 'binarysort'})
RETURN [n IN nodes(p) | n.name] AS names, [r IN rels | r.line] AS lines
LIMIT 5
```

```cypher
// 5. which function implements a slot of a type
MATCH (c:CType {name: 'list'})-[r:IMPLEMENTS_SLOT]->(f:CFunction)
WHERE r.slot = 'tp_repr'
RETURN f.name AS implementation, f.file AS file, f.line AS line LIMIT 5
```

Method-table entries (`.tp_methods`) are two hops:

```cypher
MATCH (c:CType {name: 'list'})<-[:FOR_TYPE]-(t:DispatchTable)-[e:HAS_ENTRY]->(f:CFunction)
RETURN t.name AS table, e.name AS method, f.name AS implementation, f.file AS file, f.line AS line
LIMIT 25
```

Symbols you cannot find by exact name:

```cypher
MATCH (n:CFunction) WHERE n.name CONTAINS 'sort'
RETURN n.name AS name, n.file AS file, n.line AS line LIMIT 25
```

## Citation rule

Report only what a row says. Quote `file` and `line` next to every claim — `Objects/listobject.c:41`,
never "somewhere in listobject.c". If a row has no `file`/`line` (for example an
`ExternalSymbol`), say the symbol is outside the indexed corpus rather than inventing a location.
Never answer a C-internals question from memory when the store has no row for it.

## Out-of-scope envelope

When the question leaves the indexed corpus (a `Lib/` or `Tools/` path, a pure-Python module, or
nothing identifiable), return this instead of prose:

```json
{
  "status": "out_of_scope",
  "reason": "path_not_indexed",
  "covered_roots": ["Include", "Objects", "Python", "Parser", "Modules"],
  "partial_hits": [],
  "hints": [
    "cxray ask <symbol>",
    "cxray callers <symbol>",
    "cxray slot <type> <slot>"
  ]
}
```

`status` is `out_of_scope` with `reason` `path_not_indexed` or `insufficient_signal`, and the same
envelope shape comes from `cxray scope "<question>"`. For an in-scope question the CLI prints a
candidate envelope with `status: in_scope_candidate` plus `partial_hits` you can query next.

## Limits and failures

- One process per store: `storage locked:` means another session holds the `.rl` file — tell the
  user to close it. The `cxray` CLI maps that message to exit code 5.
- `LIMIT` is mandatory; keep result sets small (25 rows is a good default, 100 under a harness).
- Read-only always (`--read-only`, `--safe`). Writes and DDL are refused by `cxray cypher` with
  exit code 6 before they run.
- The vector/semantic layer and `Lib/` are deliberately absent; do not promise either.
