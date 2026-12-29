"""Validated JSON logistic model artifact and dependency-free inference."""
import math
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from packages.ml.schema import FEATURE_NAMES, FEATURE_SCHEMA_VERSION, LABEL_SCHEMA, vectorize
from packages.ml.storage import load_json, unseal

MODEL_FORMAT = "vindex-logistic-v1"


class LogisticArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    format: Literal["vindex-logistic-v1"] = MODEL_FORMAT
    feature_schema: Literal["scan-features-v1"] = FEATURE_SCHEMA_VERSION
    label_schema: Literal["review-priority-v1"] = LABEL_SCHEMA
    source: Literal["manual_review", "synthetic_demo"]
    dataset_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    feature_names: list[str]
    created_at: str
    seed: int
    sklearn_version: str
    git_commit: str | None
    git_dirty: bool | None
    threshold: float = Field(gt=0, lt=1)
    # StandardScaler + binary LogisticRegression weights (class 1 = review_advised).
    means: list[float]
    scales: list[float]
    coefficients: list[float]
    intercept: float
    report: dict

    @model_validator(mode="after")
    def compatible_parameters(self):
        if tuple(self.feature_names) != FEATURE_NAMES:
            raise ValueError("Model feature order is incompatible")
        if any(len(values) != len(FEATURE_NAMES) for values in (self.means, self.scales, self.coefficients)):
            raise ValueError("Incompatible model dimensions")
        if any(x <= 0 for x in self.scales):
            raise ValueError("Scaler must have positive scales")
        return self


def load_model(path: Path) -> tuple[LogisticArtifact, str]:
    envelope = load_json(path)
    payload = unseal(envelope)
    model = LogisticArtifact.model_validate(payload)
    return model, envelope["sha256"]


def sigmoid(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("Non-finite model output")
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-value))
    exp_value = math.exp(value)
    return exp_value / (1.0 + exp_value)


def predict(model: LogisticArtifact, features: dict) -> dict:
    vector = vectorize(features)
    contributions = [
        weight * ((value - mean) / scale)
        for value, mean, scale, weight in zip(vector, model.means, model.scales, model.coefficients)
    ]
    score = sigmoid(model.intercept + sum(contributions))
    explanation = sorted(
        [
            {"feature": name, "value": value, "logit_contribution": contribution}
            for name, value, contribution in zip(FEATURE_NAMES, vector, contributions)
        ],
        key=lambda item: (-abs(item["logit_contribution"]), item["feature"]),
    )
    return {
        "risk_score": score,
        "threshold": model.threshold,
        "classification": "review_advised" if score >= model.threshold else "routine_review",
        "intercept": model.intercept,
        "contributions": explanation,
        "is_calibrated": False,
    }
