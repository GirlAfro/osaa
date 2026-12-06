"""add PCI DSS catalogue metadata"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "n0c1d2e3f4g5"
down_revision: Union[str, None] = "m9b0c1d2e3f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("criteria", sa.Column("testing_procedures", sa.JSON(), nullable=True))
    op.add_column("criteria", sa.Column("principal", sa.String(length=20), nullable=True))
    op.add_column("criteria", sa.Column("principal_title", sa.String(length=255), nullable=True))
    op.add_column("criteria", sa.Column("section", sa.String(length=20), nullable=True))
    op.add_column("criteria", sa.Column("section_title", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("criteria", "section_title")
    op.drop_column("criteria", "section")
    op.drop_column("criteria", "principal_title")
    op.drop_column("criteria", "principal")
    op.drop_column("criteria", "testing_procedures")
