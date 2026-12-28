import base64
import hashlib
from uuid import uuid4

import httpx
import pytest

from conftest import sample_pr


def blob_document(source):
    raw = source.encode()
    sha = hashlib.sha1(f"blob {len(raw)}".encode() + bytes([0]) + raw).hexdigest()
    return {
        "sha": sha, "size": len(raw), "encoding": "base64",
        "content": base64.b64encode(raw).decode(),
    }


class ScanFixture:
    def __init__(self, github):
        self.original = github.handle
        self.github = github
        self.details = sample_pr()
        self.details["head"]["repo"] = {
            "id": 123, "owner": {"login": "example"}, "name": "review-demo", "private": False,
        }
        # A deliberately synthetic source fixture; AST analysis does not run this.
        self.source = 'api_key = "synthetic-only-fixture"\nresult = eval(input_text)\n'
        self.blob = blob_document(self.source)
        self.files = [{
            "filename": "review.py", "status": "added", "sha": self.blob["sha"],
            "additions": 2, "deletions": 0,
            "patch": "@@ -0,0 +1,2 @@\n+api_key = \"synthetic-only-fixture\"\n+result = eval(input_text)",
        }]
        self.details["changed_files"] = 1
        self.detail_calls = 0
        self.change_during_scan = False
        self.bad_blob = False
        self.more = False

    def handle(self, request):
        path = request.url.path
        assert request.method == "GET"
        if path.endswith("/pulls/7"):
            self.detail_calls += 1
            result = {**self.details, "head": {**self.details["head"]}}
            if self.change_during_scan and self.detail_calls >= 2:
                result["head"]["sha"] = "c" * 40
            return httpx.Response(200, json=result)
        if path.endswith("/pulls/7/files"):
            headers = {"Link": '<https://api.github.com/next>; rel="next"'} if self.more else {}
            return httpx.Response(200, json=self.files, headers=headers)
        if "/git/blobs/" in path:
            result = self.blob if not self.bad_blob else {**self.blob, "content": "YWJj"}
            return httpx.Response(200, json=result)
        return self.original(request)


@pytest.fixture
def scan_setup(client, repo_id, mock_github, fake_queue):
    fake_queue.inline = True  # Run legacy analyzer assertions after an explicit mocked queue delivery.
    prefix = f"/api/v1/repositories/{repo_id}/prs"
    response = client.post(f"{prefix}/sync")
    assert response.status_code == 200, response.text
    pr_id = client.get(f"{prefix}/7").json()["id"]
    fixture = ScanFixture(mock_github)
    mock_github.handle = fixture.handle
    return {"repo_id": repo_id, "pr_id": pr_id}, fixture


def test_completed_scan_and_duplicate(client, scan_setup):
    payload, fixture = scan_setup
    response = client.post("/api/v1/scans", json=payload)
    assert response.status_code == 202, response.text
    scan = response.json()
    assert scan["status"] == "completed", scan
    assert scan["progress"] == 100
    files = client.get(f"/api/v1/scans/{scan['id']}/files").json()
    assert files["items"][0]["analysis_state"] == "analyzed"
    findings = client.get(f"/api/v1/scans/{scan['id']}/findings").json()
    assert {f["rule_id"] for f in findings["items"]} == {"PY-001", "PY-002"}
    assert "synthetic-only-fixture" not in str(findings)
    assert all(f["evidence_ref"] == f"blob:{fixture.blob['sha']}" for f in findings["items"])
    assert client.get(f"/api/v1/findings/{findings['items'][0]['id']}").status_code == 200
    duplicate = client.post("/api/v1/scans", json=payload)
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == scan["id"]
    assert fixture.detail_calls == 2


def test_partial_scan_skips_unsupported_file(client, scan_setup):
    payload, fixture = scan_setup
    fixture.files.append({
        "filename": "README.md", "status": "modified", "sha": "f"*40,
        "additions": 1, "deletions": 1, "patch": "@@ -1 +1 @@\n-old\n+new",
    })
    fixture.details["changed_files"] = 2
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "partial"
    assert scan["skipped_count"] == 1
    files = client.get(f"/api/v1/scans/{scan['id']}/files").json()["items"]
    assert any(f["skip_reason"] == "unsupported_language" for f in files)
    # Partial results can be retried; no false guarantee of completeness.
    assert client.post("/api/v1/scans", json=payload).json()["id"] != scan["id"]


def test_pr_changes_during_scan_discards_findings(client, scan_setup):
    payload, fixture = scan_setup
    fixture.change_during_scan = True
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "failed"
    assert scan["error_code"] == "pr_snapshot_changed"
    assert client.get(f"/api/v1/scans/{scan['id']}/findings").json()["total"] == 0


def test_changed_pr_requires_sync(client, scan_setup):
    payload, fixture = scan_setup
    fixture.details["head"]["sha"] = "c" * 40
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "failed"
    assert scan["error_code"] == "pr_snapshot_changed"


def test_blob_verification_failure(client, scan_setup):
    payload, fixture = scan_setup
    fixture.bad_blob = True
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "partial"
    assert scan["skipped_count"] == 1
    files = client.get(f"/api/v1/scans/{scan['id']}/files").json()["items"]
    assert files[0]["skip_reason"] == "github_invalid_blob"
    assert client.get(f"/api/v1/scans/{scan['id']}/findings").json()["total"] == 0


def test_missing_patch_skipped(client, scan_setup):
    payload, fixture = scan_setup
    del fixture.files[0]["patch"]
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "partial"
    assert scan["error_code"] == "no_python_files_analyzed"


def test_source_diff_mismatch(client, scan_setup):
    payload, fixture = scan_setup
    fixture.files[0]["patch"] = fixture.files[0]["patch"].replace("input_text", "other")
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "partial"
    files = client.get(f"/api/v1/scans/{scan['id']}/files").json()["items"]
    assert files[0]["skip_reason"] == "source_diff_mismatch"


def test_python_file_limit(client, scan_setup):
    payload, fixture = scan_setup
    fixture.files.append({**fixture.files[0], "filename": "second.py"})
    fixture.details["changed_files"] = 2
    scan = client.post("/api/v1/scans", json={**payload, "max_python_files": 1}).json()
    assert scan["status"] == "partial"
    files = client.get(f"/api/v1/scans/{scan['id']}/files").json()["items"]
    assert any(f["skip_reason"] == "python_file_limit" for f in files)


def test_file_list_truncation(client, scan_setup):
    payload, fixture = scan_setup
    fixture.details["changed_files"] = 101
    fixture.more = True
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "partial"
    assert scan["skipped_count"] == 100
    assert scan["error_code"] == "file_list_partial"


def test_private_head_repo_refused(client, scan_setup):
    payload, fixture = scan_setup
    fixture.details["head"]["repo"]["private"] = True
    scan = client.post("/api/v1/scans", json=payload).json()
    assert scan["status"] == "failed"
    assert scan["error_code"] == "head_repo_unavailable"


def test_unknown_pr_and_invalid_limit(client, scan_setup):
    payload, _ = scan_setup
    assert client.post("/api/v1/scans", json={**payload, "pr_id": str(uuid4())}).status_code == 404
    assert client.post("/api/v1/scans", json={**payload, "max_python_files": 99}).status_code == 422


def test_openapi_documents_duplicate_repo_status(client):
    spec = client.get("/openapi.json").json()
    assert "200" in spec["paths"]["/api/v1/repositories"]["post"]["responses"]
