from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ReviewLabel(Base):
    __tablename__ = "review_labels"
    __table_args__ = (
        CheckConstraint("label IN ('routine_review', 'review_advised', 'uncertain')", name="ck_review_label_value"),
    )

    scan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("scan_features.scan_id", ondelete="CASCADE"), primary_key=True,
    )
    label: Mapped[str] = mapped_column(String(32), nullable=False)
    rubric_version: Mapped[str] = mapped_column(String(48), nullable=False)
    labeled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
