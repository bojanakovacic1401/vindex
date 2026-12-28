from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, ForeignKeyConstraint, Index, Integer,
    String, Text, UniqueConstraint, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["scan_id", "file_id"], ["scan_files.scan_id", "scan_files.id"],
            name="fk_finding_scan_file", ondelete="CASCADE",
        ),
        UniqueConstraint("scan_id", "fingerprint", name="uq_finding_fingerprint"),
        CheckConstraint("severity IN ('high', 'medium', 'low', 'info')", name="ck_finding_severity"),
        CheckConstraint(
            "review_status IN ('open', 'accepted', 'dismissed', 'resolved')",
            name="ck_finding_review_status",
        ),
        CheckConstraint("start_line > 0 AND end_line >= start_line", name="ck_finding_line_range"),
        Index("ix_finding_scan_severity", "scan_id", "severity"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    scan_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    file_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    rule_id: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(12), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_ref: Mapped[str | None] = mapped_column(String(255))
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
