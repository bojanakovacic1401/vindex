"""One explicitly configured local artifact. No upload or remote deserialization."""
from pathlib import Path

from app.core.config import PROJECT_ROOT, settings
from app.core.errors import ApiError
from packages.ml.model import load_model, predict


def configured_path() -> Path:
    path = Path(settings.ml_model_path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def active_model():
    try:
        model, version = load_model(configured_path())
    except FileNotFoundError:
        raise ApiError(503, "model_unavailable", "No configured trained model artifact. Train or select one locally.") from None
    except (OSError, ValueError, TypeError, OverflowError, RecursionError):
        raise ApiError(503, "invalid_model", "Configured model artifact failed validation.") from None
    if model.source == "synthetic_demo" and not settings.ml_allow_demo_model:
        raise ApiError(503, "demo_model_disabled", "Synthetic model is disabled; explicitly enable demo mode for demonstration.")
    return model, version


def model_card(model, version):
    return {
        "model_version": version, "algorithm": "standardized_logistic_regression",
        "feature_schema": model.feature_schema, "label_schema": model.label_schema,
        "feature_names": model.feature_names, "source": model.source,
        "is_demo": model.source == "synthetic_demo", "dataset_sha256": model.dataset_sha256,
        "created_at": model.created_at, "seed": model.seed,
        "threshold": model.threshold, "sklearn_version": model.sklearn_version,
        "git_commit": model.git_commit, "git_dirty": model.git_dirty, "report": model.report,
    }


def score_scan(scan, features):
    model, version = active_model()
    try:
        result = predict(model, features.features)
    except (ValueError, OverflowError):
        raise ApiError(409, "prediction_unavailable", "Model cannot score this feature vector.") from None
    coverage = features.features["scan_coverage_ratio"]
    warnings = ["Advisory score only; not a calibrated probability of bugs or a security guarantee."]
    if model.source == "synthetic_demo":
        warnings.append("SYNTHETIC DEMO — not evidence of real prediction quality; do not use for review decisions.")
    if coverage < 1.0:
        warnings.append("Some changed files were not analyzed; the score only describes observed features.")
    return {
        "scan_id": scan.id, "model_version": version, "feature_schema": features.schema_version,
        "source": model.source, "is_demo": model.source == "synthetic_demo",
        "coverage_ratio": coverage, "warnings": warnings, **result,
    }
