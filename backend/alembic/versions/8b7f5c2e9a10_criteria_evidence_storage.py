"""criteria and evidence upload extraction metadata

Revision ID: 8b7f5c2e9a10
Revises: 64465d0f63ea
Create Date: 2026-11-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8b7f5c2e9a10"
down_revision: Union[str, None] = "64465d0f63ea"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "criteria",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("standard_version", sa.String(length=20), nullable=False, server_default="4.0.1"),
        sa.Column("requirement_id", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("assessment_question", sa.Text(), nullable=False, server_default=""),
    )

    with op.batch_alter_table("evidence", schema=None) as batch_op:
        batch_op.add_column(sa.Column("criterion_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("storage_path", sa.String(length=1024), nullable=True))
        batch_op.add_column(sa.Column("sha256", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("size_bytes", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("content_type", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("status", sa.String(length=20), nullable=False, server_default="UPLOADED"))
        batch_op.create_foreign_key(
            "fk_evidence_criterion_id_criteria",
            "criteria",
            ["criterion_id"],
            ["id"],
            ondelete="SET NULL",
        )

    op.create_table(
        "evidence_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("evidence_id", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("method", sa.String(length=30), nullable=False),
        sa.ForeignKeyConstraint(["evidence_id"], ["evidence.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("evidence_id", "page_number", name="uq_evidence_pages_evidence_page"),
    )


def downgrade() -> None:
    op.drop_table("evidence_pages")
    with op.batch_alter_table("evidence", schema=None) as batch_op:
        batch_op.drop_constraint("fk_evidence_criterion_id_criteria", type_="foreignkey")
        batch_op.drop_column("status")
        batch_op.drop_column("content_type")
        batch_op.drop_column("size_bytes")
        batch_op.drop_column("sha256")
        batch_op.drop_column("storage_path")
        batch_op.drop_column("criterion_id")
    op.drop_table("criteria")
