"""Versioned, numeric-only scan features, not labels or a trained model."""
from collections import Counter
from pathlib import PurePosixPath

FEATURE_SCHEMA_VERSION = "scan-features-v1"


def is_test_path(path: str) -> bool:
    item = PurePosixPath(path.lower())
    return (
        "tests" in item.parts
        or "test" in item.parts
        or item.name.startswith("test_")
        or item.name.endswith("_test.py")
    )


def extract_features(files, omitted: int) -> dict[str, int | float]:
    """All counts derive from the observed scan, without code text or identifiers."""
    analyzed = [file for file in files if file.state == "analyzed"]
    python_files = [file for file in files if file.language == "python"]
    test_files = [file for file in files if is_test_path(file.path)]
    findings = [finding for file in analyzed for finding in file.findings]
    severity = Counter(item.severity for item in findings)
    rule_counts = Counter(item.rule_id for item in findings)
    total = len(files) + omitted
    touched_lines = sum(file.additions + file.deletions for file in files)
    test_lines = sum(file.additions + file.deletions for file in test_files)
    return {
        "files_changed": total,
        "files_listed": len(files),
        "files_omitted": omitted,
        "python_files_changed": len(python_files),
        "python_files_analyzed": len(analyzed),
        "files_skipped": total - len(analyzed),
        "lines_added_listed": sum(file.additions for file in files),
        "lines_deleted_listed": sum(file.deletions for file in files),
        "max_file_churn_listed": max((file.additions + file.deletions for file in files), default=0),
        "test_files_changed_listed": len(test_files),
        "test_line_ratio_listed": round(test_lines / touched_lines, 6) if touched_lines else 0.0,
        "scan_coverage_ratio": round(len(analyzed) / total, 6) if total else 0.0,
        "high_findings": severity["high"],
        "medium_findings": severity["medium"],
        "low_findings": severity["low"],
        "info_findings": severity["info"],
        "unique_rules": len(rule_counts),
        "rule_py001_count": rule_counts["PY-001"],
        "rule_py002_count": rule_counts["PY-002"],
        "rule_py003_count": rule_counts["PY-003"],
        "rule_py004_count": rule_counts["PY-004"],
    }
