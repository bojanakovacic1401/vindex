"""Asynchronous scan submission, progress and persisted results."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import Finding, Scan, ScanFile, ScanFeatures, PullRequest
from app.schemas.api import FindingResponse, Page, ScanCreate, ScanFileResponse, ScanResponse, ScanFeaturesResponse, RecoveryResponse, ScanContextResponse
from app.services.scan_queue import ScanQueue, QueueUnavailable, get_scan_queue
from app.services.scanner import create_scan, mark_failed, cancel_scan, recover_stale
from app.services.repositories import require_repository

router = APIRouter(prefix="/scans", tags=["Scans"])
Db = Annotated[Session, Depends(get_db)]
QueueDependency = Annotated[ScanQueue, Depends(get_scan_queue)]


def require_scan(db: Session, scan_id: UUID) -> Scan:
    scan = db.get(Scan, scan_id)
    if scan is None:
        raise ApiError(404, "scan_not_found", "Scan not found.")
    return scan


@router.post(
    "", response_model=ScanResponse, status_code=202,
    responses={
        200: {"model": ScanResponse, "description": "Identical active/completed scan"},
        503: {"model": ScanResponse, "description": "Scan could not be queued"},
    },
)
def start_scan(payload: ScanCreate, response: Response, db: Db, queue: QueueDependency):
    scan, created = create_scan(db, payload)
    if not created:
        response.status_code = 200
        return scan
    scan_id = scan.id
    db.commit()  # No transaction/row lock is held during the Redis operation.
    try:
        queue.enqueue(scan_id)
    except QueueUnavailable:
        scan = mark_failed(db, scan_id, "queue_unavailable", queued_only=True)
        if scan is None:
            raise ApiError(404, "scan_not_found", "Scan not found.")
        if scan.status == "failed":
            response.status_code = 503
        # If the worker already claimed a job despite a lost Redis response, preserve its state.
        return scan
    return require_scan(db, scan_id)


@router.get("/queue/health")
def queue_health(queue: QueueDependency):
    try:
        return {"status": "ready", "queued_jobs": queue.health()}
    except QueueUnavailable:
        raise ApiError(503, "queue_unavailable", "Redis queue unavailable.") from None


@router.post("/recover-stale", response_model=RecoveryResponse)
def reconcile_scans(
    db: Db, queue: QueueDependency,
    stale_after_seconds: Annotated[int, Query(ge=300, le=86400)] = 600,
):
    try:
        checked, recovered = recover_stale(db, queue, stale_after_seconds)
    except QueueUnavailable:
        raise ApiError(503, "queue_unavailable", "Cannot reconcile while Redis is unavailable.") from None
    return {"checked": len(checked), "recovered": len(recovered), "scan_ids": recovered}


@router.get("", response_model=Page[ScanResponse])
def list_scans(
    db: Db, repo_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    conditions = []
    if repo_id is not None:
        require_repository(db, repo_id)
        conditions.append(Scan.repo_id == repo_id)
    total = db.scalar(select(func.count()).select_from(Scan).where(*conditions)) or 0
    rows = db.scalars(
        select(Scan).where(*conditions).order_by(Scan.created_at.desc(), Scan.id)
        .offset(offset).limit(limit)
    ).all()
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/{scan_id}", response_model=ScanResponse)
def scan_detail(scan_id: UUID, db: Db):
    return require_scan(db, scan_id)


@router.get("/{scan_id}/context", response_model=ScanContextResponse)
def scan_context(scan_id: UUID, db: Db):
    """Current repository/PR metadata for navigation; snapshot SHAs remain on Scan."""
    scan = require_scan(db, scan_id)
    repository = require_repository(db, scan.repo_id)
    pr = db.get(PullRequest, scan.pr_id)
    if pr is None or pr.repo_id != scan.repo_id:
        raise ApiError(404, "pull_request_not_found", "Pull request not found.")
    return {"repository": repository, "pull_request": pr}


@router.get("/{scan_id}/files", response_model=Page[ScanFileResponse])
def list_scan_files(
    scan_id: UUID, db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    require_scan(db, scan_id)
    conditions = [ScanFile.scan_id == scan_id]
    total = db.scalar(select(func.count()).select_from(ScanFile).where(*conditions)) or 0
    rows = db.scalars(select(ScanFile).where(*conditions).order_by(ScanFile.path)
                      .offset(offset).limit(limit)).all()
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/{scan_id}/findings", response_model=Page[FindingResponse])
def list_findings(
    scan_id: UUID, db: Db,
    severity: Literal["high", "medium", "low", "info"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    require_scan(db, scan_id)
    conditions = [Finding.scan_id == scan_id]
    if severity is not None:
        conditions.append(Finding.severity == severity)
    total = db.scalar(select(func.count()).select_from(Finding).where(*conditions)) or 0
    rows = db.scalars(
        select(Finding).where(*conditions).order_by(Finding.start_line, Finding.id)
        .offset(offset).limit(limit)
    ).all()
    return {"items": rows, "total": total, "limit": limit, "offset": offset}


@router.post("/{scan_id}/cancel", response_model=ScanResponse)
def cancel(scan_id: UUID, db: Db):
    return cancel_scan(db, scan_id)


@router.get("/{scan_id}/features", response_model=ScanFeaturesResponse)
def scan_features(scan_id: UUID, db: Db):
    require_scan(db, scan_id)
    features = db.get(ScanFeatures, scan_id)
    if features is None:
        raise ApiError(
            404, "features_unavailable",
            "No feature vector exists for this scan. Only new completed/partial scans have features.",
        )
    return features
