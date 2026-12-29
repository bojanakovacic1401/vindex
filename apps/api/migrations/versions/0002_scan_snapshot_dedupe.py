"""Prevent duplicate active/completed scan snapshots.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_scan_active_snapshot", "scans",
        ["pr_id", "base_sha", "head_sha", "config_hash"], unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running', 'completed')"),
        sqlite_where=sa.text("status IN ('queued', 'running', 'completed')"),
    )


def downgrade():
    op.drop_index("uq_scan_active_snapshot", table_name="scans")
