from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models import Finding, PullRequest, Scan, ScanFile


def test_health_and_ready(client):
    assert client.get("/health").json()["status"] == "healthy"
    assert client.get("/ready").json()["database"] == "connected"


def test_repository_import_and_deduplication(client, repo_id):
    duplicate = client.post(
        "/api/v1/repositories", json={"url": "https://github.com/example/review-demo.git"}
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == repo_id
    assert client.get("/api/v1/repositories").json()["total"] == 1
    assert client.get(f"/api/v1/repositories/{repo_id}").json()["full_name"] == "example/review-demo"


def test_unknown_repository(client):
    assert client.get(f"/api/v1/repositories/{uuid4()}").status_code == 404


def test_sync_and_filter(client, repo_id, mock_github):
    prefix = f"/api/v1/repositories/{repo_id}/prs"
    mock_github.pr_headers = {"Link": '<https://api.github.com/repos/example/review-demo/pulls?page=2>; rel="next"'}
    result = client.post(f"{prefix}/sync")
    assert result.status_code == 200, result.text
    assert result.json()["created"] == 2
    assert result.json()["has_more"] is True
    assert len(mock_github.requests) == 3  # import, visibility check, first PR page.
    assert client.get(prefix).json()["total"] == 2
    assert client.get(f"{prefix}?state=open").json()["total"] == 1
    assert client.get(f"{prefix}?limit=1&offset=1").json()["total"] == 2
    assert len(client.get(f"{prefix}?limit=1&offset=1").json()["items"]) == 1
    assert client.get(f"{prefix}/7").json()["head_sha"] == "b" * 40
    assert client.get(f"{prefix}/99").status_code == 404
    repeat = client.post(f"{prefix}/sync").json()
    assert repeat["created"] == 0
    assert client.get(prefix).json()["total"] == 2


def test_sync_updates_and_ignores_old_record(client, repo_id, mock_github):
    prefix = f"/api/v1/repositories/{repo_id}/prs"
    assert client.post(f"{prefix}/sync").status_code == 200
    mock_github.prs[0]["title"] = "New title"
    mock_github.prs[0]["updated_at"] = "2026-12-28T12:00:00Z"
    assert client.post(f"{prefix}/sync").status_code == 200
    assert client.get(f"{prefix}/7").json()["title"] == "New title"
    mock_github.prs[0]["title"] = "Stale title"
    mock_github.prs[0]["updated_at"] = "2026-12-26T12:00:00Z"
    assert client.post(f"{prefix}/sync").status_code == 200
    assert client.get(f"{prefix}/7").json()["title"] == "New title"


def test_sync_rechecks_identity(client, repo_id, mock_github):
    mock_github.repository["id"] = 999
    result = client.post(f"/api/v1/repositories/{repo_id}/prs/sync")
    assert result.status_code == 409
    assert client.get(f"/api/v1/repositories/{repo_id}/prs").json()["total"] == 0


def test_bad_sync_is_atomic(client, repo_id, mock_github):
    mock_github.prs[1]["head"]["sha"] = "invalid"
    result = client.post(f"/api/v1/repositories/{repo_id}/prs/sync")
    assert result.status_code == 502
    assert client.get(f"/api/v1/repositories/{repo_id}/prs").json()["total"] == 0


def test_scan_results_read_only(client, repo_id, db_engine):
    assert client.get("/api/v1/scans").json()["total"] == 0
    assert client.post("/api/v1/scans", json={}).status_code == 405
    assert client.get(f"/api/v1/scans/{uuid4()}").status_code == 404

    assert client.post(f"/api/v1/repositories/{repo_id}/prs/sync").status_code == 200
    pr_id = client.get(f"/api/v1/repositories/{repo_id}/prs/7").json()["id"]
    with Session(db_engine) as db:
        pr = db.get(PullRequest, UUID(pr_id))
        scan = Scan(repo_id=UUID(repo_id), pr_id=pr.id, base_sha=pr.base_sha,
                    head_sha=pr.head_sha, config_hash="c" * 64,
                    status="completed", progress=100)
        db.add(scan)
        db.flush()
        file = ScanFile(scan_id=scan.id, path="example.py",
                        language="python", additions=2, deletions=1, analysis_state="analyzed")
        db.add(file)
        db.flush()
        db.add(Finding(scan_id=scan.id, file_id=file.id, rule_id="TEST-RULE",
                       severity="medium", category="test_fixture", start_line=3, end_line=4,
                       message="Synthetic test fixture only", fingerprint="f" * 64))
        scan_id = scan.id
        db.commit()
    result = client.get(f"/api/v1/scans/{scan_id}")
    assert result.json()["status"] == "completed"
    assert client.get(f"/api/v1/scans/{scan_id}/files").json()["items"][0]["path"] == "example.py"
    findings = client.get(f"/api/v1/scans/{scan_id}/findings?severity=medium").json()
    assert findings["total"] == 1
    finding_id = findings["items"][0]["id"]
    assert client.get(f"/api/v1/findings/{finding_id}").json()["rule_id"] == "TEST-RULE"
    assert client.get(f"/api/v1/findings/{uuid4()}").status_code == 404
    assert client.get(f"/api/v1/scans/{scan_id}/findings?severity=high").json()["total"] == 0
