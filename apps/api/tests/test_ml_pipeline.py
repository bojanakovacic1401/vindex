import copy
import math

import pytest

from packages.ml.dataset import Dataset, dataset_envelope, load_dataset, synthetic_dataset
from packages.ml.features import extract_features
from packages.ml.model import LogisticArtifact, load_model, predict
from packages.ml.schema import FEATURE_NAMES, vectorize
from packages.ml.storage import load_json, seal, write_json
from packages.ml.train import group_split, train


def demo():
    return synthetic_dataset(seed=42)


@pytest.fixture(scope="module")
def fitted_demo():
    pytest.importorskip("sklearn")
    ds = demo()
    return ds, train(ds, dataset_envelope(ds)["sha256"], allow_demo=True)


def test_feature_order_matches_extractor():
    assert tuple(extract_features([], 0)) == FEATURE_NAMES


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, True, "1", 0.5])
def test_invalid_count_rejected(bad):
    f = dict(demo().rows[0].features)
    f["files_changed"] = bad
    with pytest.raises(ValueError):
        vectorize(f)


def test_dataset_reproducible_and_valid(tmp_path):
    first, second = dataset_envelope(demo()), dataset_envelope(demo())
    assert first == second
    ds_file = tmp_path / "sample.json"
    write_json(ds_file, first)
    restored, sha = load_dataset(ds_file)
    assert restored.source == "synthetic_demo"
    assert len(restored.rows) == 288
    assert sha == first["sha256"]
    assert all(r.features["scan_coverage_ratio"] == 1.0 for r in restored.rows)
    with pytest.raises(FileExistsError):
        write_json(ds_file, second)
    bad = copy.deepcopy(first)
    bad["payload"]["rows"][0]["label"] = "review_advised" if bad["payload"]["rows"][0]["label"] == "routine_review" else "routine_review"
    write_json(ds_file, bad, overwrite=True)
    with pytest.raises(ValueError, match="checksum"):
        load_dataset(ds_file)


def test_duplicate_snapshots_rejected():
    ds = demo().model_dump()
    ds["rows"].append(ds["rows"][0])
    with pytest.raises(ValueError, match="duplicate"):
        Dataset.model_validate(ds)


def test_group_split_disjoint_and_seeded():
    ds = demo()
    first = group_split(ds, 42)
    assert first == group_split(ds, 42)
    groups = [{ds.rows[i].repo_group for i in indices} for indices in first.values()]
    assert all(not a.intersection(b) for i, a in enumerate(groups) for b in groups[i + 1:])
    assert sorted(i for part in first.values() for i in part) == list(range(len(ds.rows)))
    assert all(len({ds.rows[i].label for i in part}) == 2 for part in first.values())


def test_small_and_one_class_dataset_rejected():
    ds = demo()
    smaller = ds.model_copy(update={"rows": ds.rows[:20]})
    with pytest.raises(ValueError, match="at least 30"):
        group_split(smaller, 42)
    single = ds.model_copy(update={"rows": [r.model_copy(update={"label": "routine_review"}) for r in ds.rows]})
    with pytest.raises(ValueError, match="both classes"):
        group_split(single, 42)


def test_synthetic_training_requires_explicit_allow():
    pytest.importorskip("sklearn")
    ds = demo()
    with pytest.raises(ValueError, match="--allow-demo"):
        train(ds, dataset_envelope(ds)["sha256"])


def test_report_has_validation_threshold_and_holdout_baselines(fitted_demo):
    ds, envelope = fitted_demo
    report = envelope["payload"]["report"]
    assert report["threshold_selected_on"] == "validation"
    holdout = report["holdout_metrics"]
    assert holdout["samples"] == report["split"]["test"]["samples"]
    assert sum(map(sum, holdout["confusion_matrix"])) == holdout["samples"]
    assert set(report["baselines_holdout"]) == {"majority", "fixed_heuristic"}
    assert report["is_calibrated"] is False
    assert any("SYNTHETIC DEMO" in text for text in report["limitations"])
    assert len(report["holdout_groups"]) == len(report["split"]["test"]["repo_groups"])


def test_serialized_inference_matches_sklearn(fitted_demo, tmp_path):
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler

    ds, envelope = fitted_demo
    path = tmp_path / "model.json"
    write_json(path, envelope)
    model, version = load_model(path)
    assert version == envelope["sha256"]
    parts = group_split(ds, 42)
    x = np.asarray([vectorize(row.features) for row in ds.rows])
    y = np.asarray([int(row.label == "review_advised") for row in ds.rows])
    indices = parts["train"]
    scaler = StandardScaler().fit(x[indices])
    estimator = LogisticRegression(class_weight="balanced", solver="lbfgs", max_iter=2000, random_state=42)
    estimator.fit(scaler.transform(x[indices]), y[indices])
    for i in parts["test"]:
        actual = predict(model, ds.rows[i].features)
        expected = estimator.predict_proba(scaler.transform(x[i:i + 1]))[0, 1]
        assert actual["risk_score"] == pytest.approx(expected, abs=1e-10)
        assert len(actual["contributions"]) == 21
        assert actual["classification"] == ("review_advised" if expected >= model.threshold else "routine_review")
        logit = actual["intercept"] + sum(c["logit_contribution"] for c in actual["contributions"])
        assert actual["risk_score"] == pytest.approx(1 / (1 + math.exp(-logit)))


def test_corrupt_and_mismatched_model_rejected(fitted_demo, tmp_path):
    _, envelope = fitted_demo
    bad = copy.deepcopy(envelope["payload"])
    path = tmp_path / "broken.json"
    bad["scales"][0] = 0.0
    write_json(path, seal(bad))
    with pytest.raises(ValueError, match="positive"):
        load_model(path)
    bad = copy.deepcopy(envelope["payload"])
    bad["feature_names"].reverse()
    write_json(path, seal(bad), overwrite=True)
    with pytest.raises(ValueError, match="feature order"):
        load_model(path)
