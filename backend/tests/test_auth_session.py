from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.config import settings
from app.models import AuditLog
from app.security import create_access_token
from conftest import TEST_PASSWORD, login_headers


def test_logout_revokes_current_token(client, db_session, demo_users):
    headers = login_headers(client, demo_users["admin"].email)
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert db_session.scalar(__import__("sqlalchemy", fromlist=["select"]).select(AuditLog).where(AuditLog.action == "logout"))


def test_deactivation_rejects_an_existing_token(client, db_session, demo_users):
    headers = login_headers(client, demo_users["assessor"].email)
    admin_headers = login_headers(client, demo_users["admin"].email)
    assert client.patch(f"/api/users/{demo_users['assessor'].id}", headers=admin_headers, json={"is_active": False}).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_expired_token_is_rejected_without_sleep(client, demo_users):
    frozen = datetime.now(UTC) - timedelta(minutes=16)
    token = create_access_token(demo_users["admin"].id, now=frozen)
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_successful_login_resets_failed_attempt_counter(client, db_session, demo_users):
    user = demo_users["admin"]
    user.failed_login_attempts = 3
    db_session.commit()
    assert client.post("/api/auth/login", data={"username": user.email, "password": TEST_PASSWORD}).status_code == 200
    assert user.failed_login_attempts == 0


def test_lockout_at_ten_failures_and_expiry_resets(client, db_session, demo_users):
    url = "/api/auth/login"
    for _ in range(9):
        assert client.post(url, data={"username": demo_users["admin"].email, "password": "wrong"}).status_code == 401
    assert db_session.get(type(demo_users["admin"]), demo_users["admin"].id).failed_login_attempts == 9
    assert client.post(url, data={"username": demo_users["admin"].email, "password": "wrong"}).status_code == 401
    assert client.post(url, data={"username": demo_users["admin"].email, "password": TEST_PASSWORD}).status_code == 401
    user = db_session.get(type(demo_users["admin"]), demo_users["admin"].id)
    user.locked_until = datetime.now(UTC).replace(year=2020)
    db_session.commit()
    assert client.post(url, data={"username": demo_users["admin"].email, "password": TEST_PASSWORD}).status_code == 200
    assert user.failed_login_attempts == 0


@pytest.mark.parametrize("configured_minutes,expected_minutes", [(14, 14), (15, 15), (16, 15)])
def test_access_token_lifetime_is_capped_at_fifteen_minutes(client, demo_users, monkeypatch, configured_minutes, expected_minutes):
    monkeypatch.setattr(settings, "access_token_minutes", configured_minutes)
    frozen = datetime(2026, 1, 1, tzinfo=UTC)
    payload = jwt.decode(create_access_token(demo_users["admin"].id, now=frozen), options={"verify_signature": False})
    assert payload["exp"] - payload["iat"] == expected_minutes * 60
