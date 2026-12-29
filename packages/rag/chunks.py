"""Derive safe structural facts from already verified Python blobs.

Persist no source strings, names, comments, literals, or raw snippets.
"""
import ast
import bisect
from dataclasses import dataclass
from packages.analyzer.python_rules import MAX_AST_NODES, MAX_SOURCE_BYTES, MAX_SOURCE_LINES

CONTEXT_SCHEMA = "structural-context-v1"
MAX_CONTEXT_CHUNKS = 128


@dataclass(frozen=True)
class ContextChunk:
    kind: str
    start_line: int
    end_line: int
    changed_lines: int


def structural_chunks(source: str, added_lines: set[int]) -> list[ContextChunk]:
    if not added_lines or len(source) > MAX_SOURCE_BYTES or source.count("\n") + 1 > MAX_SOURCE_LINES:
        return []
    try:
        tree = ast.parse(source, mode="exec")
    except (SyntaxError, ValueError, RecursionError, MemoryError, OverflowError):
        return []
    changed = sorted(added_lines)
    line_count = len(source.splitlines()) or 1
    chunks = [ContextChunk("module", 1, line_count, len(changed))]
    candidates = set()
    for count, node in enumerate(ast.walk(tree), start=1):
        if count > MAX_AST_NODES:
            return []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start, end = node.lineno, node.end_lineno or node.lineno
            if not 1 <= start <= end <= line_count:
                continue
            hits = bisect.bisect_right(changed, end) - bisect.bisect_left(changed, start)
            if hits:
                kind = "class" if isinstance(node, ast.ClassDef) else "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"
                candidates.add(ContextChunk(kind, start, end, hits))
    # Prefer narrow changed regions. Module evidence remains a fallback.
    chunks.extend(sorted(candidates, key=lambda c: (c.end_line-c.start_line, c.start_line, c.kind))[:MAX_CONTEXT_CHUNKS-1])
    return chunks
