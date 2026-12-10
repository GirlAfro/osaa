"""add structured audit trail fields"""

from alembic import op
import sqlalchemy as sa

revision = "q2r3s4t5u6"
down_revision = "p1q2r3s4t5u6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, column in (
        ("actor_role", sa.Column("actor_role", sa.String(30), nullable=True)),
        ("target_type", sa.Column("target_type", sa.String(100), nullable=True)),
        ("target_id", sa.Column("target_id", sa.String(64), nullable=True)),
        ("outcome", sa.Column("outcome", sa.String(20), nullable=True)),
        ("ip_address", sa.Column("ip_address", sa.String(64), nullable=True)),
    ):
        op.add_column("audit_logs", column)


def downgrade() -> None:
    for name in ("ip_address", "outcome", "target_id", "target_type", "actor_role"):
        op.drop_column("audit_logs", name)
