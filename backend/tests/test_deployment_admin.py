from unittest.mock import Mock

import pytest

from app.security import verify_password
from app.scripts.create_deployment_admin import (
    EXPECTED_DATABASE,
    EXPECTED_HOST,
    EXPECTED_PORT,
    EXPECTED_USERNAME,
    create_initial_admin,
    prompt_for_admin,
    validate_deployment_target,
)


def deployment_url() -> str:
    return f"postgresql+psycopg://{EXPECTED_USERNAME}@{EXPECTED_HOST}:{EXPECTED_PORT}/{EXPECTED_DATABASE}"


# NFR-05: initial administrator credentials must be validated and hashed.
def test_initial_admin_is_hashed_and_committed():
    db = Mock()
    db.scalar.side_effect = [None, None]

    user = create_initial_admin(db, "admin@example.test", "Deployment Admin", "SyntheticPass123")

    assert user.role == "admin"
    assert user.is_active is True
    assert user.password_hash != "SyntheticPass123"
    assert verify_password("SyntheticPass123", user.password_hash)
    db.commit.assert_called_once()


def test_existing_administrator_is_rejected_without_writes():
    db = Mock()
    db.scalar.return_value = Mock(role="admin")

    with pytest.raises(RuntimeError, match="administrator already exists"):
        create_initial_admin(db, "new-admin@example.test", "New Admin", "SyntheticPass123")

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_existing_account_is_rejected_without_modification():
    db = Mock()
    db.scalar.side_effect = [None, Mock(email="existing@example.test")]

    with pytest.raises(RuntimeError, match="already exists"):
        create_initial_admin(db, "existing@example.test", "Existing User", "SyntheticPass123")

    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_password_confirmation_mismatch_is_rejected(monkeypatch):
    monkeypatch.setattr("builtins.input", Mock(side_effect=["admin@example.test", "Deployment Admin"]))
    monkeypatch.setattr(
        "getpass.getpass",
        Mock(side_effect=["SyntheticPass123", "SyntheticDifferent123"]),
    )

    with pytest.raises(ValueError, match="confirmation"):
        prompt_for_admin()


def test_invalid_password_is_rejected_without_writes():
    db = Mock()

    with pytest.raises(ValueError, match="at least"):
        create_initial_admin(db, "admin@example.test", "Deployment Admin", "short")

    db.scalar.assert_not_called()
    db.add.assert_not_called()


def test_non_deployment_configuration_is_rejected():
    with pytest.raises(RuntimeError, match="production mode"):
        validate_deployment_target(deployment_url(), "development")


def test_verified_deployment_target_is_accepted():
    validate_deployment_target(deployment_url(), "production")


def test_missing_deployment_database_url_is_rejected():
    with pytest.raises(RuntimeError, match="requires DATABASE_URL"):
        validate_deployment_target(None, "production")


def test_non_demo_database_is_rejected():
    with pytest.raises(RuntimeError, match="deployment demo database"):
        validate_deployment_target(
            "postgresql+psycopg://osaa_demo_user@db:5432/other_database",
            "production",
        )


def test_flush_failure_rolls_back_creation():
    db = Mock()
    db.scalar.side_effect = [None, None]
    db.flush.side_effect = RuntimeError("synthetic database failure")

    with pytest.raises(RuntimeError, match="synthetic database failure"):
        create_initial_admin(db, "admin@example.test", "Deployment Admin", "SyntheticPass123")

    db.rollback.assert_called_once()
    db.commit.assert_not_called()
