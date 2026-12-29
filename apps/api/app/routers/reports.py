"""Download a self-contained JSON report of persisted scan results."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import Finding, ScanFile, ScanFeatures, ReviewLabel
from app.routers.scans import require_scan
from app.routers.ml import LabelResponse
from app.schemas.api import ScanResponse, ScanFeaturesResponse, ScanFileResponse, FindingResponse
from app.services.datasets import require_eligible
from app.services.risk import score_scan

router = APIRouter(prefix="/scans", tags=["Reports"])
Db = Annotated[Session, Depends(get_db)]
FINDING_LIMIT = 1000


@router.get("/{scan_id}/export")
def export_scan(scan_id: UUID, db: Db):
    scan = require_scan(db, scan_id)
    if scan.status not in ("completed", "partial", "failed", "canceled"):
        raise ApiError(409, "scan_not_finished", "Report requires a terminal scan.")
    features = db.get(ScanFeatures, scan_id)
    label = db.get(ReviewLabel, scan_id)
    files = db.scalars(select(ScanFile).where(ScanFile.scan_id == scan_id).order_by(ScanFile.path)).all()
    count = db.scalar(select(func.count()).select_from(Finding).where(Finding.scan_id == scan_id)) or 0
    findings = db.scalars(
        select(Finding).where(Finding.scan_id == scan_id)
        .order_by(Finding.start_line, Finding.id).limit(FINDING_LIMIT)
    ).all()
    try:
        risk = {"status": "ready", **score_scan(*require_eligible(db, scan_id))}
    except ApiError as error:
        risk = {"status": "unavailable", "reason": error.code}
    body = {
        "format": "vindex-scan-report-v1",
        "scan": ScanResponse.model_validate(scan),
        "files": [ScanFileResponse.model_validate(file) for file in files],
        "findings": [FindingResponse.model_validate(finding) for finding in findings],
        "finding_count": count, "findings_truncated": count > FINDING_LIMIT,
        "features": ScanFeaturesResponse.model_validate(features) if features else None,
        "manual_label": LabelResponse.model_validate(label) if label else None,
        "risk": risk,
    }
    return JSONResponse(jsonable_encoder(body), headers={
        "Content-Disposition": f'attachment; filename="vindex-scan-{scan_id}.json"',
        "Cache-Control": "no-store",
    })
