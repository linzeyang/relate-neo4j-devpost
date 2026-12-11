# Agent notes for cxray

`cxray` answers questions about CPython's C core from one committed Relate store. This file is the
short version for coding agents; the full query guide is [`skill/SKILL.md`](skill/SKILL.md).

## Install and versions

- Python `>=3.12`, `uv` managed: `uv sync`, then `uv run cxray --version`.
- The store at `store/cpython.rl` needs Relate **1.6.0 or newer** (`relate --version`). A store
  written by 1.6.0 is snapshot version 9; older binaries refuse it with
  `storage error: unsupported snapshot version 9`.
- The MCP door is wired in [`.mcp.json`](.mcp.json): `relate serve --mcp stdio --database
store/cpython.rl --read-only --safe`.

## Read-only convention

Every query surface opens the store `--read-only`. `cxray cypher` classifies a statement with
`Connection.classify` and refuses anything that is not a read (`query_type != "r"`) before it can
write. Never rebuild or migrate the committed store during a session — run `uv run cxray ingest`
only when the corpus or engine version changes on purpose.

## Exit codes

| Code | Meaning                                                     |
| ---- | ----------------------------------------------------------- |
| 0    | success                                                     |
| 1    | runtime failure (missing store, IO, unexpected query error) |
| 2    | usage error (unknown command or option)                     |
| 5    | `storage locked:` — another process holds the `.rl` file    |
| 6    | statement rejected: not read-only, or refused by the engine |

## Commands

```
uv run cxray ask <symbol>                 # function, type, macro, or type.method
uv run cxray callers <symbol>             # one hop up CALLS
uv run cxray callees <symbol>             # one hop down CALLS
uv run cxray path <from> <to>             # shortest CALLS path, one row per hop
uv run cxray slot <type> <slot>           # e.g. slot list tp_repr
uv run cxray search <text>                # exact, then prefix, then substring
uv run cxray scope "<question>"           # in-scope / out_of_scope envelope
uv run cxray cypher "<read-only cypher>"  # one statement, exit 6 if it writes
uv run cxray stats                        # node and relationship counts
```

Every row carries `file` and `line`; cite both. Questions about `Lib/`, `Tools/`, or the build
system are out of scope — return the `out_of_scope` envelope from `skill/SKILL.md` rather than
answering from memory.
