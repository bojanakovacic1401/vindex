"""Read-only scan results API; scan creation and execution are later milestones."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import Finding, Scan, ScanFile
from app.schemas.api import FindingResponse, Page, ScanFileResponse, ScanResponse
from app.services.repositories import require_repository

router = APIRouter(prefix="/scans", tags=["Scans"])
Db = Annotated[Session, Depends(get_db)]


def require_scan(db: Session, scan_id: UUID) -> Scan:
    scan = db.get(Scan, scan_id)
    if scan is None:
        raise ApiError(404, "scan_not_found", "Scan not found.")
    return scan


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
