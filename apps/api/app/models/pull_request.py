from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index,
    Integer, String, Text, UniqueConstraint, Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PullRequest(Base):
    __tablename__ = "pull_requests"
    __table_args__ = (
        UniqueConstraint("repo_id", "number", name="uq_pr_repo_number"),
        UniqueConstraint("repo_id", "id", name="uq_pr_repo_id"),
        CheckConstraint("number > 0", name="ck_pr_number_positive"),
        CheckConstraint("state IN ('open', 'closed')", name="ck_pr_state"),
        Index("ix_pr_repo_updated", "repo_id", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    repo_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("repositories.id", ondelete="CASCADE"))
    provider_pr_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String(12), nullable=False)
    author_login: Mapped[str | None] = mapped_column(String(100))
    draft: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    base_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    head_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    base_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    head_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
