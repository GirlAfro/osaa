"""add workpaper fields, assignments, and engagement creator"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "k7f8a9b0c1d2"
down_revision: Union[str, None] = "j6e7f8a9b0c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("engagements", sa.Column("created_by_user_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_engagements_created_by_user_id_users",
        "engagements",
        "users",
        ["created_by_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    for column in (
        sa.Column("procedures", sa.JSON(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("justification", sa.Text(), nullable=True),
    ):
        op.add_column("finding_versions", column)
    op.create_table(
        "engagement_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("engagement_id", sa.Integer(), nullable=False),
        sa.Column("criterion_id", sa.Integer(), nullable=False),
        sa.Column("assessor_user_id", sa.Integer(), nullable=False),
        sa.Column("assigned_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["engagement_id"], ["engagements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["criterion_id"], ["criteria.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assessor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("engagement_id", "criterion_id", name="uq_engagement_assignments_engagement_criterion"),
    )


def downgrade() -> None:
    op.drop_table("engagement_assignments")
    op.drop_column("finding_versions", "justification")
    op.drop_column("finding_versions", "notes")
    op.drop_column("finding_versions", "procedures")
    op.drop_constraint("fk_engagements_created_by_user_id_users", "engagements", type_="foreignkey")
    op.drop_column("engagements", "created_by_user_id")
