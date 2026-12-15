"""persist evidence sanitisation decisions"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "r3s4t5u6v7"
down_revision = "q2r3s4t5u6"
branch_labels = None
depends_on = None

STATUS_LENGTH = 40
REVIEWER_COLUMN = "sanitisation_decided_by"
DECISION_COLUMNS = {
    REVIEWER_COLUMN: sa.Integer(),
    "sanitisation_decided_at": sa.DateTime(timezone=True),
    "sanitisation_comment": sa.Text(),
}


def _column_map(connection) -> dict[str, dict]:
    return {column["name"]: column for column in inspect(connection).get_columns("evidence")}


def _status_needs_widening(column: dict) -> bool:
    column_type = column["type"]
    if isinstance(column_type, sa.Text) or not isinstance(column_type, sa.String):
        raise RuntimeError("evidence.status must use a VARCHAR-compatible type")
    length = column_type.length
    return length is not None and length < STATUS_LENGTH


def _validate_decision_column(name: str, column: dict) -> None:
    if not column.get("nullable", False):
        raise RuntimeError(f"evidence.{name} must be nullable")
    column_type = column["type"]
    if name == REVIEWER_COLUMN and not isinstance(column_type, sa.Integer):
        raise RuntimeError(f"evidence.{name} must use INTEGER")
    if name == "sanitisation_decided_at":
        if not isinstance(column_type, sa.DateTime) or column_type.timezone is not True:
            raise RuntimeError("evidence.sanitisation_decided_at must be timezone-aware")
    if name == "sanitisation_comment" and not isinstance(column_type, sa.Text):
        raise RuntimeError("evidence.sanitisation_comment must use TEXT")


def _is_compatible_reviewer_fk(foreign_key: dict, default_schema: str | None) -> bool:
    referred_schema = foreign_key.get("referred_schema")
    ondelete = str(foreign_key.get("options", {}).get("ondelete", "")).upper()
    return (
        foreign_key.get("constrained_columns") == [REVIEWER_COLUMN]
        and foreign_key.get("referred_table") == "users"
        and foreign_key.get("referred_columns") == ["id"]
        and referred_schema in {None, default_schema}
        and ondelete == "RESTRICT"
    )


def _validate_reviewer_foreign_keys(connection) -> bool:
    inspector = inspect(connection)
    default_schema = connection.dialect.default_schema_name
    compatible = False
    for foreign_key in inspector.get_foreign_keys("evidence"):
        if foreign_key.get("constrained_columns") != [REVIEWER_COLUMN]:
            continue
        if not _is_compatible_reviewer_fk(foreign_key, default_schema):
            raise RuntimeError("Conflicting sanitisation reviewer foreign key exists")
        compatible = True
    return compatible


def upgrade() -> None:
    connection = op.get_bind()
    columns = _column_map(connection)
    status_column = columns.get("status")
    if status_column is None:
        raise RuntimeError("evidence.status is required before sanitisation migration")
    widen_status = _status_needs_widening(status_column)
    for name in DECISION_COLUMNS:
        column = columns.get(name)
        if column is not None:
            _validate_decision_column(name, column)
    reviewer_foreign_key_exists = _validate_reviewer_foreign_keys(connection)

    if widen_status:
        op.alter_column(
            "evidence",
            "status",
            existing_type=status_column["type"],
            type_=sa.String(length=STATUS_LENGTH),
            existing_nullable=status_column["nullable"],
            existing_server_default=status_column.get("default"),
        )
    for name, column_type in DECISION_COLUMNS.items():
        if name not in columns:
            op.add_column("evidence", sa.Column(name, column_type, nullable=True))
    if not reviewer_foreign_key_exists:
        op.create_foreign_key(
            "fk_evidence_sanitisation_decided_by_users",
            "evidence",
            "users",
            [REVIEWER_COLUMN],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    raise RuntimeError(
        "Automatic downgrade is unsafe: sanitisation columns and metadata may predate this revision; review manually"
    )
