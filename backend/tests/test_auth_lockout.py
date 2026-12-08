from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.config import settings
from app.models import AuditLog
from app.services.account_security import disable_inactive_users
from conftest import TEST_PASSWORD, login_headers


def test_lockout_after_ten_failures_and_admin_unlock(client, db_session, demo_users) -> None:
    target = demo_users["assessor"]
    for _ in range(10):
        assert client.post("/api/auth/login", data={"username": target.email, "password": "WrongPassword123"}).status_code == 401
    locked = client.post("/api/auth/login", data={"username": target.email, "password": TEST_PASSWORD})
    assert locked.status_code == 401 and "locked" in locked.json()["detail"].lower()
    admin_headers = login_headers(client, demo_users["admin"].email)
    unlocked = client.post(f"/api/users/{target.id}/unlock", headers=admin_headers)
    assert unlocked.status_code == 200
    assert client.post("/api/auth/login", data={"username": target.email, "password": TEST_PASSWORD}).status_code == 200
    actions = db_session.scalars(select(AuditLog.action)).all()
    assert "login_failed" in actions and "account_locked" in actions and "account_unlocked" in actions


def test_non_admin_cannot_unlock_account(client, demo_users) -> None:
    headers = login_headers(client, demo_users["assessor"].email)
    assert client.post(f"/api/users/{demo_users['admin'].id}/unlock", headers=headers).status_code == 403


def test_inactive_users_are_disabled_from_created_date(client, db_session, demo_users, monkeypatch) -> None:
    monkeypatch.setattr(settings, "inactive_disable_days", 1)
    user = demo_users["assessor"]
    user.created_at = datetime.now(UTC) - timedelta(days=2)
    db_session.commit()
    assert disable_inactive_users(db_session) == 1
    assert user.is_active is False
