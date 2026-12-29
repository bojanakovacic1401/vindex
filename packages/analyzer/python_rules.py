"""Deterministic, intentionally conservative Python AST heuristics.

Never import, compile for execution, evaluate or run the analyzed source.
Messages are constant and never contain literal values from the repository.
"""
import ast
import bisect
import io
import re
import tokenize
from dataclasses import dataclass


RULESET_VERSION = "python-ast-v1"
MAX_SOURCE_BYTES = 256 * 1024
MAX_SOURCE_LINES = 5_000
MAX_AST_NODES = 35_000
MAX_FINDINGS = 250
COMPLEXITY_THRESHOLD = 10

SECRET_NAME = re.compile(
    r"(?:^|_)(?:password|passwd|api_key|apikey|secret|access_token|auth_token|private_key|client_secret|token)$",
    re.IGNORECASE,
)
PLACEHOLDER = re.compile(
    r"(?:^\s*$|^(?:example|placeholder|changeme|dummy|test|your[_ -]|replace[_ -]|<|\$\{|\*+))",
    re.IGNORECASE,
)


class AnalysisError(ValueError):
    pass


@dataclass(frozen=True)
class Candidate:
    rule_id: str
    severity: str
    category: str
    start_line: int
    end_line: int
    message: str


def decode_source(raw: bytes) -> str:
    if len(raw) > MAX_SOURCE_BYTES or b"\x00" in raw:
        raise AnalysisError("source_too_large_or_binary")
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        source = raw.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
    except (SyntaxError, UnicodeError, LookupError):
        raise AnalysisError("source_encoding_invalid") from None
    if source.count("\n") + 1 > MAX_SOURCE_LINES:
        raise AnalysisError("source_line_limit")
    return source


def _assign_names(target):
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Attribute):
        return [target.attr]
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for child in target.elts for name in _assign_names(child)]
    return []


def _complexity(function: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    score = 1
    stack = list(function.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(node, (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler)):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += max(0, len(node.values) - 1)
        elif isinstance(node, ast.comprehension):
            score += 1 + len(node.ifs)
        elif isinstance(node, ast.Match):
            score += max(0, len(node.cases) - 1)
        stack.extend(ast.iter_child_nodes(node))
    return score


def analyze_python(source: str, added_lines: set[int]) -> list[Candidate]:
    """Report candidates only when their AST range intersects an added line."""
    if len(source) > MAX_SOURCE_BYTES or source.count("\n") + 1 > MAX_SOURCE_LINES:
        raise AnalysisError("source_limit")
    if not added_lines:
        return []
    try:
        tree = ast.parse(source, mode="exec")
    except (SyntaxError, ValueError, RecursionError, MemoryError, OverflowError):
        raise AnalysisError("python_parse_error") from None

    nodes = []
    for node in ast.walk(tree):
        nodes.append(node)
        if len(nodes) > MAX_AST_NODES:
            raise AnalysisError("ast_node_limit")
    changed = sorted(added_lines)
    findings: list[Candidate] = []

    def emit(node, rule_id, severity, category, message):
        start = getattr(node, "lineno", None)
        end = getattr(node, "end_lineno", None) or start
        if start is None:
            return
        index = bisect.bisect_left(changed, start)
        if index >= len(changed) or changed[index] > end:
            return
        findings.append(Candidate(rule_id, severity, category, start, end, message))
        if len(findings) > MAX_FINDINGS:
            raise AnalysisError("finding_limit")

    for node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"eval", "exec"}:
                emit(node, "PY-001", "high", "security",
                     "Dynamic evaluation or execution detected. Review the input and necessity; this is a heuristic.")

        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                literal = value.value
                if len(literal.strip()) >= 4 and not PLACEHOLDER.search(literal):
                    if any(SECRET_NAME.search(name) for t in targets for name in _assign_names(t)):
                        emit(node, "PY-002", "high", "secrets",
                             "Credential-like variable contains a hard-coded string. Review configuration; value redacted.")

        if isinstance(node, ast.ExceptHandler):
            broad = node.type is None or (
                isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"}
            )
            if broad or (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
                emit(node, "PY-003", "medium", "error_handling",
                     "Broad exception handler or silently ignored error. Review the failure path.")

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _complexity(node) > COMPLEXITY_THRESHOLD:
                emit(node, "PY-004", "medium", "maintainability",
                     "Changed function exceeds the configured complexity threshold. Consider simplifying its control flow.")

    return sorted(set(findings), key=lambda item: (item.start_line, item.end_line, item.rule_id))
