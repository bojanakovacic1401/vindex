"""All tests use a disposable SQLite database and a mocked GitHub HTTP client."""
import os
import sys
from pathlib import Path

# Force a test-only database before importing the app, even if the developer has .env.
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["VINDEX_ACCESS_KEY"] = ""
os.environ["RAG_ENABLE_OLLAMA"] = "false"
os.environ["ML_ALLOW_DEMO_MODEL"] = "false"
os.environ["ML_MODEL_PATH"] = str(Path(__file__).resolve().parent / "__nonexistent_test_model__.json")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.services.github import GitHubClient, get_github_client
from app.services.scan_queue import get_scan_queue, QueueUnavailable
from app.services.scanner import execute_scan


def sample_repository():
    return {
        "id": 123, "owner": {"login": "example"}, "name": "review-demo",
        "private": False, "default_branch": "main", "description": "Demo repository",
    }


def sample_pr(number=7, state="open", updated_at="2026-12-27T12:00:00Z"):
    return {
        "id": 1000 + number, "number": number, "title": f"PR {number}",
        "state": state, "user": {"login": "dev"}, "draft": False,
        "base": {"ref": "main", "sha": "a" * 40},
        "head": {"ref": "feature", "sha": "b" * 40},
        "created_at": "2026-12-24T12:00:00Z", "updated_at": updated_at,
    }


class MockGitHub:
    def __init__(self):
        self.repository = sample_repository()
        self.prs = [sample_pr(), sample_pr(8, "closed")]
        self.repo_status = 200
        self.pr_status = 200
        self.headers = {}
        self.pr_headers = {}
        self.requests = []
        self.timeout = False

    def handle(self, request):
        self.requests.append(request)
        assert request.url.host == "api.github.com"
        assert request.method == "GET"
        assert "Authorization" not in request.headers
        if self.timeout:
            raise httpx.ReadTimeout("mock timeout", request=request)
        if request.url.path.endswith("/pulls"):
            return httpx.Response(self.pr_status, json=self.prs, headers=self.pr_headers)
        return httpx.Response(self.repo_status, json=self.repository, headers=self.headers)


@pytest.fixture
def mock_github():
    return MockGitHub()


@pytest.fixture
def db_engine():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


class InProcessQueue:
    """Test double; queued jobs only run when the test explicitly drains them."""
    def __init__(self, engine, github):
        self.engine = engine
        self.github = github
        self.inline = False
        self.unavailable = False
        self.jobs = {}

    def enqueue(self, scan_id):
        if self.unavailable:
            raise QueueUnavailable()
        self.jobs[scan_id] = "queued"
        if self.inline:
            self.run(scan_id)

    def run(self, scan_id):
        self.jobs[scan_id] = "started"
        with Session(self.engine) as db, httpx.Client(
            base_url="https://api.github.com",
            transport=httpx.MockTransport(self.github.handle),
            follow_redirects=False,
        ) as http:
            execute_scan(db, GitHubClient(http), scan_id)
        self.jobs[scan_id] = "finished"

    def job_status(self, scan_id):
        if self.unavailable:
            raise QueueUnavailable()
        return self.jobs.get(scan_id, "missing")

    def health(self):
        if self.unavailable:
            raise QueueUnavailable()
        return sum(status == "queued" for status in self.jobs.values())


@pytest.fixture
def fake_queue(db_engine, mock_github):
    return InProcessQueue(db_engine, mock_github)


@pytest.fixture
def client(db_engine, mock_github, fake_queue):
    def db_dependency():
        with Session(db_engine) as db:
            yield db

    def github_dependency():
        with httpx.Client(
            base_url="https://api.github.com",
            transport=httpx.MockTransport(mock_github.handle),
            follow_redirects=False,
        ) as http:
            yield GitHubClient(http)

    app.dependency_overrides[get_db] = db_dependency
    app.dependency_overrides[get_github_client] = github_dependency
    app.dependency_overrides[get_scan_queue] = lambda: fake_queue
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def repo_id(client):
    result = client.post(
        "/api/v1/repositories", json={"url": "https://github.com/example/review-demo"}
    )
    assert result.status_code == 201, result.text
    return result.json()["id"]
