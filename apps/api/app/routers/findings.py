from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import FindingReviewEvent
from app.schemas.api import FindingResponse, Page
from app.services.explanations import explain_finding, require_finding
from app.services.review import change_status

router = APIRouter(prefix="/findings", tags=["Findings"])
Db = Annotated[Session, Depends(get_db)]
ReviewStatus = Literal["open", "accepted", "dismissed", "resolved"]


class ReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_status: ReviewStatus
    status: ReviewStatus
    note: str | None = Field(default=None,max_length=1000)


class ReviewEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    finding_id: UUID
    previous_status: ReviewStatus
    new_status: ReviewStatus
    note: str | None
    created_at: datetime


class ExplanationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["grounded","ollama"] = "grounded"


@router.get("/{finding_id}", response_model=FindingResponse)
def finding_detail(finding_id: UUID, db: Db):
    return require_finding(db,finding_id)


@router.post("/{finding_id}/explanation")
def explanation(finding_id: UUID,payload: ExplanationRequest, db: Db):
    return explain_finding(db,finding_id,payload.mode)


@router.patch("/{finding_id}/review",response_model=FindingResponse)
def review(finding_id: UUID,payload: ReviewUpdate,db: Db):
    return change_status(db,finding_id,payload.expected_status,payload.status,payload.note)


@router.get("/{finding_id}/review-history",response_model=Page[ReviewEventResponse])
def review_history(finding_id: UUID,db: Db,
                   limit: Annotated[int,Query(ge=1,le=100)]=30,
                   offset: Annotated[int,Query(ge=0)]=0):
    require_finding(db,finding_id)
    conditions=(FindingReviewEvent.finding_id==finding_id,)
    total=db.scalar(select(func.count()).select_from(FindingReviewEvent).where(*conditions)) or 0
    rows=db.scalars(select(FindingReviewEvent).where(*conditions)
                    .order_by(FindingReviewEvent.created_at.desc(),FindingReviewEvent.id)
                    .offset(offset).limit(limit)).all()
    return {"items":rows,"total":total,"limit":limit,"offset":offset}
