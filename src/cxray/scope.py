"""
scope.py
Decide whether a question belongs to the indexed C core before answering.
"""

import re
from typing import Any

from relate.connection import Connection

from cxray.extract import ROOTS
from cxray.queries import search

COVERED_ROOTS: tuple[str, ...] = ROOTS

STDLIB_MODULES: frozenset[str] = frozenset(
    {
        "abc",
        "argparse",
        "array",
        "asyncio",
        "base64",
        "bisect",
        "bz2",
        "calendar",
        "codecs",
        "collections",
        "concurrent",
        "configparser",
        "contextlib",
        "csv",
        "ctypes",
        "dataclasses",
        "datetime",
        "decimal",
        "doctest",
        "email",
        "enum",
        "fcntl",
        "fractions",
        "functools",
        "gc",
        "gettext",
        "glob",
        "gzip",
        "hashlib",
        "heapq",
        "hmac",
        "html",
        "http",
        "importlib",
        "inspect",
        "io",
        "ipaddress",
        "itertools",
        "json",
        "locale",
        "logging",
        "lzma",
        "math",
        "mmap",
        "multiprocessing",
        "operator",
        "os",
        "pathlib",
        "pdb",
        "pickle",
        "platform",
        "pty",
        "queue",
        "random",
        "re",
        "resource",
        "secrets",
        "select",
        "shelve",
        "shutil",
        "signal",
        "socket",
        "sqlite3",
        "ssl",
        "statistics",
        "string",
        "struct",
        "subprocess",
        "sys",
        "sysconfig",
        "tarfile",
        "tempfile",
        "textwrap",
        "threading",
        "time",
        "timeit",
        "tkinter",
        "traceback",
        "tracemalloc",
        "types",
        "typing",
        "unittest",
        "urllib",
        "uuid",
        "venv",
        "warnings",
        "weakref",
        "webbrowser",
        "xml",
        "zipfile",
        "zlib",
    }
)

HINTS: tuple[str, ...] = (
    "cxray ask <symbol>",
    "cxray callers <symbol>",
    "cxray callees <symbol>",
    "cxray path <from> <to>",
    "cxray slot <type> <slot>",
)

TOKEN: re.Pattern[str] = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
UNINDEXED_PATH: re.Pattern[str] = re.compile(
    r"(?:^|[\s(\"'`])(?:Lib|Tools)[/\\]", re.IGNORECASE
)


def classify(
    question: str, db: Connection | None = None, *, limit: int = 5
) -> dict[str, Any]:
    """
    Classify a question without answering it.

    Returns ``status`` of ``in_scope_candidate`` or ``out_of_scope``, the
    ``reason`` when out of scope, the roots that were indexed, up to ``limit``
    search ``partial_hits`` when a connection is given, and CLI ``hints``.
    Never returns prose.
    """

    tokens: list[str] = TOKEN.findall(question)
    result: dict[str, Any] = {
        "status": "",
        "reason": "",
        "covered_roots": list(COVERED_ROOTS),
        "partial_hits": [],
        "hints": list(HINTS),
    }

    if UNINDEXED_PATH.search(question) or _names_stdlib_module(tokens):
        result["status"] = "out_of_scope"
        result["reason"] = "path_not_indexed"
    elif not tokens:
        result["status"] = "out_of_scope"
        result["reason"] = "insufficient_signal"
        result["hints"] = []
    else:
        result["status"] = "in_scope_candidate"

    if db is not None:
        result["partial_hits"] = _partial_hits(db, tokens[:3], limit)

    return result


def _names_stdlib_module(tokens: list[str]) -> bool:
    return any(token.lower() in STDLIB_MODULES for token in tokens)


def _partial_hits(
    db: Connection, tokens: list[str], limit: int
) -> list[dict[str, str | int]]:
    hits: list[dict[str, str | int]] = []
    seen: set[tuple[str, str, int]] = set()

    for token in tokens:
        for row in search(db, text=token, limit=limit):
            identity: tuple[str, str, int] = (
                str(row["name"]),
                str(row["file"]),
                int(row["line"]),
            )

            if identity in seen:
                continue

            seen.add(identity)
            hits.append(row)

            if len(hits) >= limit:
                return hits

    return hits
