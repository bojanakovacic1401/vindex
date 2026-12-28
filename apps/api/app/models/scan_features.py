from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, JSON, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ScanFeatures(Base):
    __tablename__ = "scan_features"

    scan_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("scans.id", ondelete="CASCADE"), primary_key=True,
    )
    schema_version: Mapped[str] = mapped_column(String(48), nullable=False)
    features: Mapped[dict] = mapped_column(JSON, nullable=False)
    eligible_for_training: Mapped[bool] = mapped_column(Boolean, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
