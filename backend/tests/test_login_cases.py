"""Login partitions and three-point boundaries for the isolated test database."""

from datetime import UTC, datetime, timedelta

import pytest

from app.config import settings
from conftest import TEST_PASSWORD, login_headers


def sign_in(client, email, password=TEST_PASSWORD):
    return client.post("/api/auth/login", data={"username": email, "password": password})


@pytest.mark.parametrize("role", ["admin", "lead_assessor", "assessor"])
def test_login_identifies_correct_role(client, demo_users, lead_assessor, role):
    user = lead_assessor if role == "lead_assessor" else demo_users[role]
    headers = login_headers(client, user.email)
    profile = client.get("/api/auth/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["role"] == role


def test_login_normalises_email(client, demo_users):
    email = demo_users["assessor"].email
    assert sign_in(client, f"  {email.upper()}  ").status_code == 200


@pytest.mark.parametrize("email", ["missing@example.test", "invalid", "   "],
                         ids=["unknown", "malformed", "spaces"])
def test_unrecognised_identifier_is_refused(client, demo_users, email):
    response = sign_in(client, email)
    assert response.status_code == 401
    assert "access_token" not in response.json()


@pytest.mark.parametrize("password", ["incorrect", "   "], ids=["wrong", "spaces"])
def test_incorrect_password_is_refused(client, demo_users, password):
    response = sign_in(client, demo_users["assessor"].email, password)
    assert response.status_code == 401
    assert "access_token" not in response.json()


def test_disabled_account_cannot_sign_in(client, db_session, demo_users):
    user = demo_users["assessor"]
    user.is_active = False
    db_session.commit()
    response = sign_in(client, user.email)
    assert response.status_code == 401
    assert "access_token" not in response.json()


# NFR-06: seed the prior state so each case submits only one failed attempt.
@pytest.mark.parametrize("attempt", [9, 10, 11])
def test_lockout_boundary(client, db_session, demo_users, monkeypatch, attempt):
    monkeypatch.setattr(settings, "max_failed_logins", 10)
    monkeypatch.setattr(settings, "lockout_minutes", 30)
    user = demo_users["assessor"]
    user.failed_login_count = user.failed_login_attempts = attempt - 1
    if attempt == 11:
        user.locked_until = datetime.now(UTC) + timedelta(minutes=30)
    db_session.commit()
    response = sign_in(client, user.email, "incorrect")
    assert response.status_code == 401
    db_session.refresh(user)
    assert user.failed_login_attempts == min(attempt, 10)
    assert (user.locked_until is not None) == (attempt >= 10)
    expected = 200 if attempt == 9 else 401
    assert sign_in(client, user.email).status_code == expected


# NFR-05: length is checked when setting a password, not when signing in.
@pytest.mark.parametrize("length, expected", [(11, 422), (12, 200), (13, 200)])
def test_new_password_length(client, demo_users, monkeypatch, length, expected):
    monkeypatch.setattr(settings, "password_min_length", 12)
    headers = login_headers(client, demo_users["assessor"].email)
    response = client.post(
        "/api/auth/change-password",
        headers=headers,
        json={"current_password": TEST_PASSWORD, "new_password": "B7" + "x" * (length - 2)},
    )
    assert response.status_code == expected
