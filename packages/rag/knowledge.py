"""Original, versioned, advisory guidance. Not a third-party code corpus."""
from dataclasses import dataclass
import re
import math
from collections import Counter

KNOWLEDGE_VERSION = "review-guidance-v1"


@dataclass(frozen=True)
class Guidance:
    rule_id: str
    title: str
    text: str
    check: str
    test: str


GUIDANCE = (
    Guidance("PY-001", "Dynamic evaluation",
             "Dynamic evaluation of strings can create unexpected execution paths when the input is not fully controlled. The AST heuristic alone cannot establish whether input is attacker-controlled.",
             "Trace the input origin and replace dynamic evaluation with explicit parsing or a constrained dispatch table when possible.",
             "Check valid, malformed and unexpected inputs and assert that rejected input cannot invoke unintended behavior."),
    Guidance("PY-002", "Hard-coded credential-like value",
             "A string assigned to a credential-like variable may represent a secret or a harmless placeholder. The analyzer never retains the literal value.",
             "Verify whether the string is a real credential. If so, remove it from source, rotate it through the authorized credential owner, and load it from protected configuration.",
             "Test application startup with required configuration present and missing; confirm sensitive values are not included in logs."),
    Guidance("PY-003", "Broad or ignored exception",
             "A broad exception handler or silently ignored exception can conceal failures or allow an inconsistent result. Broad handlers may be intentional at a documented boundary.",
             "Identify expected exception types, define explicit error handling and ensure a failed operation cannot appear successful.",
             "Simulate an expected failure and an unexpected failure; verify the error is surfaced or handled according to the documented contract."),
    Guidance("PY-004", "High control-flow complexity",
             "A changed function exceeded the configured branch-complexity heuristic. This is a maintainability signal, not proof of a defect.",
             "Consider extracting coherent operations, clarifying conditions and preserving behavior with focused tests.",
             "Cover normal, boundary and failure branches; confirm any refactor preserves observable behavior."),
)
TECHNICAL = Guidance("GENERIC", "Human verification",
                    "Static findings describe an observed pattern, not a confirmed vulnerability or defect.",
                    "Inspect the exact snapshot and surrounding behavior before changing code.",
                    "Add a targeted regression test for the behavior being reviewed.")


def tokens(text: str):
    return re.findall(r"[a-z0-9]+", text.lower())[:1024]


def retrieve_guidance(rule_id: str, query: str) -> tuple[Guidance, float]:
    """Small BM25-style corpus retrieval with exact rule priority."""
    docs = [tokens(" ".join((d.rule_id,d.title,d.text,d.check,d.test))) for d in GUIDANCE]
    q = set(tokens(query+" "+rule_id))
    average = sum(map(len,docs))/len(docs)
    scores = []
    for guidance, words in zip(GUIDANCE,docs):
        counts = Counter(words)
        score = 0.0
        for term in q:
            tf = counts.get(term,0)
            if tf:
                df = sum(term in doc for doc in docs)
                idf = math.log(1+(len(docs)-df+0.5)/(df+0.5))
                score += idf * tf * 2.2/(tf+1.2*(0.25+0.75*len(words)/average))
        if guidance.rule_id == rule_id:
            score += 100.0
        scores.append((guidance,score))
    best = max(scores,key=lambda item:item[1])
    # Do not apply unrelated rule guidance even if lexical match is strong.
    return best if best[0].rule_id == rule_id else (TECHNICAL,0.0)
