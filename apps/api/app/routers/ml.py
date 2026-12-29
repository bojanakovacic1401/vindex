"""Label collection, model inspection and independent PR-level risk scoring."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import ReviewLabel
from app.routers.scans import require_scan
from app.services.datasets import dataset_summary, remove_label, require_eligible, set_label
from app.services.risk import active_model, model_card, score_scan

router = APIRouter(tags=["Machine Learning"])
Db = Annotated[Session, Depends(get_db)]


class LabelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Literal["routine_review", "review_advised", "uncertain"]
    # User attests to manual review, not automatic labels from existing model/rules.
    reviewed_independently: Literal[True]


class LabelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    scan_id: UUID
    label: str
    rubric_version: str
    labeled_at: datetime


@router.put("/scans/{scan_id}/label", response_model=LabelResponse)
def label_scan(scan_id: UUID, payload: LabelCreate, db: Db):
    return set_label(db, scan_id, payload.label)


@router.get("/scans/{scan_id}/label", response_model=LabelResponse)
def get_label(scan_id: UUID, db: Db):
    require_scan(db, scan_id)
    row = db.get(ReviewLabel, scan_id)
    if row is None:
        raise ApiError(404, "label_not_found", "No manual label for this scan.")
    return row


@router.delete("/scans/{scan_id}/label", status_code=204)
def delete_label(scan_id: UUID, db: Db):
    remove_label(db, scan_id)
    return Response(status_code=204)


@router.get("/ml/dataset/summary")
def summary(db: Db):
    return dataset_summary(db)


@router.get("/models")
def list_models():
    try:
        model, version = active_model()
    except ApiError as error:
        return {"status": "unavailable", "reason": error.code, "items": []}
    return {"status": "ready", "items": [model_card(model, version)]}


@router.get("/models/current")
def current_model():
    return model_card(*active_model())


@router.get("/models/{model_version}")
def model_detail(model_version: str):
    model, version = active_model()
    if model_version != version:
        raise ApiError(404, "model_not_found", "Only the explicitly configured model is available.")
    return model_card(model, version)


@router.get("/scans/{scan_id}/risk")
def scan_risk(scan_id: UUID, db: Db):
    return score_scan(*require_eligible(db, scan_id))
