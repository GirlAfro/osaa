"""add PAN detection metadata and sanitised image storage

Revision ID: e7f8a9b0c1d2
Revises: d5e6f7a8b9c0
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e7f8a9b0c1d2"
down_revision: Union[str, None] = "d5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "evidence",
        "status",
        existing_type=sa.String(length=20),
        type_=sa.String(length=40),
        existing_nullable=False,
    )
    op.add_column("evidence", sa.Column("redacted_image_path", sa.String(length=1024), nullable=True))
    op.add_column("evidence", sa.Column("sanitisation_decided_by", sa.Integer(), nullable=True))
    op.add_column("evidence", sa.Column("sanitisation_decided_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("evidence", sa.Column("sanitisation_comment", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_evidence_sanitisation_decided_by_users",
        "evidence",
        "users",
        ["sanitisation_decided_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "pan_detections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("page_id", sa.Integer(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("method", sa.String(length=30), nullable=False),
        sa.Column("ocr_confidence", sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(["page_id"], ["evidence_pages.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("pan_detections")
    op.drop_constraint("fk_evidence_sanitisation_decided_by_users", "evidence", type_="foreignkey")
    op.drop_column("evidence", "sanitisation_comment")
    op.drop_column("evidence", "sanitisation_decided_at")
    op.drop_column("evidence", "sanitisation_decided_by")
    op.drop_column("evidence", "redacted_image_path")
    op.alter_column(
        "evidence",
        "status",
        existing_type=sa.String(length=40),
        type_=sa.String(length=20),
        existing_nullable=False,
    )
