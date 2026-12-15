from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import sqlalchemy as sa

from app.models import Evidence


_MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "alembic"
    / "versions"
    / "r3s4t5u6v7_evidence_sanitisation_decisions.py"
)
_SPEC = spec_from_file_location("evidence_sanitisation_migration", _MIGRATION_PATH)
assert _SPEC is not None and _SPEC.loader is not None
migration = module_from_spec(_SPEC)
_SPEC.loader.exec_module(migration)


def _column(name, column_type, *, nullable=True, default=None):
    return {
        "name": name,
        "type": column_type,
        "nullable": nullable,
        "default": default,
    }


def _configure(monkeypatch, columns, foreign_keys=None):
    connection = SimpleNamespace(dialect=SimpleNamespace(default_schema_name="public"))
    inspector = Mock()
    inspector.get_columns.return_value = columns
    inspector.get_foreign_keys.return_value = foreign_keys or []
    alembic_op = Mock()
    alembic_op.get_bind.return_value = connection
    monkeypatch.setattr(migration, "op", alembic_op)
    monkeypatch.setattr(migration, "inspect", Mock(return_value=inspector))
    return alembic_op


def _full_columns(status_length=40):
    return [
        _column("status", sa.String(status_length), nullable=False, default="'UPLOADED'"),
        _column("sanitisation_decided_by", sa.Integer()),
        _column("sanitisation_decided_at", sa.DateTime(timezone=True)),
        _column("sanitisation_comment", sa.Text()),
    ]


# FR-13: preserve sanitisation decision metadata across fresh and existing schemas.
def test_upgrade_adds_missing_decision_fields_to_legacy_schema(monkeypatch):
    alembic_op = _configure(
        monkeypatch,
        [_column("status", sa.String(20), nullable=False, default="'UPLOADED'")],
    )

    migration.upgrade()

    alembic_op.alter_column.assert_called_once()
    assert alembic_op.add_column.call_count == 3
    alembic_op.create_foreign_key.assert_called_once()


def test_upgrade_preserves_existing_complete_schema_and_reviewer_key(monkeypatch):
    foreign_key = {
        "name": "legacy_reviewer_key",
        "constrained_columns": ["sanitisation_decided_by"],
        "referred_schema": "public",
        "referred_table": "users",
        "referred_columns": ["id"],
        "options": {"ondelete": "RESTRICT"},
    }
    alembic_op = _configure(monkeypatch, _full_columns(), [foreign_key])

    migration.upgrade()

    alembic_op.alter_column.assert_not_called()
    alembic_op.add_column.assert_not_called()
    alembic_op.create_foreign_key.assert_not_called()


def test_upgrade_preserves_status_capacity_above_forty(monkeypatch):
    alembic_op = _configure(monkeypatch, _full_columns(64))

    migration.upgrade()

    alembic_op.alter_column.assert_not_called()
    assert alembic_op.add_column.call_count == 0


def test_upgrade_handles_partially_populated_schema(monkeypatch):
    columns = [
        _column("status", sa.String(40), nullable=False),
        _column("sanitisation_decided_by", sa.Integer()),
    ]
    foreign_key = {
        "name": "existing_reviewer_key",
        "constrained_columns": ["sanitisation_decided_by"],
        "referred_schema": None,
        "referred_table": "users",
        "referred_columns": ["id"],
        "options": {"ondelete": "RESTRICT"},
    }
    alembic_op = _configure(monkeypatch, columns, [foreign_key])

    migration.upgrade()

    assert alembic_op.add_column.call_count == 2
    alembic_op.create_foreign_key.assert_not_called()


def test_upgrade_rejects_incompatible_decision_column(monkeypatch):
    columns = [
        _column("status", sa.String(40), nullable=False),
        _column("sanitisation_decided_by", sa.String(20)),
    ]
    alembic_op = _configure(monkeypatch, columns)

    with pytest.raises(RuntimeError, match="must use INTEGER"):
        migration.upgrade()

    alembic_op.alter_column.assert_not_called()
    alembic_op.add_column.assert_not_called()


def test_upgrade_rejects_text_status_column(monkeypatch):
    alembic_op = _configure(monkeypatch, [_column("status", sa.Text(), nullable=False)])

    with pytest.raises(RuntimeError, match="VARCHAR-compatible"):
        migration.upgrade()

    alembic_op.alter_column.assert_not_called()
    alembic_op.add_column.assert_not_called()


def test_upgrade_rejects_conflicting_reviewer_foreign_key(monkeypatch):
    foreign_key = {
        "name": "conflicting_reviewer_key",
        "constrained_columns": ["sanitisation_decided_by"],
        "referred_schema": "public",
        "referred_table": "users",
        "referred_columns": ["id"],
        "options": {"ondelete": "CASCADE"},
    }
    alembic_op = _configure(monkeypatch, _full_columns(), [foreign_key])

    with pytest.raises(RuntimeError, match="Conflicting sanitisation reviewer"):
        migration.upgrade()

    alembic_op.create_foreign_key.assert_not_called()


def test_downgrade_is_protected_from_removing_preexisting_metadata():
    with pytest.raises(RuntimeError, match="Automatic downgrade is unsafe"):
        migration.downgrade()


# FR-10: the ORM must represent every supported evidence status capacity.
def test_evidence_status_orm_capacity_is_forty():
    assert Evidence.__table__.c.status.type.length == 40
