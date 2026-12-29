from uuid import UUID, uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.datasets import build_dataset
from packages.ml.dataset import dataset_envelope, synthetic_dataset
from packages.ml.storage import write_json
from packages.ml.train import train
from test_scanner import scan_setup  # noqa: F401


def complete(client, payload):
    result = client.post("/api/v1/scans", json=payload)
    assert result.status_code == 202, result.text
    data = result.json()
    assert data["status"] == "completed"
    return data["id"]


def label(client, scan_id, value):
    return client.put(f"/api/v1/scans/{scan_id}/label", json={"label": value, "reviewed_independently": True})


@pytest.fixture
def demo_model(tmp_path, monkeypatch):
    pytest.importorskip("sklearn")
    data = synthetic_dataset()
    envelope = train(data, dataset_envelope(data)["sha256"], allow_demo=True)
    path = tmp_path / "demo-model.json"
    write_json(path, envelope)
    monkeypatch.setattr(settings, "ml_model_path", path)
    monkeypatch.setattr(settings, "ml_allow_demo_model", False)
    return envelope


def test_label_lifecycle_and_summary(client, scan_setup):
    payload, _ = scan_setup
    scan_id = complete(client, payload)
    assert client.get(f"/api/v1/scans/{scan_id}/label").status_code == 404
    assert client.put(f"/api/v1/scans/{scan_id}/label", json={"label": "review_advised"}).status_code == 422
    response = label(client, scan_id, "review_advised")
    assert response.status_code == 200
    assert response.json()["rubric_version"] == "review-priority-v1"
    assert label(client, scan_id, "uncertain").status_code == 200
    result = client.get("/api/v1/ml/dataset/summary").json()
    assert result["eligible_scans"] == 1
    assert result["labels"]["uncertain"] == 1
    assert result["unlabeled_scans"] == 0
    assert client.delete(f"/api/v1/scans/{scan_id}/label").status_code == 204
    assert client.get("/api/v1/ml/dataset/summary").json()["unlabeled_scans"] == 1


def test_export_authorized_snapshot_dedup_and_uncertain(client, scan_setup, db_engine):
    payload, _ = scan_setup
    scan_a = complete(client, payload)
    scan_b = complete(client, {**payload, "max_python_files": 3})
    assert label(client, scan_a, "review_advised").status_code == 200
    assert label(client, scan_b, "review_advised").status_code == 200
    with Session(db_engine) as db:
        with pytest.raises(ValueError, match="Explicitly select"):
            build_dataset(db, [], "Own repo")
        ds = build_dataset(db, [UUID(payload["repo_id"])], "Owner authorized local experiment.")
        assert ds.source == "manual_review" and len(ds.rows) == 1
        encoded = ds.model_dump_json()
        assert payload["repo_id"] not in encoded and scan_a not in encoded
        assert "synthetic-only-fixture" not in encoded and "review.py" not in encoded
    assert label(client, scan_b, "routine_review").status_code == 200
    with Session(db_engine) as db:
        with pytest.raises(ValueError, match="Conflicting"):
            build_dataset(db, [UUID(payload["repo_id"])], "Own repo")
    assert label(client, scan_b, "uncertain").status_code == 200
    with Session(db_engine) as db:
        assert len(build_dataset(db, [UUID(payload["repo_id"])], "Own repo").rows) == 1


def test_partial_scan_cannot_be_labeled_or_scored(client, scan_setup):
    payload, fixture = scan_setup
    fixture.details["changed_files"] = 2
    fixture.files.append({"filename": "README.md", "status": "modified", "sha": "f"*40,
                          "additions": 1, "deletions": 1, "patch": None})
    data = client.post("/api/v1/scans", json=payload).json()
    assert data["status"] == "partial"
    assert label(client, data["id"], "routine_review").status_code == 409
    assert client.get(f"/api/v1/scans/{data['id']}/risk").status_code == 409
    assert label(client, uuid4(), "routine_review").status_code == 404


def test_demo_model_disabled_by_default_and_explicit_opt_in(client, scan_setup, demo_model, monkeypatch):
    payload, _ = scan_setup
    scan_id = complete(client, payload)
    assert client.get("/api/v1/models").json()["reason"] == "demo_model_disabled"
    assert client.get(f"/api/v1/scans/{scan_id}/risk").status_code == 503
    monkeypatch.setattr(settings, "ml_allow_demo_model", True)
    response = client.get(f"/api/v1/scans/{scan_id}/risk")
    assert response.status_code == 200, response.text
    risk = response.json()
    assert risk["is_demo"] is True
    assert risk["model_version"] == demo_model["sha256"]
    assert 0 <= risk["risk_score"] <= 1
    assert risk["is_calibrated"] is False
    assert len(risk["contributions"]) == 21
    assert any("SYNTHETIC DEMO" in warning for warning in risk["warnings"])
    card = client.get("/api/v1/models/current").json()
    assert card["model_version"] == risk["model_version"]
    assert client.get(f"/api/v1/models/{risk['model_version']}").status_code == 200
    assert client.get("/api/v1/models/not-a-version").status_code == 404
    report = client.get(f"/api/v1/scans/{scan_id}/export")
    assert report.status_code == 200
    assert "attachment" in report.headers["content-disposition"]
    assert report.json()["risk"]["is_demo"] is True
    assert report.json()["finding_count"] == 2
    assert "synthetic-only-fixture" not in report.text


def test_missing_and_invalid_models_are_not_fake_scores(client, scan_setup, monkeypatch, tmp_path):
    payload, _ = scan_setup
    scan_id = complete(client, payload)
    path = tmp_path / "absent.json"
    monkeypatch.setattr(settings, "ml_model_path", path)
    response = client.get(f"/api/v1/scans/{scan_id}/risk")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_unavailable"
    path.write_text('{"bad": true}')
    assert client.get("/api/v1/models").json()["reason"] == "invalid_model"
    assert client.get(f"/api/v1/scans/{scan_id}/export").json()["risk"]["status"] == "unavailable"


def test_dashboard_counts_actual_db_rows(client, scan_setup, monkeypatch, tmp_path):
    payload, _ = scan_setup
    monkeypatch.setattr(settings, "ml_model_path", tmp_path / "none.json")
    initial = client.get("/api/v1/dashboard/summary").json()
    assert initial["repositories"] == 1
    assert initial["pull_requests"] == 2
    assert initial["scans_by_status"]["completed"] == 0
    scan_id = complete(client, payload)
    assert label(client, scan_id, "review_advised").status_code == 200
    result = client.get("/api/v1/dashboard/summary").json()
    assert result["scans_by_status"]["completed"] == 1
    assert result["historical_findings_by_severity"]["high"] == 2
    assert result["recent_scans"][0]["id"] == scan_id
    assert result["dataset"]["labels"]["review_advised"] == 1
    assert result["model"]["status"] == "unavailable"
