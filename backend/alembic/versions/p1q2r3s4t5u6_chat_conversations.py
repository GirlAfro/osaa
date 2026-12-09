"""add private AI chat conversations"""

from alembic import op
import sqlalchemy as sa


revision = "p1q2r3s4t5u6"
down_revision = "o1p2q3r4s5t6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("engagement_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("criterion_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=60), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["engagement_id"], ["engagements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["criterion_id"], ["criteria.id"], ondelete="RESTRICT"),
    )
    op.add_column(
        "ai_chat_messages",
        sa.Column("conversation_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_ai_chat_messages_conversation_id", "ai_chat_messages", "ai_conversations",
        ["conversation_id"], ["id"], ondelete="CASCADE",
    )
    bind = op.get_bind()
    rows = list(bind.execute(sa.text(
        "SELECT id, engagement_id, user_id, criterion_id, role, content, created_at "
        "FROM ai_chat_messages ORDER BY created_at, id"
    )).mappings())
    conversations: dict[tuple[int, int], int] = {}
    for row in rows:
        key = (row["engagement_id"], row["user_id"])
        if key not in conversations:
            title = row["content"][:60] if row["role"] == "user" else "Legacy conversation"
            bind.execute(sa.text(
                "INSERT INTO ai_conversations (engagement_id, user_id, criterion_id, title, created_at, updated_at) "
                "VALUES (:engagement_id, :user_id, :criterion_id, :title, :created_at, :updated_at)"
            ), {"engagement_id": key[0], "user_id": key[1], "criterion_id": row["criterion_id"],
                "title": title, "created_at": row["created_at"], "updated_at": row["created_at"]})
            conversations[key] = bind.execute(sa.text(
                "SELECT id FROM ai_conversations WHERE engagement_id=:engagement_id AND user_id=:user_id "
                "ORDER BY id DESC LIMIT 1"
            ), {"engagement_id": key[0], "user_id": key[1]}).scalar_one()
        elif row["role"] == "user":
            bind.execute(sa.text(
                "UPDATE ai_conversations SET title=:title, criterion_id=:criterion_id "
                "WHERE id=:conversation_id AND title='Legacy conversation'"
            ), {"title": row["content"][:60], "criterion_id": row["criterion_id"],
                "conversation_id": conversations[key]})
        bind.execute(sa.text("UPDATE ai_chat_messages SET conversation_id=:conversation_id WHERE id=:id"),
                     {"conversation_id": conversations[key], "id": row["id"]})


def downgrade() -> None:
    op.drop_constraint("fk_ai_chat_messages_conversation_id", "ai_chat_messages", type_="foreignkey")
    op.drop_column("ai_chat_messages", "conversation_id")
    op.drop_table("ai_conversations")
