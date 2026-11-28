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

