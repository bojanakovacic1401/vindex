"""Reproducible grouped holdout, baseline comparison, and logistic model fitting."""
import random
import subprocess

from packages.ml.dataset import Dataset, utc_now
from packages.ml.model import LogisticArtifact
from packages.ml.schema import FEATURE_NAMES, LABELS, vectorize
from packages.ml.storage import seal


def group_split(dataset: Dataset, seed: int) -> dict[str, list[int]]:
    """Split by disjoint repository groups BEFORE scaling and fitting.

    Search for a split containing both classes in every partition (stratification
    only; scores are never consulted). Refuse undersized/impossible datasets.
    """
    groups = sorted({row.repo_group for row in dataset.rows})
    if len(dataset.rows) < 30 or len(groups) < 6:
        raise ValueError("Training needs at least 30 labeled snapshots from 6 distinct repositories; target 50–100+.")
    by_group = {group: [] for group in groups}
    for index, row in enumerate(dataset.rows):
        by_group[row.repo_group].append(index)
    held = max(1, round(0.15 * len(groups)))
    rng = random.Random(seed)
    for _ in range(512):
        order = list(groups)
        rng.shuffle(order)
        groups_by_split = {
            "train": order[2 * held:], "validation": order[:held], "test": order[held:2 * held],
        }
        parts = {
            name: sorted(i for group in chosen for i in by_group[group])
            for name, chosen in groups_by_split.items()
        }
        if all({dataset.rows[i].label for i in part} == set(LABELS) for part in parts.values()):
            return parts
    raise ValueError("Could not create a repository-disjoint split with both classes in each partition. Collect more diverse labels.")


def git_metadata():
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=2, check=True,
        ).stdout.strip()
        dirty = bool(subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True, timeout=2, check=True,
        ).stdout.strip())
        return sha, dirty
    except (OSError, subprocess.SubprocessError):
        return None, None


def evaluate(y, scores, predictions):
    import numpy as np
    from sklearn.metrics import (
        accuracy_score, average_precision_score, brier_score_loss, confusion_matrix,
        precision_recall_fscore_support, roc_auc_score,
    )
    y = np.asarray(y)
    scores = np.asarray(scores, dtype=float)
    predictions = np.asarray(predictions)
    precision, recall, f1, support = precision_recall_fscore_support(
        y, predictions, labels=[0, 1], zero_division=0,
    )
    classes = {
        label: {
            "precision": float(precision[i]), "recall": float(recall[i]),
            "f1": float(f1[i]), "support": int(support[i]),
        } for i, label in enumerate(LABELS)
    }
    both = len(set(y.tolist())) == 2
    return {
        "samples": int(len(y)), "positive_prevalence": float(np.mean(y)),
        "accuracy": float(accuracy_score(y, predictions)), "macro_f1": float(np.mean(f1)),
        "classes": classes, "confusion_matrix": confusion_matrix(y, predictions, labels=[0, 1]).tolist(),
        "pr_auc_average_precision": float(average_precision_score(y, scores)) if both else None,
        "roc_auc": float(roc_auc_score(y, scores)) if both else None,
        "brier_score": float(brier_score_loss(y, scores)),
    }


def calibration_bins(y, scores):
    bins = []
    for i in range(5):
        low, high = i / 5, (i + 1) / 5
        indices = [j for j, p in enumerate(scores) if low <= p and (p < high or (i == 4 and p <= 1))]
        if indices:
            bins.append({
                "range": [low, high], "samples": len(indices),
                "mean_score": float(sum(scores[j] for j in indices) / len(indices)),
                "positive_fraction": float(sum(y[j] for j in indices) / len(indices)),
            })
    return bins


def heuristic(row):
    f = row.features
    return int(f["high_findings"] > 0 or f["medium_findings"] >= 2 or
               f["lines_added_listed"] + f["lines_deleted_listed"] >= 300)


def train(dataset: Dataset, dataset_hash: str, *, seed: int = 42, allow_demo: bool = False) -> dict:
    import numpy as np
    import sklearn
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import f1_score
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    if dataset.source == "synthetic_demo" and not allow_demo:
        raise ValueError("Synthetic dataset requires --allow-demo; it is not a real evaluation.")
    from packages.ml.dataset import dataset_envelope
    if dataset_envelope(dataset)["sha256"] != dataset_hash:
        raise ValueError("Dataset hash does not match supplied dataset")
    parts = group_split(dataset, seed)
    x = np.asarray([vectorize(row.features) for row in dataset.rows], dtype=float)
    y = np.asarray([int(row.label == "review_advised") for row in dataset.rows], dtype=int)
    tr, va, te = (parts[name] for name in ("train", "validation", "test"))

    pipeline = Pipeline([
        ("scaler", StandardScaler()),
        ("classifier", LogisticRegression(class_weight="balanced", solver="lbfgs", max_iter=2000, random_state=seed)),
    ])
    pipeline.fit(x[tr], y[tr])
    val_scores = pipeline.predict_proba(x[va])[:, 1]
    # Fixed candidate grid; choose threshold on validation ONLY.
    grid = [i / 100 for i in range(20, 81, 5)]
    threshold = max(grid, key=lambda t: (
        f1_score(y[va], val_scores >= t, average="macro", labels=[0, 1], zero_division=0),
        -abs(t - 0.5), -t,
    ))

    val_metrics = evaluate(y[va], val_scores, val_scores >= threshold)
    test_scores = pipeline.predict_proba(x[te])[:, 1]
    test_pred = test_scores >= threshold

    # Baselines use only the development set or a frozen heuristic.
    majority_rate = float(np.mean(y[tr]))
    majority = int(majority_rate >= 0.5)
    heur = np.asarray([heuristic(dataset.rows[i]) for i in te], dtype=float)
    holdout_groups = sorted({dataset.rows[i].repo_group for i in te})
    group_results = []
    for group in holdout_groups:
        idx = [j for j, i in enumerate(te) if dataset.rows[i].repo_group == group]
        group_results.append({
            "repo_group": group, "metrics": evaluate(y[te][idx], test_scores[idx], test_pred[idx]),
        })

    git_commit, git_dirty = git_metadata()
    report = {
        "target": "Extra human review recommended vs routine review",
        "scope": "Observed changed Python files with completed scans; advisory only",
        "source": dataset.source, "license_note": dataset.license_note,
        "dataset_rows": len(dataset.rows), "repository_groups": len({r.repo_group for r in dataset.rows}),
        "split": {
            part: {"samples": len(indices), "positive": int(sum(y[indices])),
                   "repo_groups": sorted({dataset.rows[i].repo_group for i in indices})}
            for part, indices in parts.items()
        },
        "threshold_selected_on": "validation",
        "validation_metrics": val_metrics,
        "holdout_metrics": evaluate(y[te], test_scores, test_pred),
        "baselines_holdout": {
            "majority": evaluate(y[te], [majority_rate] * len(te), [majority] * len(te)),
            "fixed_heuristic": evaluate(y[te], heur, heur.astype(int)),
        },
        "holdout_calibration_bins": calibration_bins(y[te], test_scores),
        "holdout_groups": group_results,
        "is_calibrated": False,
        "limitations": [
            "Score is not a calibrated defect probability and cannot replace a human reviewer.",
            "Manual labels reflect reviewer judgment, not confirmed future defects.",
            "Repository split prevents the same repository crossing partitions; forks and copied code may remain correlated.",
            "Small or unrepresentative labeled datasets produce unstable estimates. Repeated holdout inspection invalidates independence.",
            "Only observed Python changes are represented; unsupported or skipped files may hide risks.",
        ] + (["SYNTHETIC DEMO: metrics validate the software pipeline only, not real predictive quality."]
             if dataset.source == "synthetic_demo" else []),
    }
    scaler = pipeline.named_steps["scaler"]
    classifier = pipeline.named_steps["classifier"]
    artifact = LogisticArtifact(
        source=dataset.source, dataset_sha256=dataset_hash, created_at=utc_now(),
        feature_names=list(FEATURE_NAMES), seed=seed, sklearn_version=sklearn.__version__,
        git_commit=git_commit, git_dirty=git_dirty, threshold=float(threshold),
        means=scaler.mean_.tolist(), scales=scaler.scale_.tolist(),
        coefficients=classifier.coef_[0].tolist(), intercept=float(classifier.intercept_[0]),
        report=report,
    )
    return seal(artifact.model_dump(mode="json"))
