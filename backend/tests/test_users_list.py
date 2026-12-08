from datetime import UTC, datetime, timedelta

from app.models import User
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def test_default_user_list_returns_only_active_users(client, demo_users):
    admin_headers = login_headers(client, demo_users["admin"].email)
    assert client.patch(
        f"/api/users/{demo_users['assessor'].id}",
        headers=admin_headers,
        json={"is_active": False},
    ).status_code == 200

    response = client.get("/api/users", headers=admin_headers)

    assert response.status_code == 200
    assert demo_users["assessor"].id not in {user["id"] for user in response.json()}


def test_admin_user_list_with_include_inactive_returns_deactivated_user(client, demo_users):
    admin_headers = login_headers(client, demo_users["admin"].email)
    assert client.patch(
        f"/api/users/{demo_users['assessor'].id}",
        headers=admin_headers,
        json={"is_active": False},
    ).status_code == 200

    response = client.get("/api/users?include_inactive=true", headers=admin_headers)

    assert response.status_code == 200
    assessor = next(user for user in response.json() if user["id"] == demo_users["assessor"].id)
    assert assessor["is_active"] is False


def test_lead_assessor_cannot_include_inactive_users(client, lead_assessor):
    headers = login_headers(client, lead_assessor.email)

    response = client.get("/api/users?include_inactive=true", headers=headers)

    assert response.status_code == 403


def test_assessor_cannot_include_inactive_users_or_see_password_fields(client, demo_users):
    headers = login_headers(client, demo_users["assessor"].email)

    response = client.get("/api/users", headers=headers)

    assert response.status_code == 200
    assert all("password" not in user and "password_hash" not in user for user in response.json())


def test_assessor_and_lead_can_list_active_lead_assessors(client, db_session, demo_users, lead_assessor):
    inactive = User(
        email="inactive.lead@example.test",
        full_name="Inactive Lead",
        password_hash=hash_password(TEST_PASSWORD),
        role="lead_assessor",
        is_active=False,
    )
    db_session.add(inactive)
    db_session.commit()
    expected = [{
        "id": lead_assessor.id,
        "full_name": lead_assessor.full_name,
        "email": lead_assessor.email,
        "role": "lead_assessor",
    }]
    for email in (demo_users["assessor"].email, lead_assessor.email):
        response = client.get("/api/users?role=lead_assessor", headers=login_headers(client, email))
        assert response.status_code == 200
        assert response.json() == expected


def test_locked_user_is_reported_and_unlock_clears_the_flag(client, db_session, demo_users):
    target = demo_users["assessor"]
    target.locked_until = datetime.now(UTC) + timedelta(minutes=10)
    db_session.commit()
    headers = login_headers(client, demo_users["admin"].email)

    listed = client.get("/api/users", headers=headers)
    assert next(item for item in listed.json() if item["id"] == target.id)["is_locked"] is True

    assert client.post(f"/api/users/{target.id}/unlock", headers=headers).status_code == 200
    detail = client.get(f"/api/users/{target.id}", headers=headers)
    assert detail.json()["is_locked"] is False


def test_new_user_detail_reports_password_change_required(client, demo_users):
    headers = login_headers(client, demo_users["admin"].email)
    created = client.post("/api/users", headers=headers, json={
        "email": "new-status@example.test", "full_name": "New Status", "role": "assessor",
    })

    assert created.status_code == 201
    assert created.json()["must_change_password"] is True
    detail = client.get(f"/api/users/{created.json()['id']}", headers=headers)
    assert detail.json()["must_change_password"] is True

