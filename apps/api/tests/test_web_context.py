from uuid import uuid4

from test_scanner import scan_setup  # noqa: F401


def test_scan_context_returns_current_repository_and_pr(client, scan_setup):
    payload, _ = scan_setup
    result = client.post("/api/v1/scans", json=payload)
    assert result.status_code == 202
    scan = result.json()
    context = client.get(f"/api/v1/scans/{scan['id']}/context")
    assert context.status_code == 200
    assert context.json()["repository"]["id"] == scan["repo_id"]
    assert context.json()["pull_request"]["id"] == scan["pr_id"]
    assert context.json()["pull_request"]["number"] == 7


def test_scan_context_unknown_id(client):
    assert client.get(f"/api/v1/scans/{uuid4()}/context").status_code == 404
