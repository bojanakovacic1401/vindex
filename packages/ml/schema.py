"""Shared, strictly ordered model inputs; inference and training use the same schema."""
import math

from packages.ml.features import FEATURE_SCHEMA_VERSION

LABEL_SCHEMA = "review-priority-v1"
LABELS = ("routine_review", "review_advised")
FEATURE_NAMES = (
    "files_changed", "files_listed", "files_omitted", "python_files_changed",
    "python_files_analyzed", "files_skipped", "lines_added_listed",
    "lines_deleted_listed", "max_file_churn_listed", "test_files_changed_listed",
    "test_line_ratio_listed", "scan_coverage_ratio", "high_findings",
    "medium_findings", "low_findings", "info_findings", "unique_rules",
    "rule_py001_count", "rule_py002_count", "rule_py003_count", "rule_py004_count",
)
RATIOS = {"test_line_ratio_listed", "scan_coverage_ratio"}


def vectorize(features: dict) -> list[float]:
    if not isinstance(features, dict) or set(features) != set(FEATURE_NAMES):
        raise ValueError("Missing or unexpected features for " + FEATURE_SCHEMA_VERSION)
    vector = []
    for name in FEATURE_NAMES:
        value = features[name]
        if type(value) not in (int, float) or not 0 <= value <= 1_000_000_000 or not math.isfinite(value):
            raise ValueError(f"Invalid numeric feature: {name}")
        if name in RATIOS:
            if value > 1:
                raise ValueError(f"Invalid ratio: {name}")
        elif value != int(value):
            raise ValueError(f"Expected integer count: {name}")
        vector.append(float(value))
    return vector
