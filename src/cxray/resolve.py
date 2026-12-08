"""
resolve.py
Resolve call sites inside the corpus and mint external symbols.
"""

from dataclasses import dataclass

from cxray.ir import CFunc, Extraction


@dataclass(frozen=True)
class CallEdge:
    src_key: str
    dst_key: str
    line: int
    ambiguous: bool = False


@dataclass(frozen=True)
class ExternalCall:
    src_key: str
    name: str
    line: int


def resolve(extraction: Extraction) -> tuple[list[CallEdge], list[ExternalCall]]:
    """
    Resolve function calls in the extraction.

    A callee resolves to definitions in the caller's own file first; static
    definitions elsewhere are invisible. When no definition matches the call
    becomes an external symbol, and when several match every candidate gets
    an edge flagged as ambiguous rather than a silent pick.
    """

    by_name: dict[str, list[CFunc]] = {}

    for func in extraction.functions:
        by_name.setdefault(func.name, []).append(func)

    edges: list[CallEdge] = []
    externals: list[ExternalCall] = []
    seen: set[tuple[str, str, int]] = set()

    for call in extraction.calls:
        candidates: list[CFunc] = by_name.get(call.callee_name, [])
        local: list[CFunc] = [func for func in candidates if func.file == call.file]
        chosen: list[CFunc] = local or [
            func for func in candidates if not func.is_static
        ]

        if not chosen:
            externals.append(
                ExternalCall(
                    src_key=call.caller_key, name=call.callee_name, line=call.line
                )
            )
            continue

        for target in chosen:
            triple: tuple[str, str, int] = (call.caller_key, target.key, call.line)

            if triple in seen:
                continue

            seen.add(triple)
            edges.append(
                CallEdge(
                    src_key=call.caller_key,
                    dst_key=target.key,
                    line=call.line,
                    ambiguous=len(chosen) > 1,
                )
            )

    return edges, externals
