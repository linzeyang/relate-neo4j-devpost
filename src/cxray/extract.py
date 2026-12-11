"""
extract.py
Extract files, functions, calls and includes from a CPython C corpus.
"""

from __future__ import annotations

from collections.abc import Generator, Iterator
from pathlib import Path

import tree_sitter
import tree_sitter_c

from cxray.ir import CallSite, CFunc, CType, Extraction, FileInfo, IncludeEdge, Macro

ROOTS: tuple[str, ...] = ("Include", "Objects", "Parser", "Python", "Modules")

SOURCE_SUFFIXES: frozenset[str] = frozenset({".c", ".h"})

# Preprocessor-heavy files occasionally parse a conditional expression as a
# function definition; a C keyword is never a function name.
C_KEYWORDS: frozenset[str] = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "do",
        "switch",
        "case",
        "default",
        "return",
        "goto",
        "break",
        "continue",
        "sizeof",
    }
)

TYPE_SPECIFIERS: frozenset[str] = frozenset(
    {"struct_specifier", "union_specifier", "enum_specifier"}
)

LANGUAGE: tree_sitter.Language = tree_sitter.Language(tree_sitter_c.language())


def is_covered(rel_path: str) -> bool:
    """
    True when ``rel_path`` is a C source inside the corpus envelope.

    ``Modules`` is top level only: ``Modules/_stub.c`` counts, a vendored
    ``Modules/expat/xmlparse.c`` does not.
    """

    parts: tuple[str, ...] = Path(rel_path).parts

    if not parts or parts[0] not in ROOTS:
        return False

    # Modules is top level only
    if parts[0] == "Modules" and len(parts) > 2:
        return False

    return Path(rel_path).suffix in SOURCE_SUFFIXES


def iter_sources(corpus_root: Path) -> Iterator[Path]:
    """
    Yield covered source files under ``corpus_root`` in a stable order.
    """

    for root_name in ROOTS:
        root_dir: Path = corpus_root / root_name

        if not root_dir.is_dir():
            continue

        candidates: Generator[Path] = (
            root_dir.iterdir()
            if root_name == "Modules"
            else root_dir.rglob(pattern="*")
        )

        for path in sorted(candidates):
            if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                continue

            if is_covered(rel_path=path.relative_to(corpus_root).as_posix()):
                yield path


def extract_tree(corpus_root: Path) -> Extraction:
    """
    Extract every covered file under ``corpus_root`` into one IR.
    """

    corpus_root: Path = Path(corpus_root)
    parser: tree_sitter.Parser = tree_sitter.Parser(LANGUAGE)
    merged: Extraction = Extraction()

    for path in iter_sources(corpus_root):
        merged.merge(other=extract_file(path, corpus_root, parser=parser))

    merged.types = _unique(merged.types, key=lambda item: item.key)
    merged.macros = _unique(merged.macros, key=lambda item: item.key)

    return merged


def extract_file(
    path: Path,
    corpus_root: Path,
    parser: tree_sitter.Parser | None = None,
) -> Extraction:
    """
    Extract one source file.

    Parse errors are recorded, never raised.
    """

    path: Path = Path(path)
    corpus_root: Path = Path(corpus_root)
    rel: str = path.relative_to(corpus_root).as_posix()
    source: bytes = path.read_bytes()

    parser = parser or tree_sitter.Parser(LANGUAGE)
    tree: tree_sitter.Tree = parser.parse(source)

    extraction: Extraction = Extraction()
    extraction.files.append(
        FileInfo(path=rel, lines=len(source.splitlines()), root=Path(rel).parts[0])
    )
    _walk(
        root=tree.root_node,
        source=source,
        rel=rel,
        corpus_root=corpus_root,
        extraction=extraction,
    )

    if tree.root_node.has_error:
        extraction.parse_errors.append((rel, "tree has ERROR nodes"))

    return extraction


def _walk(
    root: tree_sitter.Node,
    source: bytes,
    rel: str,
    corpus_root: Path,
    extraction: Extraction,
) -> None:
    """
    Recursively walk the tree, extracting functions, calls and includes.
    """

    stack: list[tuple[tree_sitter.Node, str | None]] = [(root, None)]

    while stack:
        node, caller_key = stack.pop()

        if node.type == "function_definition":
            name: str | None = _function_name(node)

            if name is not None and name not in C_KEYWORDS:
                caller_key = f"{rel}::{name}"
                extraction.functions.append(
                    CFunc(
                        key=caller_key,
                        name=name,
                        signature=_signature(node, source),
                        file=rel,
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        is_static=_is_static(node),
                    )
                )
        elif node.type == "call_expression" and caller_key is not None:
            function: tree_sitter.Node | None = node.child_by_field_name("function")

            if function is not None and function.type == "identifier":
                extraction.calls.append(
                    CallSite(
                        caller_key=caller_key,
                        callee_name=_text(node=function),
                        file=rel,
                        line=node.start_point[0] + 1,
                    )
                )
        elif node.type == "preproc_include":
            target: str | None = _include_target(node, rel, corpus_root)

            if target is not None:
                extraction.includes.append(
                    IncludeEdge(
                        source_file=rel,
                        target=target,
                        line=node.start_point[0] + 1,
                    )
                )
        elif node.type in TYPE_SPECIFIERS:
            name_node: tree_sitter.Node | None = node.child_by_field_name("name")

            if name_node is not None:
                type_name: str = _text(node=name_node)
                extraction.types.append(
                    CType(
                        key=f"{rel}::{type_name}",
                        name=type_name,
                        kind=node.type.removesuffix("_specifier"),
                        file=rel,
                        line=node.start_point[0] + 1,
                    )
                )
        elif node.type == "type_definition":
            alias: str | None = _typedef_name(node)

            if alias is not None:
                extraction.types.append(
                    CType(
                        key=f"{rel}::{alias}",
                        name=alias,
                        kind="typedef",
                        file=rel,
                        line=node.start_point[0] + 1,
                    )
                )
        elif node.type == "preproc_def":
            object_macro: str | None = _macro_name(node)

            if object_macro is not None:
                extraction.macros.append(
                    Macro(
                        key=f"{rel}::{object_macro}",
                        name=object_macro,
                        file=rel,
                        line=node.start_point[0] + 1,
                        params=None,
                    )
                )
        elif node.type == "preproc_function_def":
            function_macro: str | None = _macro_name(node)
            parameters: tree_sitter.Node | None = node.child_by_field_name("parameters")

            if function_macro is not None:
                extraction.macros.append(
                    Macro(
                        key=f"{rel}::{function_macro}",
                        name=function_macro,
                        file=rel,
                        line=node.start_point[0] + 1,
                        params=_text(node=parameters)
                        if parameters is not None
                        else None,
                    )
                )

        for child in reversed(node.children):
            stack.append((child, caller_key))


def _text(node: tree_sitter.Node) -> str:
    """
    Get the text of a node, decoding it as UTF-8.

    Returns an empty string if the node has no text.
    """

    raw: bytes | None = node.text
    return raw.decode(encoding="utf-8", errors="replace") if raw is not None else ""


def _function_name(node: tree_sitter.Node) -> str | None:
    """
    Get the name of a function node.

    Returns None if the node is not a function node.
    """

    declarator: tree_sitter.Node | None = node.child_by_field_name("declarator")

    while declarator is not None and declarator.type != "function_declarator":
        declarator = declarator.child_by_field_name("declarator")

    if declarator is None:
        return

    name: tree_sitter.Node | None = declarator.child_by_field_name("declarator")

    while name is not None and name.type != "identifier":
        name: tree_sitter.Node | None = name.child_by_field_name("declarator")

    return _text(node=name) if name is not None else None


def _signature(node: tree_sitter.Node, source: bytes) -> str:
    """
    Get the signature of a function node.

    Returns an empty string if the node is not a function node.
    """

    body: tree_sitter.Node | None = node.child_by_field_name("body")
    end: int | None = body.start_byte if body is not None else node.end_byte

    return (
        source[node.start_byte : end].decode(encoding="utf-8", errors="replace").strip()
    )


def _is_static(node: tree_sitter.Node) -> bool:
    """
    Check if a function node is static.

    Returns True if the function is static, False otherwise.
    """

    return any(
        child.type == "storage_class_specifier" and _text(node=child) == "static"
        for child in node.children
    )


def _typedef_name(node: tree_sitter.Node) -> str | None:
    """
    Get the alias introduced by a ``type_definition`` node.
    """

    declarator: tree_sitter.Node | None = node.child_by_field_name("declarator")

    while declarator is not None and declarator.type not in {
        "type_identifier",
        "identifier",
    }:
        declarator = declarator.child_by_field_name("declarator")

    return _text(node=declarator) if declarator is not None else None


def _macro_name(node: tree_sitter.Node) -> str | None:
    """
    Get the name of a ``#define`` node.
    """

    name: tree_sitter.Node | None = node.child_by_field_name("name")
    return _text(node=name) if name is not None else None


def _unique(rows: list, key) -> list:
    """
    Drop rows whose key was already seen, preserving first-seen order.
    """

    seen: set = set()
    kept: list = []

    for row in rows:
        identity = key(row)

        if identity not in seen:
            seen.add(identity)
            kept.append(row)

    return kept


def _include_target(
    node: tree_sitter.Node, source_rel: str, corpus_root: Path
) -> str | None:
    """
    Get the target of an include node.

    Returns None if the node is not an include node.
    """

    path_node: tree_sitter.Node | None = node.child_by_field_name("path")

    if path_node is None:
        return None

    target: str = _text(node=path_node).strip('<>"')

    if not target:
        return None

    source_dir: Path = (corpus_root / source_rel).parent
    candidates: list[Path] = [source_dir / target]
    candidates.extend(corpus_root / root / target for root in ROOTS)
    candidates.append(corpus_root / target)

    corpus_abs: Path = corpus_root.resolve()

    for candidate in candidates:
        if not candidate.is_file():
            continue

        try:
            rel: str = candidate.resolve().relative_to(corpus_abs).as_posix()
        except ValueError:
            continue

        if is_covered(rel_path=rel):
            return rel

    return None
