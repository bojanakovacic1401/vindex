"""Structural retrieval context and local manual finding review history.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "scan_context_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scan_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("blob_sha", sa.String(64), nullable=False),
        sa.Column("schema_version", sa.String(48), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("changed_lines", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["scan_id", "file_id"], ["scan_files.scan_id", "scan_files.id"], ondelete="CASCADE", name="fk_context_scan_file"),
        sa.UniqueConstraint("file_id", "kind", "start_line", "end_line", name="uq_context_range"),
        sa.CheckConstraint("kind IN ('module', 'function', 'async_function', 'class')", name="ck_context_kind"),
        sa.CheckConstraint("start_line > 0 AND end_line >= start_line AND changed_lines >= 0", name="ck_context_range"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_context_scan_file", "scan_context_chunks", ["scan_id", "file_id"])
    op.create_table(
        "finding_review_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("finding_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(16), nullable=False),
        sa.Column("new_status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["finding_id"], ["findings.id"], ondelete="CASCADE"),
        sa.CheckConstraint("previous_status IN ('open', 'accepted', 'dismissed', 'resolved')", name="ck_review_event_previous"),
        sa.CheckConstraint("new_status IN ('open', 'accepted', 'dismissed', 'resolved')", name="ck_review_event_new"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_review_event_finding_created", "finding_review_events", ["finding_id", "created_at"])


def downgrade():
    op.drop_index("ix_review_event_finding_created", table_name="finding_review_events")
    op.drop_table("finding_review_events")
    op.drop_index("ix_context_scan_file", table_name="scan_context_chunks")
    op.drop_table("scan_context_chunks")
