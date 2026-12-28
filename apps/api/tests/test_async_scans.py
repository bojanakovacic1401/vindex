from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Scan
from app.services.scanner import cancel_scan
from test_scanner import scan_setup  # noqa: F401 — reused fixture with mocked PR/blob.


def submit(client, payload, fake_queue):
    fake_queue.inline = False
    result = client.post("/api/v1/scans", json=payload)
    assert result.status_code == 202, result.text
    assert result.json()["status"] == "queued"
    return UUID(result.json()["id"])


def test_queue_accept_then_worker_and_feature_vector(client, scan_setup, fake_queue):
    payload, fixture = scan_setup
    scan_id = submit(client, payload, fake_queue)
    assert fixture.detail_calls == 0
    assert client.get("/api/v1/scans/queue/health").json() == {"status": "ready", "queued_jobs": 1}
    duplicate = client.post("/api/v1/scans", json=payload)
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == str(scan_id)
    assert len(fake_queue.jobs) == 1
    fake_queue.run(scan_id)
    scan = client.get(f"/api/v1/scans/{scan_id}").json()
    assert scan["status"] == "completed" and scan["stage"] == "completed"
    assert scan["processed_files"] == scan["total_files"] == 1
    assert scan["progress"] == 100
    response = client.get(f"/api/v1/scans/{scan_id}/features")
    assert response.status_code == 200
    features = response.json()
    assert features["schema_version"] == "scan-features-v1"
    assert features["eligible_for_training"] is True
    assert features["features"]["files_changed"] == 1
    assert features["features"]["lines_added_listed"] == 2
    assert features["features"]["high_findings"] == 2
    assert features["features"]["scan_coverage_ratio"] == 1.0
    assert "synthetic-only-fixture" not in response.text
    # Duplicate delivery cannot analyze or store twice.
    fake_queue.run(scan_id)
    assert fixture.detail_calls == 2
    assert client.get(f"/api/v1/scans/{scan_id}/findings").json()["total"] == 2


def test_cancel_queued_job_is_idempotent_and_worker_does_not_run(client, scan_setup, fake_queue):
    payload, fixture = scan_setup
    scan_id = submit(client, payload, fake_queue)
    assert client.post(f"/api/v1/scans/{scan_id}/cancel").json()["status"] == "canceled"
    assert client.post(f"/api/v1/scans/{scan_id}/cancel").status_code == 200
    fake_queue.run(scan_id)
    assert fixture.detail_calls == 0
    assert client.get(f"/api/v1/scans/{scan_id}").json()["status"] == "canceled"
    assert client.get(f"/api/v1/scans/{scan_id}/features").status_code == 404


def test_running_cancel_prevents_result_persistence(client, scan_setup, fake_queue, db_engine, mock_github):
    payload, fixture = scan_setup
    scan_id = submit(client, payload, fake_queue)
    original = mock_github.handle
    stages = []

    def handle(request):
        if "/git/blobs/" in request.url.path:
            with Session(db_engine) as other_db:
                row = other_db.get(Scan, scan_id)
                stages.append((row.status, row.stage, row.progress))
                cancel_scan(other_db, scan_id)
        return original(request)

    mock_github.handle = handle
    fake_queue.run(scan_id)
    assert stages == [("running", "analyzing", 20)]
    scan = client.get(f"/api/v1/scans/{scan_id}").json()
    assert scan["status"] == "canceled"
    assert scan["finished_at"] is not None
    assert client.get(f"/api/v1/scans/{scan_id}/findings").json()["total"] == 0
    assert client.get(f"/api/v1/scans/{scan_id}/files").json()["total"] == 0
    assert client.get(f"/api/v1/scans/{scan_id}/features").status_code == 404


def test_cancel_terminal_and_unknown(client, scan_setup, fake_queue):
    payload, _ = scan_setup
    scan_id = submit(client, payload, fake_queue)
    fake_queue.run(scan_id)
    assert client.post(f"/api/v1/scans/{scan_id}/cancel").status_code == 409
    assert client.post(f"/api/v1/scans/{uuid4()}/cancel").status_code == 404


def test_redis_outage_marks_queued_scan_failed_and_retry_allowed(client, scan_setup, fake_queue):
    payload, _ = scan_setup
    fake_queue.inline = False
    fake_queue.unavailable = True
    response = client.post("/api/v1/scans", json=payload)
    assert response.status_code == 503, response.text
    assert response.json()["status"] == "failed"
    assert response.json()["error_code"] == "queue_unavailable"
    assert client.get("/api/v1/scans/queue/health").status_code == 503
    fake_queue.unavailable = False
    retry_id = submit(client, payload, fake_queue)
    assert str(retry_id) != response.json()["id"]


def test_partial_feature_vector_is_not_training_eligible(client, scan_setup, fake_queue):
    payload, fixture = scan_setup
    fixture.details["changed_files"] = 2
    fixture.files.append({
        "filename": "tests/test_notes.md", "status": "modified", "sha": "f"*40,
        "additions": 2, "deletions": 1, "patch": None,
    })
    scan_id = submit(client, payload, fake_queue)
    fake_queue.run(scan_id)
    result = client.get(f"/api/v1/scans/{scan_id}/features").json()
    assert result["eligible_for_training"] is False
    assert result["features"]["scan_coverage_ratio"] == 0.5
    assert result["features"]["test_line_ratio_listed"] == 0.6


def _age_scan(db_engine, scan_id, seconds=700):
    with Session(db_engine) as db:
        db.execute(update(Scan).where(Scan.id == scan_id).values(
            heartbeat_at=datetime.now(timezone.utc) - timedelta(seconds=seconds)
        ))
        db.commit()


def test_recovery_only_orphaned_stale_scans(client, scan_setup, fake_queue, db_engine):
    payload, _ = scan_setup
    first = submit(client, payload, fake_queue)
    second = submit(client, {**payload, "max_python_files": 2}, fake_queue)
    third = submit(client, {**payload, "max_python_files": 3}, fake_queue)
    _age_scan(db_engine, first)
    _age_scan(db_engine, second)
    fake_queue.jobs.pop(first)
    fake_queue.jobs.pop(third)
    response = client.post("/api/v1/scans/recover-stale").json()
    assert response == {"checked": 2, "recovered": 1, "scan_ids": [str(first)]}
    assert client.get(f"/api/v1/scans/{first}").json()["error_code"] == "orphaned_scan"
    assert client.get(f"/api/v1/scans/{second}").json()["status"] == "queued"
    assert client.get(f"/api/v1/scans/{third}").json()["status"] == "queued"


def test_recovery_redis_unavailable_does_not_mark_orphan(client, scan_setup, fake_queue, db_engine):
    payload, _ = scan_setup
    scan_id = submit(client, payload, fake_queue)
    _age_scan(db_engine, scan_id)
    fake_queue.unavailable = True
    response = client.post("/api/v1/scans/recover-stale")
    assert response.status_code == 503
    assert client.get(f"/api/v1/scans/{scan_id}").json()["status"] == "queued"
