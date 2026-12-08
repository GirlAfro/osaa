from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import AuditLog, PasswordHistory, User
from conftest import TEST_PASSWORD, login_headers


@pytest.mark.parametrize("new_password,expected_status", [
    ("Aa123456789", 422),
    ("Aa1234567890", 200),
    ("abcdefghijkl", 422),
    ("123456789012", 422),
])
def test_change_password_policy_boundaries(client, demo_users, new_password, expected_status) -> None:
    headers = login_headers(client, demo_users["assessor"].email)
    response = client.post("/api/auth/change-password", headers=headers, json={"current_password": TEST_PASSWORD, "new_password": new_password})
    assert response.status_code == expected_status


def test_one_time_password_forces_change_and_is_returned_once(client, db_session, demo_users) -> None:
    headers = login_headers(client, demo_users["admin"].email)
    response = client.post("/api/users", headers=headers, json={"email": "temporary@example.test", "full_name": "Temporary", "role": "assessor"})
    assert response.status_code == 201
    one_time = response.json()["one_time_password"]
    assert len(one_time) == 16 and any(char.isalpha() for char in one_time) and any(char.isdigit() for char in one_time)
    login = client.post("/api/auth/login", data={"username": "temporary@example.test", "password": one_time})
    assert login.status_code == 200 and login.json()["must_change_password"] is True
    forced_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    blocked = client.get("/api/users", headers=forced_headers)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "password_change_required"
    changed = client.post("/api/auth/change-password", headers=forced_headers, json={"current_password": one_time, "new_password": "ChangedPassword123"})
    assert changed.status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {changed.json()['access_token']}"}).status_code == 200


def test_password_history_blocks_last_four_and_allows_older_password(client, db_session, demo_users) -> None:
    user = demo_users["assessor"]
    headers = login_headers(client, user.email)
    passwords = ["FirstPassword123", "SecondPassword123", "ThirdPassword123", "FourthPassword123", "FifthPassword123"]
    current_password = TEST_PASSWORD
    for password in passwords:
        response = client.post("/api/auth/change-password", headers=headers, json={"current_password": current_password, "new_password": password})
        assert response.status_code == 200
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        current_password = password
    response = client.post("/api/auth/change-password", headers=headers, json={"current_password": current_password, "new_password": "SecondPassword123"})
    assert response.status_code == 422
    assert "last 4 passwords" in response.json()["detail"]
    response = client.post("/api/auth/change-password", headers=headers, json={"current_password": current_password, "new_password": "FirstPassword123"})
    assert response.status_code == 200
    assert db_session.scalar(select(PasswordHistory).where(PasswordHistory.user_id == user.id)) is not None


def test_expired_password_sets_change_required_and_audits_without_password(client, db_session, demo_users, monkeypatch) -> None:
    monkeypatch.setattr(settings, "password_max_age_days", 1)
    user = demo_users["assessor"]
    user.password_changed_at = datetime.now(UTC) - timedelta(days=2)
    db_session.commit()
    response = client.post("/api/auth/login", data={"username": user.email, "password": TEST_PASSWORD})
    assert response.status_code == 200 and response.json()["must_change_password"] is True
    assert all("password" not in str(item.details).lower() for item in db_session.scalars(select(AuditLog)).all())
