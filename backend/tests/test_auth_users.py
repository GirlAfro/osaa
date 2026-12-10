from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi.testclient import TestClient

from app.models import AuditLog, User
from app.security import create_access_token
from conftest import TEST_PASSWORD, login_headers


def test_correct_login_returns_token_and_logs_login_success(
    client: TestClient,
    db_session: Session,
    demo_users: dict[str, User],
) -> None:
    response = client.post(
        "/api/auth/login",
        data={"username": demo_users["assessor"].email, "password": TEST_PASSWORD},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]
    audit_entry = db_session.scalar(select(AuditLog).where(AuditLog.action == "login_success"))
    assert audit_entry is not None
    assert audit_entry.user_id == demo_users["assessor"].id


def test_wrong_password_returns_401(
    client: TestClient,
    demo_users: dict[str, User],
) -> None:
    response = client.post(
        "/api/auth/login",
        data={"username": demo_users["assessor"].email, "password": "wrong-password"},
    )

    assert response.status_code == 401


def test_me_without_token_returns_401(client: TestClient) -> None:
    response = client.get("/api/auth/me")

    assert response.status_code == 401


def test_inactive_user_cannot_log_in_or_use_an_existing_token(
    client: TestClient,
    db_session: Session,
) -> None:
    inactive_user = User(
        email="inactive@example.test",
        full_name="Inactive User",
        password_hash="unused-test-hash",
        role="assessor",
        is_active=False,
    )
    db_session.add(inactive_user)
    db_session.commit()

    login_response = client.post(
        "/api/auth/login",
        data={"username": inactive_user.email, "password": TEST_PASSWORD},
    )
    me_response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {create_access_token(inactive_user.id)}"},
    )

    assert login_response.status_code == 401
    assert me_response.status_code == 401


def test_signed_in_user_can_list_active_users_without_password_hashes(
    client: TestClient,
    db_session: Session,
    demo_users: dict[str, User],
) -> None:
    inactive_user = User(
        email="inactive@example.test",
        full_name="Inactive User",
        password_hash="unused-test-hash",
        role="assessor",
        is_active=False,
    )
    db_session.add(inactive_user)
    db_session.commit()

    headers = login_headers(client, demo_users["assessor"].email)
    response = client.get("/api/users", headers=headers)

    assert response.status_code == 200
    assert {item["email"] for item in response.json()} == {
        "admin@example.test",
        "assessor@example.test",
    }
    assert all("password_hash" not in item for item in response.json())


def test_assessor_cannot_create_user(
    client: TestClient,
    demo_users: dict[str, User],
) -> None:
    headers = login_headers(client, demo_users["assessor"].email)
    response = client.post(
        "/api/users",
        headers=headers,
        json={
            "email": "new@example.test",
            "full_name": "New User",
            "password": "TEST_ONLY_NEW_USER_PASSWORD_NOT_REUSABLE",
            "role": "assessor",
        },
    )

    assert response.status_code == 403


def test_admin_can_create_user_and_duplicate_email_conflicts(
    client: TestClient,
    db_session: Session,
    demo_users: dict[str, User],
) -> None:
    headers = login_headers(client, demo_users["admin"].email)
    payload = {
        "email": "NEW@EXAMPLE.TEST",
        "full_name": "New User",
        "role": "assessor",
    }
    response = client.post("/api/users", headers=headers, json=payload)

    assert response.status_code == 201
    assert response.json()["email"] == "new@example.test"
    assert response.json()["id"]
    assert response.json()["one_time_password"]
    assert response.json()["must_change_password"] is True
    assert "password_hash" not in response.json()
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "create")) is not None

    duplicate_response = client.post("/api/users", headers=headers, json=payload)
    assert duplicate_response.status_code == 409
