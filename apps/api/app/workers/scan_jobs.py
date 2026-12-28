"""Importable RQ job. No HTTP request objects or database sessions are serialized."""
from uuid import UUID

from app.core.database import SessionLocal
from app.services.github import open_github_client
from app.services.scanner import execute_scan


def execute_scan_job(scan_id: str) -> dict:
    identifier = UUID(scan_id)
    with SessionLocal() as db, open_github_client() as github:
        scan = execute_scan(db, github, identifier)
        return {"scan_id": scan_id, "status": scan.status if scan is not None else "missing"}
