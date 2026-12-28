"""Persistent scan lifecycle and versioned feature vectors.

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("scans", sa.Column("stage", sa.String(32), server_default="queued", nullable=False))
    op.add_column("scans", sa.Column("max_python_files", sa.Integer(), nullable=True))
    op.add_column("scans", sa.Column("processed_files", sa.Integer(), nullable=True))
    op.add_column("scans", sa.Column("total_files", sa.Integer(), nullable=True))
    op.add_column("scans", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    # Existing scan history remains intact. Mark its stage using its real status.
    op.execute("UPDATE scans SET stage = status")
    op.create_table(
        "scan_features",
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column("schema_version", sa.String(48), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("eligible_for_training", sa.Boolean(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["scan_id"], ["scans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("scan_id"),
    )


def downgrade():
    op.drop_table("scan_features")
    for column in ("heartbeat_at", "total_files", "processed_files", "max_python_files", "stage"):
        op.drop_column("scans", column)
