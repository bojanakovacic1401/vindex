"""Validate an existing local Vindex API. No write unless a repository and PR
are explicitly supplied. The optional end-to-end check imports/syncs metadata
and starts a scan in the selected local workspace; it never deletes data.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from urllib.parse import urlsplit

import httpx


class CheckFailed(Exception):
    pass


def validate_base(value: str) -> str:
    try:
        parsed = urlsplit(value)
        if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ("", "/") or not parsed.port):
            raise ValueError
        return value.rstrip("/")
    except ValueError:
        raise argparse.ArgumentTypeError("Specify a loopback HTTP URL with a port, e.g. http://127.0.0.1:8000.") from None


def request(client: httpx.Client, method: str, path: str, body=None):
    try:
        response = client.request(method, path, json=body)
    except httpx.HTTPError:
        raise CheckFailed(f"{method} {path.split('?')[0]}: local API not reachable.") from None
    if not response.is_success:
        raise CheckFailed(f"{method} {path.split('?')[0]}: HTTP {response.status_code}. Inspect Vindex logs.")
    try:
        return response.json(), response.status_code
    except ValueError:
        raise CheckFailed(f"{method} {path.split('?')[0]}: invalid JSON response.") from None


def check(client: httpx.Client, args) -> None:
    auth, _ = request(client, "GET", "/api/v1/auth/status")
    if auth.get("demo_mode") and not args.allow_demo:
        raise CheckFailed("This is the fixture demo, not a live integration. Start the real API.")
    if auth.get("enabled") and not auth.get("authenticated"):
        key = getpass.getpass("Vindex local access key: ")
        client.headers["Authorization"] = f"Bearer {key}"
        auth, _ = request(client, "GET", "/api/v1/auth/status")
        if not auth.get("authenticated"):
            raise CheckFailed("Access key rejected.")
    mode = "fixture demonstration" if auth.get("demo_mode") else "local service"
    print(f"Mode: {mode}")
    for path, expected in (("/health","healthy"),("/ready","ready"),("/api/v1/scans/queue/health","ready")):
        data, _ = request(client, "GET", path)
        if data.get("status") != expected:
            raise CheckFailed(f"{path}: not ready.")
        print(f"PASS {path}")
    dashboard, _ = request(client, "GET", "/api/v1/dashboard/summary")
    if not isinstance(dashboard, dict):
        raise CheckFailed("Invalid dashboard response.")
    print("PASS dashboard database query")
    if not args.repository:
        print("Health check only: worker execution, GitHub and Ollama are NOT validated.")
        return
    repo, _ = request(client, "POST", "/api/v1/repositories", {"url": args.repository})
    repo_id = repo["id"]
    request(client, "POST", f"/api/v1/repositories/{repo_id}/prs/sync?limit=100")
    pr, _ = request(client, "GET", f"/api/v1/repositories/{repo_id}/prs/{args.pr_number}")
    scan, code = request(client, "POST", "/api/v1/scans", {"repo_id": repo_id, "pr_id": pr["id"], "max_python_files": args.max_python_files})
    scan_id = scan["id"]
    print(f"Scan {scan_id} ({'reused snapshot' if code == 200 else 'new submission'})")
    deadline = time.monotonic() + 270
    previous = None
    while scan["status"] in ("queued", "running") and time.monotonic() < deadline:
        if (scan["status"],scan.get("progress")) != previous:
            previous = scan["status"],scan.get("progress")
            print(f"  {previous[0]} {previous[1]}%", flush=True)
        time.sleep(2)
        scan, _ = request(client, "GET", f"/api/v1/scans/{scan_id}")
    if scan["status"] not in ("completed","partial"):
        raise CheckFailed(f"Scan finished or timed out with status {scan['status']}.")
    report, _ = request(client, "GET", f"/api/v1/scans/{scan_id}/export")
    if report.get("scan",{}).get("id") != scan_id:
        raise CheckFailed("Exported report did not match the scan.")
    analyzed = sum(f.get("analysis_state") == "analyzed" for f in report.get("files",[]))
    if not analyzed:
        raise CheckFailed("Scan has no analyzed Python files. Choose a small Python-only PR.")
    findings, _ = request(client, "GET", f"/api/v1/scans/{scan_id}/findings?limit=1")
    print(f"PASS scan/report: {scan['status']}; {analyzed} Python files; {findings['total']} findings.")
    if scan["status"] == "partial":
        print("PARTIAL coverage; skipped files do not count as analyzed.")
    if code == 200:
        print("A completed snapshot may have been reused; use a new PR/configuration to validate worker execution.")
    if findings["items"]:
        mode = "ollama" if args.ollama else "grounded"
        finding_id = findings["items"][0]["id"]
        explanation, _ = request(client,"POST",f"/api/v1/findings/{finding_id}/explanation",{"mode":mode})
        if not explanation.get("citations"):
            raise CheckFailed("Explanation has no citations.")
        print(f"PASS explanation: {explanation.get('generation_status')}")
        if args.ollama and explanation.get("generation_status") != "local_llm_generated":
            raise CheckFailed("Ollama generation was not demonstrated: the offline fallback was used.")
    elif args.ollama:
        raise CheckFailed("No finding available to verify Ollama.")
    else:
        print("No findings on this snapshot; explanation check skipped.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", type=validate_base, default="http://127.0.0.1:8000")
    parser.add_argument("--repository", help="Explicit public GitHub repository URL (changes local workspace)")
    parser.add_argument("--pr-number", type=int)
    parser.add_argument("--max-python-files", type=int, default=10)
    parser.add_argument("--ollama", action="store_true", help="Require actual local LLM generation")
    parser.add_argument("--allow-demo", action="store_true", help="Permit testing only against isolated fixtures")
    args = parser.parse_args()
    if bool(args.repository) != bool(args.pr_number) or (args.pr_number is not None and args.pr_number <= 0):
        parser.error("--repository and a positive --pr-number are required together.")
    if not 1 <= args.max_python_files <= 20:
        parser.error("--max-python-files must be between 1 and 20.")
    if args.ollama and not args.repository:
        parser.error("--ollama requires a repository and PR.")
    key = os.getenv("VINDEX_ACCESS_KEY", "")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with httpx.Client(base_url=args.url, headers=headers, timeout=35.0, follow_redirects=False, trust_env=False) as client:
            check(client,args)
    except (CheckFailed, KeyError, TypeError) as exc:
        print(f"CHECK FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
