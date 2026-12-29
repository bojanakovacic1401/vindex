"""Manual review labels for reproducible dataset export.

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "review_labels",
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(32), nullable=False),
        sa.Column("rubric_version", sa.String(48), nullable=False),
        sa.Column("labeled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("label IN ('routine_review', 'review_advised', 'uncertain')", name="ck_review_label_value"),
        sa.ForeignKeyConstraint(["scan_id"], ["scan_features.scan_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("scan_id"),
    )


def downgrade():
    op.drop_table("review_labels")
