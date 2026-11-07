"""add OCR failure metadata and word bounding boxes

Revision ID: c4d1e2f3a4b5
Revises: 8b7f5c2e9a10
Create Date: 2026-11-07
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4d1e2f3a4b5"
down_revision: Union[str, None] = "8b7f5c2e9a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("evidence", sa.Column("failure_reason", sa.Text(), nullable=True))
    op.create_table(
        "evidence_page_words",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("page_id", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(length=255), nullable=False),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["page_id"], ["evidence_pages.id"], ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("evidence_page_words")
    op.drop_column("evidence", "failure_reason")
