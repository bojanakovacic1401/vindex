from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import ApiError
from app.models import Finding
from app.schemas.api import FindingResponse

router = APIRouter(prefix="/findings", tags=["Findings"])
Db = Annotated[Session, Depends(get_db)]


@router.get("/{finding_id}", response_model=FindingResponse)
def finding_detail(finding_id: UUID, db: Db):
    finding = db.get(Finding, finding_id)
    if finding is None:
        raise ApiError(404, "finding_not_found", "Finding not found.")
    return finding
