"""link findings to chat draft messages"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "m9b0c1d2e3f4"
down_revision: Union[str, None] = "l8a9b0c1d2e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("findings", sa.Column("source_chat_message_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_findings_source_chat_message_id_ai_chat_messages",
        "findings",
        "ai_chat_messages",
        ["source_chat_message_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_findings_source_chat_message_id_ai_chat_messages", "findings", type_="foreignkey")
    op.drop_column("findings", "source_chat_message_id")
