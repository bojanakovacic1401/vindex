"""Isolated local browser test server.

Uses actual FastAPI routes and analyzer with temporary SQLite, a simulated public
GitHub API and an in-process queue. Never uses .env, GitHub network, Redis or the
developer's database. Not a production start command.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import sys
import subprocess
import tempfile
from threading import Lock, Timer
from uuid import UUID

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "apps/api")]

SOURCES = {
    24: 'api_key = "synthetic-only-fixture"\nresult = eval(input_text)\ntry:\n    process()\nexcept Exception:\n    pass\n',
    23: 'def combine(left, right):\n    return left + right\n',
    19: 'try:\n    load_config()\nexcept Exception:\n    pass\n',
}
titles = {24: "Improve request validation and error handling", 23: "Simplify utility helpers", 19: "Refactor configuration loading"}


def numeric_id(value):
    return int(hashlib.sha256(value.encode()).hexdigest()[:12], 16) + 1


def blob(source):
    raw = source.encode()
    key = hashlib.sha1(f"blob {len(raw)}".encode() + b"\0" + raw).hexdigest()
    return {"sha": key, "size": len(raw), "encoding": "base64", "content": base64.b64encode(raw).decode()}


def repo_data(owner, name):
    return {"id": numeric_id(owner+"/"+name), "owner": {"login": owner}, "name": name,
            "private": False, "default_branch": "main", "description": "Synthetic repository for isolated browser testing."}


def pr_data(owner, name, number):
    return {
        "id": numeric_id(owner+"/"+name+"/"+str(number)), "number": number, "title": titles[number],
        "state": "open" if number != 19 else "closed", "user": {"login": "fixture-reviewer"}, "draft": False,
        "base": {"ref": "main", "sha": hashlib.sha1((name+"base").encode()).hexdigest()},
        "head": {"ref": "feature/review-"+str(number), "sha": hashlib.sha1((name+str(number)).encode()).hexdigest(),
                 "repo": repo_data(owner,name)},
        "created_at": "2026-12-01T10:30:00Z", "updated_at": "2026-12-20T12:00:00Z",
        "changed_files": 1,
    }


def mock_github(request):
    parts = request.url.path.strip("/").split("/")
    assert request.url.host == "api.github.com" and request.method == "GET"
    if len(parts) < 3 or parts[0] != "repos":
        return httpx.Response(404)
    _, owner, name, *rest = parts
    if owner != "vindex-fixtures":
        return httpx.Response(404)
    if not rest:
        return httpx.Response(200, json=repo_data(owner,name))
    if rest == ["pulls"]:
        return httpx.Response(200, json=[pr_data(owner,name,n) for n in SOURCES])
    if len(rest) >= 2 and rest[0] == "pulls" and rest[1].isdigit():
        number = int(rest[1])
        if number not in SOURCES:
            return httpx.Response(404)
        if len(rest) == 2:
            return httpx.Response(200, json=pr_data(owner,name,number))
        if rest[2] == "files":
            lines = SOURCES[number].splitlines()
            file = {"filename": "src/review.py", "status": "added", "sha": blob(SOURCES[number])["sha"],
                    "additions": len(lines), "deletions": 0,
                    "patch": f"@@ -0,0 +1,{len(lines)} @@\n" + "\n".join("+"+line for line in lines)}
            return httpx.Response(200, json=[file])
    if rest[:2] == ["git","blobs"]:
        for source in SOURCES.values():
            item = blob(source)
            if item["sha"] == rest[-1]:
                return httpx.Response(200, json=item)
    return httpx.Response(404)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--token", required=True)
    parser.add_argument("--demo", action="store_true", help="Mark the isolated fixture UI as a public demo")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="vindex-web-test-") as work:
        work = Path(work)
        os.environ["DATABASE_URL"] = f"sqlite+pysqlite:///{(work/'test.sqlite').as_posix()}"
        os.environ["ML_MODEL_PATH"] = str(work/"demo-model.json")
        os.environ["ML_ALLOW_DEMO_MODEL"] = "true"
        os.environ["VINDEX_ACCESS_KEY"] = os.environ["VINDEX_DEMO_ACCESS_KEY"] if args.demo else "browser-fixture-only-key-0123456789abcdef"
        os.environ["RAG_ENABLE_OLLAMA"] = "false"

        from sqlalchemy import event, select
        from sqlalchemy.orm import Session
        from app.core.database import engine
        from app.main import app
        from app.models import PullRequest
        from app.schemas.api import ScanCreate
        from app.services.github import GitHubClient, get_github_client
        from app.services.repositories import import_repository, sync_pull_requests
        from app.services.scanner import create_scan, execute_scan
        from app.services.scan_queue import get_scan_queue
        from app.services.datasets import set_label
        from packages.ml.dataset import synthetic_dataset, dataset_envelope
        from packages.ml.train import train
        from packages.ml.storage import write_json

        @event.listens_for(engine,"connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        # Exercise the actual Alembic upgrade on a unique disposable database.
        subprocess.run([sys.executable,"-m","alembic","upgrade","head"], cwd=ROOT,
                       env=os.environ.copy(),check=True,timeout=60)
        app.state.demo_mode = True
        dataset = synthetic_dataset()
        write_json(work/"demo-model.json", train(dataset,dataset_envelope(dataset)["sha256"],allow_demo=True))

        def github():
            with httpx.Client(base_url="https://api.github.com",transport=httpx.MockTransport(mock_github)) as http:
                yield GitHubClient(http)

        class Queue:
            def __init__(self):
                self.lock = Lock()
                self.jobs = {}

            def enqueue(self, scan_id):
                with self.lock:
                    self.jobs[scan_id] = "queued"
                timer = Timer(1.2,self.run,args=[scan_id])
                timer.daemon = True
                timer.start()

            def run(self, scan_id):
                with self.lock:
                    self.jobs[scan_id] = "started"
                try:
                    with Session(engine) as db, httpx.Client(base_url="https://api.github.com",transport=httpx.MockTransport(mock_github)) as http:
                        execute_scan(db,GitHubClient(http),scan_id)
                finally:
                    with self.lock:
                        self.jobs[scan_id] = "finished"

            def health(self):
                with self.lock:
                    return sum(status=="queued" for status in self.jobs.values())

            def job_status(self, scan_id):
                with self.lock:
                    return self.jobs.get(scan_id,"missing")

        queue = Queue()
        @app.get("/fixture-health")
        def fixture_health():
            return {"fixture_token": args.token}

        app.dependency_overrides[get_github_client] = github
        app.dependency_overrides[get_scan_queue] = lambda: queue

        # Populate the test database through the same domain services used by the API.
        with Session(engine) as db, httpx.Client(base_url="https://api.github.com",transport=httpx.MockTransport(mock_github)) as http:
            client = GitHubClient(http)
            for index, name in enumerate(("atlas-api","streamline","orbit")):
                repository, _ = import_repository(db,client,"https://github.com/vindex-fixtures/"+name)
                sync_pull_requests(db,client,repository.id,30)
                prs = db.scalars(select(PullRequest).where(PullRequest.repo_id==repository.id).order_by(PullRequest.number.desc())).all()
                for pr in prs[:2 if index==0 else 1]:
                    scan, _ = create_scan(db,ScanCreate(repo_id=repository.id,pr_id=pr.id,max_python_files=10))
                    scan_id = scan.id
                    db.commit()
                    execute_scan(db,client,scan_id)
                    if index == 0 and pr.number == 24:
                        comparison, _ = create_scan(db,ScanCreate(repo_id=repository.id,pr_id=pr.id,max_python_files=5))
                        comparison_id = comparison.id
                        db.commit()
                        execute_scan(db,client,comparison_id)
                    if index == 0:
                        set_label(db,scan_id,"review_advised" if pr.number==24 else "routine_review")
        uvicorn.run(app,host="127.0.0.1",port=args.port,log_level="warning")
        engine.dispose()


if __name__ == "__main__":
    main()
