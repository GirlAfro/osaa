import pytest
from pydantic import ValidationError

from app.schemas import EvidenceCreate, ObservationUpdate, UserCreate
from app.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_user_create_normalizes_email_and_rejects_extra_fields() -> None:
    user = UserCreate(
        email="LEAD@OSAA.LOCAL",
        full_name="Demo Lead",
        password="TEST_ONLY_SCHEMA_PASSWORD_NOT_REUSABLE",
        role="lead_assessor",
    )

    assert str(user.email) == "lead@osaa.local"
    with pytest.raises(ValidationError):
        UserCreate(
            email="lead@osaa.local",
            full_name="Demo Lead",
            password="TEST_ONLY_SCHEMA_PASSWORD_NOT_REUSABLE",
            role="lead_assessor",
            is_active=True,
        )


def test_literal_fields_and_optional_update_are_validated() -> None:
    with pytest.raises(ValidationError):
        EvidenceCreate(type="spreadsheet", title="Unknown type", collected_at="2026-10-22T10:00:00Z")

    assert ObservationUpdate().model_dump(exclude_unset=True) == {}
    assert ObservationUpdate(evidence_ids=[]).model_dump(exclude_unset=True) == {"evidence_ids": []}


def test_password_hashing_and_access_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.security.settings.jwt_secret", "unit-test-signing-key-at-least-32-bytes")
    test_password = "TEST_ONLY_HASH_PASSWORD_NOT_REUSABLE"
    password_hash = hash_password(test_password)

    assert password_hash != test_password
    assert verify_password(test_password, password_hash)
    assert not verify_password("TEST_ONLY_WRONG_PASSWORD", password_hash)
    assert not verify_password("anything", "not-a-valid-hash")

    token = create_access_token(42)
    assert decode_access_token(token) == 42
    assert decode_access_token("not-a-jwt") is None