"""
ir.py
Typed intermediate representation produced by the extractor.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FileInfo:
    path: str
    lines: int
    root: str


@dataclass(frozen=True)
class CFunc:
    key: str
    name: str
    signature: str
    file: str
    line: int
    end_line: int
    is_static: bool


@dataclass(frozen=True)
class CallSite:
    caller_key: str
    callee_name: str
    file: str
    line: int


@dataclass(frozen=True)
class IncludeEdge:
    source_file: str
    target: str
    line: int


@dataclass(frozen=True)
class CType:
    key: str
    name: str
    kind: str
    file: str
    line: int


@dataclass(frozen=True)
class Macro:
    key: str
    name: str
    file: str
    line: int
    params: str | None


@dataclass
class Extraction:
    """Everything one or more files contribute to the graph."""

    files: list[FileInfo] = field(default_factory=list)
    functions: list[CFunc] = field(default_factory=list)
    calls: list[CallSite] = field(default_factory=list)
    includes: list[IncludeEdge] = field(default_factory=list)
    types: list[CType] = field(default_factory=list)
    macros: list[Macro] = field(default_factory=list)
    parse_errors: list[tuple[str, str]] = field(default_factory=list)

    def merge(self, other: Extraction) -> None:
        """Append ``other``'s rows to this extraction, preserving order."""

        self.files.extend(other.files)
        self.functions.extend(other.functions)
        self.calls.extend(other.calls)
        self.includes.extend(other.includes)
        self.types.extend(other.types)
        self.macros.extend(other.macros)
        self.parse_errors.extend(other.parse_errors)
