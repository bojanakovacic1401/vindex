"""Versioned numeric dataset; no source code, repository names, or reviewer identities."""
from datetime import datetime, timezone
from pathlib import Path
import random
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from packages.ml.schema import FEATURE_SCHEMA_VERSION, LABEL_SCHEMA, vectorize
from packages.ml.storage import load_json, seal, unseal

DATASET_FORMAT = "vindex-dataset-v1"


class DatasetRow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    snapshot_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    repo_group: str = Field(pattern=r"^[0-9a-f]{64}$")
    captured_at: str = Field(max_length=40)
    labeled_at: str = Field(max_length=40)
    label: Literal["routine_review", "review_advised"]
    features: dict

    @field_validator("captured_at", "labeled_at")
    @classmethod
    def valid_timestamp(cls, value):
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError("Timestamp must include a timezone")
        return value

    @field_validator("features")
    @classmethod
    def valid_features(cls, features):
        vectorize(features)
        if features["python_files_analyzed"] <= 0:
            raise ValueError("Dataset rows require analyzed Python files")
        return features


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    format: Literal["vindex-dataset-v1"] = DATASET_FORMAT
    feature_schema: Literal["scan-features-v1"] = FEATURE_SCHEMA_VERSION
    label_schema: Literal["review-priority-v1"] = LABEL_SCHEMA
    source: Literal["manual_review", "synthetic_demo"]
    created_at: str
    license_note: str = Field(min_length=1, max_length=2000)
    seed: int | None = None
    rows: list[DatasetRow] = Field(min_length=1, max_length=20000)

    @model_validator(mode="after")
    def unique_snapshots(self):
        if len({row.snapshot_id for row in self.rows}) != len(self.rows):
            raise ValueError("Dataset contains duplicate PR snapshots")
        return self


def dataset_envelope(dataset: Dataset) -> dict:
    return seal(dataset.model_dump(mode="json"))


def load_dataset(path: Path) -> tuple[Dataset, str]:
    envelope = load_json(path)
    payload = unseal(envelope)
    return Dataset.model_validate(payload), envelope["sha256"]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def synthetic_dataset(seed: int = 42, groups: int = 18, rows_per_group: int = 16) -> Dataset:
    """Synthetic smoke-test data only. Label simulation is intentionally NOT actual reviews."""
    from packages.ml.storage import digest

    if not 6 <= groups <= 100 or not 4 <= rows_per_group <= 100:
        raise ValueError("Choose 6–100 groups and 4–100 rows per group")
    rng = random.Random(seed)
    stamp = "2026-01-01T00:00:00+00:00"
    rows = []
    for group in range(groups):
        group_bias = rng.uniform(-0.9, 0.9)
        for i in range(rows_per_group):
            files = rng.randint(1, 16)
            # Completed scans under the current analyzer have no skipped files.
            py = analyzed = files
            added = rng.randint(2, 600)
            deleted = rng.randint(0, 200)
            tests = rng.randint(0, files // 2)
            test_ratio = round(rng.uniform(0, 0.5), 6) if tests else 0.0
            rules = [rng.randint(0, 2) if rng.random() < 0.35 else 0 for _ in range(4)]
            # Match severities of the current Python rule set.
            high, medium, low, info = rules[0] + rules[1], rules[2] + rules[3], 0, 0
            # No deterministic label generated from a single feature.
            latent = -1.0 + 0.65 * high + 0.4 * medium + (added + deleted) / 480 - 2 * test_ratio + group_bias + rng.gauss(0, 1.4)
            label = "review_advised" if latent > 0.8 else "routine_review"
            features = {
                "files_changed": files, "files_listed": files, "files_omitted": 0,
                "python_files_changed": py, "python_files_analyzed": analyzed,
                "files_skipped": files - analyzed, "lines_added_listed": added,
                "lines_deleted_listed": deleted, "max_file_churn_listed": max((added + deleted + files - 1) // files, (added + deleted) // 2) if files > 1 else added + deleted,
                "test_files_changed_listed": tests, "test_line_ratio_listed": test_ratio,
                "scan_coverage_ratio": round(analyzed / files, 6), "high_findings": high,
                "medium_findings": medium, "low_findings": low, "info_findings": info,
                "unique_rules": sum(x > 0 for x in rules),
                **{f"rule_py{j:03d}_count": val for j, val in enumerate(rules, 1)},
            }
            rows.append(DatasetRow(
                snapshot_id=digest(["synthetic", seed, group, i]),
                repo_group=digest(["synthetic-group", seed, group]),
                captured_at=stamp, labeled_at=stamp, label=label, features=features,
            ))
    return Dataset(
        source="synthetic_demo", created_at=stamp, seed=seed,
        license_note="Generated numerical smoke-test fixtures; no real reviews or code; not evidence of predictive quality.",
        rows=rows,
    )
