"""Real database aggregates for the upcoming Vindex dashboard."""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import Finding, PullRequest, Repository, Scan
from app.schemas.api import ScanResponse
from app.services.risk import active_model
from app.services.datasets import dataset_summary

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])
Db = Annotated[Session, Depends(get_db)]


@router.get("/summary")
def summary(db: Db):
    counts = dict(db.execute(select(Scan.status, func.count()).group_by(Scan.status)).all())
    severity = dict(db.execute(
        select(Finding.severity, func.count()).join(Scan, Scan.id == Finding.scan_id)
        .where(Scan.status.in_(("completed", "partial"))).group_by(Finding.severity)
    ).all())
    recent = db.scalars(select(Scan).order_by(Scan.created_at.desc(), Scan.id).limit(8)).all()
    try:
        model, version = active_model()
        ml = {"status": "ready", "model_version": version, "is_demo": model.source == "synthetic_demo"}
    except ApiError as exc:
        ml = {"status": "unavailable", "reason": exc.code}
    return {
        "repositories": db.scalar(select(func.count()).select_from(Repository)) or 0,
        "pull_requests": db.scalar(select(func.count()).select_from(PullRequest)) or 0,
        "scans_by_status": {s: counts.get(s, 0) for s in ("queued", "running", "completed", "partial", "failed", "canceled")},
        "historical_findings_by_severity": {s: severity.get(s, 0) for s in ("high", "medium", "low", "info")},
        "recent_scans": [ScanResponse.model_validate(scan) for scan in recent],
        "dataset": dataset_summary(db), "model": ml,
        "note": "Findings count all completed/partial scans; repeated PR snapshots may be counted more than once.",
    }
