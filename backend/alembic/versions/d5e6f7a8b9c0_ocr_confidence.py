"""add OCR confidence and manual review metadata

Revision ID: d5e6f7a8b9c0
Revises: c4d1e2f3a4b5
Create Date: 2026-11-07
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, None] = "c4d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("evidence", sa.Column("manual_check_required", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("evidence_pages", sa.Column("ocr_confidence", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("evidence_pages", "ocr_confidence")
    op.drop_column("evidence", "manual_check_required")
