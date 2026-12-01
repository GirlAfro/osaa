from datetime import date, timedelta

from sqlalchemy import select

from app.models import AuditLog, Engagement, EngagementMember, User
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def engagement_payload(lead_user_id: int) -> dict[str, object]:
    return {
        "lead_user_id": lead_user_id,
        "client_name": "Synthetic engagement",
        "location": "London",
        "purpose": "PCI DSS assessment",
        "scope": "Cardholder data environment",
        "start_date": date.today().isoformat(),
        "end_date": (date.today() + timedelta(days=2)).isoformat(),
        "ai_consent": False,
    }


def add_user(db_session, email: str, role: str) -> User:
    user = User(
        email=email,
        full_name=email.split("@", 1)[0].title(),
        password_hash=hash_password(TEST_PASSWORD),
        role=role,
    )
    db_session.add(user)
    db_session.commit()
    return user


def test_lead_assessor_can_create_and_becomes_engagement_lead(client, db_session, demo_users, lead_assessor) -> None:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json={key: value for key, value in engagement_payload(lead_assessor.id).items() if key != "lead_user_id"},
    )

    assert response.status_code == 201
    assert response.json()["my_role"] == "lead"
    membership = db_session.scalar(
        select(EngagementMember).where(EngagementMember.user_id == lead_assessor.id)
    )
    assert membership is not None
    assert membership.role == "lead"
    audit = db_session.scalar(select(AuditLog).where(AuditLog.action == "create"))
    assert audit is not None
    assert audit.details["engagement_id"] == response.json()["id"]
    assert audit.details["lead_user_id"] == lead_assessor.id
    assert audit.details["created_by"] == lead_assessor.id


def test_admin_cannot_create_engagement(client, demo_users, lead_assessor) -> None:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json=engagement_payload(lead_assessor.id),
    )

    assert response.status_code == 403


def test_list_is_member_scoped_and_outsider_gets_404(client, db_session, demo_users, lead_assessor) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["assessor"].email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = create_response.json()["id"]
    outsider = add_user(db_session, "outsider@example.test", "assessor")

    list_response = client.get("/api/engagements", headers=login_headers(client, outsider.email))
    detail_response = client.get(
        f"/api/engagements/{engagement_id}",
        headers=login_headers(client, outsider.email),
    )

    assert list_response.status_code == 200
    assert list_response.json() == []
    assert detail_response.status_code == 404


def test_assessor_cannot_patch_engagement(client, db_session, demo_users, lead_assessor) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    member_response = client.post(
        f"/api/engagements/{create_response.json()['id']}/members",
        headers=login_headers(client, lead_assessor.email),
        json={"user_id": demo_users["assessor"].id, "role": "assessor"},
    )
    response = client.patch(
        f"/api/engagements/{create_response.json()['id']}",
        headers=login_headers(client, demo_users["assessor"].email),
        json={"scope": "Changed scope"},
    )

    assert member_response.status_code == 201
    assert response.status_code == 403


def test_lead_can_update_engagement_and_audit_change(client, db_session, demo_users, lead_assessor) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = create_response.json()["id"]
    response = client.patch(
        f"/api/engagements/{engagement_id}",
        headers=login_headers(client, lead_assessor.email),
        json={"scope": "Updated scope", "status": "active", "ai_consent": True},
    )

    assert response.status_code == 200
    assert response.json()["scope"] == "Updated scope"
    assert response.json()["status"] == "active"
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "update")) is not None


def test_lead_can_add_and_remove_member(client, db_session, demo_users, lead_assessor) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = create_response.json()["id"]
    add_response = client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=login_headers(client, lead_assessor.email),
        json={"user_id": demo_users["assessor"].id, "role": "assessor"},
    )
    remove_response = client.delete(
        f"/api/engagements/{engagement_id}/members/{demo_users['assessor'].id}",
        headers=login_headers(client, lead_assessor.email),
    )

    assert add_response.status_code == 201
    assert add_response.json()["role"] == "assessor"
    assert remove_response.status_code == 204
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "member_add")) is not None
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "member_remove")) is not None


def test_member_list_returns_user_details(client, demo_users, lead_assessor) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = create_response.json()["id"]
    client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=login_headers(client, lead_assessor.email),
        json={"user_id": demo_users["assessor"].id, "role": "assessor"},
    )

    response = client.get(
        f"/api/engagements/{engagement_id}/members",
        headers=login_headers(client, lead_assessor.email),
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": response.json()[0]["id"],
            "engagement_id": engagement_id,
            "user_id": lead_assessor.id,
            "role": "lead",
            "full_name": lead_assessor.full_name,
            "email": lead_assessor.email,
        },
        {
            "id": response.json()[1]["id"],
            "engagement_id": engagement_id,
            "user_id": demo_users["assessor"].id,
            "role": "assessor",
            "full_name": demo_users["assessor"].full_name,
            "email": demo_users["assessor"].email,
        },
    ]


def test_last_lead_cannot_be_removed(client, demo_users, lead_assessor) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = create_response.json()["id"]
    response = client.delete(
        f"/api/engagements/{engagement_id}/members/{lead_assessor.id}",
        headers=login_headers(client, lead_assessor.email),
    )

    assert response.status_code == 409


def test_assessor_can_create_for_lead_without_becoming_member(client, db_session, demo_users, lead_assessor) -> None:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["assessor"].email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = response.json()["id"]

    assert response.status_code == 201
    assert response.json() == {
        "id": engagement_id,
        "name": "Synthetic engagement",
        "lead_user_id": lead_assessor.id,
        "lead_name": lead_assessor.full_name,
    }
    lead_membership = db_session.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == lead_assessor.id))
    creator_membership = db_session.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == demo_users["assessor"].id))
    assert lead_membership is not None
    assert lead_membership.role == "lead"
    assert creator_membership is None
    assert client.get(f"/api/engagements/{engagement_id}", headers=login_headers(client, demo_users["assessor"].email)).status_code == 404
    assert client.get("/api/engagements", headers=login_headers(client, demo_users["assessor"].email)).json() == []
    lead_view = client.get(f"/api/engagements/{engagement_id}", headers=login_headers(client, lead_assessor.email))
    assert lead_view.json()["created_by_user_id"] == demo_users["assessor"].id
    assert lead_view.json()["created_by_name"] == demo_users["assessor"].full_name


def test_engagement_creator_is_returned_and_old_null_creator_is_safe(client, db_session, lead_assessor) -> None:
    created = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    assert created.json()["created_by_user_id"] == lead_assessor.id
    assert created.json()["created_by_name"] == lead_assessor.full_name
    old = Engagement(
        client_name="Old engagement", location="London", purpose="Test", scope="Test",
        start_date=date.today(), end_date=date.today(), created_by=lead_assessor.id,
    )
    db_session.add(old); db_session.flush(); db_session.add(EngagementMember(engagement_id=old.id, user_id=lead_assessor.id, role="lead")); db_session.commit()
    response = client.get(f"/api/engagements/{old.id}", headers=login_headers(client, lead_assessor.email))
    assert response.status_code == 200
    assert response.json()["created_by_user_id"] is None
    assert response.json()["created_by_name"] is None


def test_invalid_or_missing_lead_user_is_rejected(client, db_session, demo_users, lead_assessor) -> None:
    inactive = add_user(db_session, "inactive.lead@example.test", "lead_assessor")
    inactive.is_active = False
    db_session.commit()
    headers = login_headers(client, demo_users["assessor"].email)

    for lead_user_id in (demo_users["assessor"].id, inactive.id):
        response = client.post("/api/engagements", headers=headers, json=engagement_payload(lead_user_id))
        assert response.status_code == 422
    missing = client.post("/api/engagements", headers=headers, json={"client_name": "Missing lead"})
    assert missing.status_code == 422


def test_admin_is_not_an_engagement_member(client, db_session, demo_users, lead_assessor) -> None:
    created = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json=engagement_payload(lead_assessor.id),
    )
    engagement_id = created.json()["id"]
    add_admin = client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=login_headers(client, lead_assessor.email),
        json={"user_id": demo_users["admin"].id, "role": "assessor"},
    )
    admin_role_change = client.patch(
        f"/api/engagements/{engagement_id}/members/{lead_assessor.id}",
        headers=login_headers(client, demo_users["admin"].email),
        json={"engagement_role": "assessor"},
    )

    assert add_admin.status_code == 422
    assert admin_role_change.status_code == 404
    lead_membership = db_session.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == lead_assessor.id))
    assert lead_membership.role == "lead"
    assert client.get(f"/api/engagements/{engagement_id}/evidence/1", headers=login_headers(client, demo_users["admin"].email)).status_code == 404
