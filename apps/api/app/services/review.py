"""Atomic local human review state and append-only event history."""
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import Finding, FindingReviewEvent, Scan


def change_status(db: Session, finding_id: UUID, expected: str, status: str, note: str | None):
    finding = db.scalar(select(Finding).where(Finding.id==finding_id).with_for_update())
    if finding is None:
        raise ApiError(404,"finding_not_found","Finding not found.")
    scan = db.get(Scan,finding.scan_id)
    if scan is None or scan.status not in ("completed","partial"):
        raise ApiError(409,"scan_not_reviewable","Only persisted reviewable scans can be annotated.")
    note = note.strip() if note else None
    if status in ("dismissed","resolved") and not note:
        raise ApiError(422,"review_note_required","Record a brief reason for dismissal or manual resolution.")
    if finding.review_status != expected:
        raise ApiError(409,"review_status_conflict","The finding status changed. Refresh and try again.")
    if expected==status and not note:
        return finding
    result = db.execute(update(Finding).where(Finding.id==finding_id,Finding.review_status==expected)
                        .values(review_status=status).execution_options(synchronize_session=False))
    if result.rowcount!=1:
        db.rollback()
        raise ApiError(409,"review_status_conflict","The finding status changed. Refresh and try again.")
    db.add(FindingReviewEvent(finding_id=finding_id,previous_status=expected,new_status=status,note=note))
    db.commit()
    db.refresh(finding)
    return finding
