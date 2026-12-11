# CPython X-Ray (cxray)

Ask CPython's C core structural questions and get answers with `file:line` citations, from one
committed graph store.

## Use case

Learning CPython internals means grep-and-guess across ~700 C files. "Which function implements
`list.sort`?", "who calls `binarysort`, and on which line?", "what is the call path from the sort
driver to the insertion sort?", "which function is installed in `tp_repr` of `list`?" — a text
search returns thousands of hits and no structure; a blog post is stale by the next release.

The relationships that matter are exactly the ones a text index cannot answer:

- `CALLS` — which function calls which, and at which line of the caller.
- `IMPLEMENTS_SLOT` — which C function a type installs in a named slot (`tp_repr`, `tp_dealloc`).
- `HAS_ENTRY` / `FOR_TYPE` — which function a method table maps a Python name to, and which type
  owns that table.
- `DEFINES` / `INCLUDES` — where a symbol is defined, and which file pulls in which header.

The scope is the C core only: `Include/`, `Objects/`, `Python/`, `Parser/`, and `Modules/` top
level of CPython 3.15.2. Pure-Python questions (`Lib/`, `Tools/`) are refused with a structured
out-of-scope envelope instead of a confident wrong answer.

## How it uses Relate

- **Mode: single file.** One store, `store/cpython.rl` (27.9 MB), committed to this repository.
- **Why this mode:** the artifact is the submission. A judge clones the repo, runs one command, and
  reads answers — no ingestion, no service, no build step, no network. The file is small enough for
  ordinary Git (under 40 MB), copies atomically, and cannot drift from the code that wrote it.
  Ingestion is a separate, explicit command that runs only when the corpus or the engine version
  changes on purpose.
- **Embedded, not served.** The CLI opens the store in-process through `relate-db` (no server, no
  port), read-only, and answers in milliseconds because Relate keeps the whole graph in RAM. The
  same file is opened by `relate serve --mcp stdio` for the agent door. There is no LLM and no
  network call at query time; the same question always returns the same rows.
- **What the graph models:** every answer is a traversal, not a lookup table.

| Node             |  Count | Meaning                                              |
| ---------------- | -----: | ---------------------------------------------------- |
| `File`           |    696 | one C source or header in the corpus                 |
| `CFunction`      | 15,987 | a function definition, with signature and line range |
| `CType`          |  2,021 | struct, union, enum, or typedef                      |
| `Macro`          |  8,801 | object-like or function-like `#define`               |
| `DispatchTable`  |    332 | a method table or a type's slot table                |
| `ExternalSymbol` |  4,748 | a callee outside the corpus (no citation)            |

| Relationship      |  Count | Carries                                              |
| ----------------- | -----: | ---------------------------------------------------- |
| `CALLS`           | 73,608 | caller, callee, first call-site `line`, site `count` |
| `DEFINES`         | 27,463 | file → symbol, with the definition line              |
| `INCLUDES`        |    929 | including file → included file, with the line        |
| `HAS_ENTRY`       |    788 | table → function, with the Python method name        |
| `FOR_TYPE`        |      7 | table → type                                         |
| `IMPLEMENTS_SLOT` |     38 | type → function, with the slot name                  |

Why not a table in SQLite or a JSON dump: the questions are variable-length paths and
"which edge connects these two node kinds". `callers`, `callees`, and `slot` are one-hop
traversals; `path` is a bounded search over `CALLS`; `ask` picks the right one by node kind. A
relational schema would need a recursive CTE per question shape and would lose the labelled-edge
model that makes the graph inspectable — a judge can open this store and run the same Cypher the
skill teaches the agent.

## Setup and run

Prerequisites: Python 3.12 with `uv`, and **Relate (CLI) 1.6.0 or newer** (`relate --version`) for the MCP
door. The Python dependency is pinned in `pyproject.toml`; the store is built by `relate-db 1.6.0`
(snapshot version 9 — older binaries refuse it).

```
uv sync

uv run cxray ask list.sort              # method -> clinic wrapper, with a note
uv run cxray ask list_sort_impl         # the real Timsort driver, Objects/listobject.c:2964
uv run cxray callers binarysort         # -> list_sort_impl  Objects/listobject.c:3155
uv run cxray path list_sort_impl binarysort
uv run cxray slot list tp_repr          # -> list_repr  Objects/listobject.c:656
uv run cxray search count_run
uv run cxray stats
```

Rebuilding the store is explicit and optional:

```
uv run cxray ingest --tag 3.15.2        # downloads, verifies, parses, writes store/cpython.rl
```

Exit codes: `0` ok, `1` runtime failure (missing store), `2` usage error, `5` `storage locked:`
(another process — including another `cxray` — holds the `.rl` file; close it first), `6` statement
refused as not read-only. `cxray cypher` classifies a statement before running it, so it cannot
write to the store.

## Where the data lives

`store/cpython.rl` — one Relate database, ~27.9 MB, committed. Its `:Meta` node records the pinned
input: CPython tag `3.15.2` and the SHA-256 of `Python-3.15.2.tgz`. Rebuilding needs the pinned
tarball, which `cxray ingest` downloads into `~/.cache/cxray/` and verifies before parsing.

## Agent door

The same store is served over MCP, read-only:

```
relate serve --mcp stdio --database store/cpython.rl --read-only --safe
```

[`.mcp.json`](.mcp.json) wires it for Claude Code; [`skill/SKILL.md`](skill/SKILL.md) teaches an
agent the schema, the five query shapes, the citation rule, and the out-of-scope envelope. The
server exposes `read_cypher` (writes and DDL rejected) and `get_schema`.

## Query shapes

| Command                    | Answers                                                              |
| -------------------------- | -------------------------------------------------------------------- |
| `cxray ask <symbol>`       | function, type, macro, or `type.method` implementation, with callees |
| `cxray callers <symbol>`   | one hop up `CALLS`, with the call-site line                          |
| `cxray callees <symbol>`   | one hop down `CALLS`                                                 |
| `cxray path <from> <to>`   | shortest `CALLS` path, one row per hop                               |
| `cxray slot <type> <slot>` | the function a type installs in a slot                               |

`search`, `scope`, `stats`, and `cypher` complete the surface. Every row carries `file` and `line`.

## Version requirement

The committed store is written by Relate **1.6.0** and is snapshot version 9. Open it with Relate
1.6.0 or newer. Verified on 2026-12-11: a 1.5.0 reader refuses this store with `storage error:
unsupported snapshot version 9`, even though it holds no vector data, so the floor is hard rather
than advisory.
