from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ScanContextChunk(Base):
    __tablename__ = "scan_context_chunks"
    __table_args__ = (
        ForeignKeyConstraint(["scan_id", "file_id"], ["scan_files.scan_id", "scan_files.id"], ondelete="CASCADE", name="fk_context_scan_file"),
        UniqueConstraint("file_id", "kind", "start_line", "end_line", name="uq_context_range"),
        CheckConstraint("kind IN ('module', 'function', 'async_function', 'class')", name="ck_context_kind"),
        CheckConstraint("start_line > 0 AND end_line >= start_line AND changed_lines >= 0", name="ck_context_range"),
        Index("ix_context_scan_file", "scan_id", "file_id"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    scan_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    file_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    blob_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(48), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    changed_lines: Mapped[int] = mapped_column(Integer, nullable=False)


class FindingReviewEvent(Base):
    __tablename__ = "finding_review_events"
    __table_args__ = (
        CheckConstraint("previous_status IN ('open', 'accepted', 'dismissed', 'resolved')", name="ck_review_event_previous"),
        CheckConstraint("new_status IN ('open', 'accepted', 'dismissed', 'resolved')", name="ck_review_event_new"),
        Index("ix_review_event_finding_created", "finding_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    finding_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("findings.id", ondelete="CASCADE"), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(16), nullable=False)
    new_status: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
