"""Redis protocol/serialization integration with an in-memory Redis implementation."""
from contextlib import contextmanager
from uuid import UUID, uuid4

import fakeredis
import httpx
from rq.job import Job
from rq.serializers import JSONSerializer
from sqlalchemy.orm import Session

from app.services.scan_queue import ScanQueue, job_id
from app.services.github import GitHubClient
from app.workers import scan_jobs
from test_scanner import scan_setup  # noqa: F401


def test_rq_job_uuid_and_json_serialization():
    redis = fakeredis.FakeRedis()
    queue = ScanQueue(redis, "vindex-scans")
    identifier = uuid4()
    queue.enqueue(identifier)
    assert queue.health() == 1
    assert queue.job_status(identifier) == "queued"
    assert queue.job_status(uuid4()) == "missing"
    job = Job.fetch(job_id(identifier), connection=redis, serializer=JSONSerializer)
    assert job.func_name == "app.workers.scan_jobs.execute_scan_job"
    assert list(job.args) == [str(identifier)]


def test_real_rq_job_function_with_mocked_provider(client, scan_setup, fake_queue, db_engine,
                                                  mock_github, monkeypatch):
    payload, _ = scan_setup
    fake_queue.inline = False
    response = client.post("/api/v1/scans", json=payload)
    identifier = UUID(response.json()["id"])
    redis = fakeredis.FakeRedis()
    queue = ScanQueue(redis, "vindex-scans")
    queue.enqueue(identifier)
    job = Job.fetch(job_id(identifier), connection=redis, serializer=JSONSerializer)

    @contextmanager
    def open_mock_github():
        with httpx.Client(base_url="https://api.github.com",
                          transport=httpx.MockTransport(mock_github.handle)) as http:
            yield GitHubClient(http)

    monkeypatch.setattr(scan_jobs, "SessionLocal", lambda: Session(db_engine))
    monkeypatch.setattr(scan_jobs, "open_github_client", open_mock_github)
    assert job.perform() == {"scan_id": str(identifier), "status": "completed"}
    assert client.get(f"/api/v1/scans/{identifier}/features").status_code == 200


def test_rq_worker_consumes_serialized_job(client, scan_setup, fake_queue, db_engine,
                                            mock_github, monkeypatch):
    import os
    import pytest
    from rq import SimpleWorker

    if os.name == "nt":
        pytest.skip("POSIX RQ worker smoke test; deployed worker runs in a Linux Docker container.")
    payload, _ = scan_setup
    fake_queue.inline = False
    identifier = UUID(client.post("/api/v1/scans", json=payload).json()["id"])
    redis = fakeredis.FakeRedis()
    queue = ScanQueue(redis, "vindex-scans")
    queue.enqueue(identifier)

    @contextmanager
    def open_mock_github():
        with httpx.Client(base_url="https://api.github.com",
                          transport=httpx.MockTransport(mock_github.handle)) as http:
            yield GitHubClient(http)

    monkeypatch.setattr(scan_jobs, "SessionLocal", lambda: Session(db_engine))
    monkeypatch.setattr(scan_jobs, "open_github_client", open_mock_github)
    worker = SimpleWorker([queue.queue], connection=redis, serializer=JSONSerializer)
    worker.work(burst=True)
    assert queue.job_status(identifier) == "finished"
    result = client.get(f"/api/v1/scans/{identifier}").json()
    assert result["status"] == "completed"
    assert client.get(f"/api/v1/scans/{identifier}/features").status_code == 200
