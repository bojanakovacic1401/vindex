from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, String, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Scan(Base):
    __tablename__ = "scans"
    __table_args__ = (
        ForeignKeyConstraint(
            ["repo_id", "pr_id"], ["pull_requests.repo_id", "pull_requests.id"],
            name="fk_scan_repo_pr", ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partial', 'failed', 'canceled')",
            name="ck_scan_status",
        ),
        CheckConstraint("progress BETWEEN 0 AND 100", name="ck_scan_progress"),
        CheckConstraint("skipped_count >= 0", name="ck_scan_skipped"),
        Index("ix_scan_repo_created", "repo_id", "created_at"),
        Index(
            "uq_scan_active_snapshot",
            "pr_id", "base_sha", "head_sha", "config_hash",
            unique=True,
            postgresql_where=text("status IN ('queued', 'running', 'completed')"),
            sqlite_where=text("status IN ('queued', 'running', 'completed')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    repo_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("repositories.id", ondelete="CASCADE"))
    pr_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    base_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    head_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="queued", server_default="queued")
    max_python_files: Mapped[int | None] = mapped_column(Integer)
    processed_files: Mapped[int | None] = mapped_column(Integer, default=0)
    total_files: Mapped[int | None] = mapped_column(Integer)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScanFile(Base):
    __tablename__ = "scan_files"
    __table_args__ = (
        UniqueConstraint("scan_id", "path", name="uq_scan_file_path"),
        UniqueConstraint("scan_id", "id", name="uq_scan_file_id"),
        CheckConstraint("additions >= 0 AND deletions >= 0", name="ck_file_diff_counts"),
        CheckConstraint(
            "analysis_state IN ('pending', 'analyzed', 'skipped', 'failed')",
            name="ck_file_analysis_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    scan_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("scans.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    language: Mapped[str | None] = mapped_column(String(80))
    additions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deletions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysis_state: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    skip_reason: Mapped[str | None] = mapped_column(String(255))
