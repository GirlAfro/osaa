import pytest
from sqlalchemy import func, select

from app.models import AuditLog, User
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def create_user(client, admin_headers, email, password=TEST_PASSWORD, role="assessor"):
    return client.post("/api/users", headers=admin_headers, json={
        "email": email, "full_name": "Managed User", "password": password, "role": role,
    })


def test_admin_can_get_patch_and_reactivate_without_password_hash(client, db_session, demo_users):
    admin_headers = login_headers(client, demo_users["admin"].email)
    created = create_user(client, admin_headers, "managed@example.test")
    user_id = created.json()["id"]
    assert "password_hash" not in client.get(f"/api/users/{user_id}", headers=admin_headers).json()
    changed = client.patch(f"/api/users/{user_id}", headers=admin_headers, json={"role": "lead_assessor", "is_active": False})
    assert changed.status_code == 200
    assert changed.json()["role"] == "lead_assessor"
    assert changed.json()["is_active"] is False
    assert client.patch(f"/api/users/{user_id}", headers=admin_headers, json={"is_active": True}).status_code == 200
    assert db_session.scalar(__import__("sqlalchemy", fromlist=["select"]).select(AuditLog).where(AuditLog.action == "reactivate"))


def test_non_admin_cannot_manage_users(client, demo_users):
    headers = login_headers(client, demo_users["assessor"].email)
    assert client.get(f"/api/users/{demo_users['admin'].id}", headers=headers).status_code == 403
    assert client.patch(f"/api/users/{demo_users['admin'].id}", headers=headers, json={"is_active": False}).status_code == 403


def test_duplicate_email_returns_409_without_creating_second_user(client, db_session, demo_users):
    admin_headers = login_headers(client, demo_users["admin"].email)
    email = "duplicate@example.test"
    assert create_user(client, admin_headers, email).status_code == 201

    duplicate = create_user(client, admin_headers, email)

    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "A user with this e-mail already exists"
    assert db_session.scalar(select(func.count()).select_from(User).where(User.email == email)) == 1


@pytest.mark.parametrize("password,status", [("x" * 11, 422), ("x" * 12, 201), ("x" * 13, 201)])
def test_password_length_boundary(client, demo_users, password, status):
    response = create_user(client, login_headers(client, demo_users["admin"].email), f"{len(password)}chars@example.test", password)
    assert response.status_code == status


def test_admin_safety_and_no_delete_endpoint(client, db_session, demo_users):
    admin_headers = login_headers(client, demo_users["admin"].email)
    assert client.patch(f"/api/users/{demo_users['admin'].id}", headers=admin_headers, json={"is_active": False}).status_code == 409
    assert client.patch(f"/api/users/{demo_users['admin'].id}", headers=admin_headers, json={"role": "assessor"}).status_code == 409
    assert client.delete(f"/api/users/{demo_users['assessor'].id}", headers=admin_headers).status_code == 405
    assert client.patch(f"/api/users/{demo_users['assessor'].id}", headers=admin_headers, json={"is_active": False}).status_code == 200
    assert db_session.get(User, demo_users["assessor"].id).is_active is False
