from datetime import date, timedelta

from sqlalchemy import select

from app.models import AuditLog, EngagementMember, User
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def engagement_payload() -> dict[str, object]:
    return {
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


def test_lead_assessor_can_create_and_becomes_engagement_lead(client, db_session, demo_users) -> None:
    lead = add_user(db_session, "lead@example.test", "lead_assessor")
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead.email),
        json=engagement_payload(),
    )

    assert response.status_code == 201
    assert response.json()["my_role"] == "lead"
    membership = db_session.scalar(
        select(EngagementMember).where(EngagementMember.user_id == lead.id)
    )
    assert membership is not None
    assert membership.role == "lead"
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "create")) is not None


def test_list_is_member_scoped_and_outsider_gets_404(client, db_session, demo_users) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json=engagement_payload(),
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


def test_assessor_cannot_patch_engagement(client, demo_users) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json=engagement_payload(),
    )
    member_response = client.post(
        f"/api/engagements/{create_response.json()['id']}/members",
        headers=login_headers(client, demo_users["admin"].email),
        json={"user_id": demo_users["assessor"].id, "role": "assessor"},
    )
    response = client.patch(
        f"/api/engagements/{create_response.json()['id']}",
        headers=login_headers(client, demo_users["assessor"].email),
        json={"scope": "Changed scope"},
    )

    assert member_response.status_code == 201
    assert response.status_code == 403


def test_lead_can_update_engagement_and_audit_change(client, db_session, demo_users) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json=engagement_payload(),
    )
    engagement_id = create_response.json()["id"]
    response = client.patch(
        f"/api/engagements/{engagement_id}",
        headers=login_headers(client, demo_users["admin"].email),
        json={"scope": "Updated scope", "status": "active", "ai_consent": True},
    )

    assert response.status_code == 200
    assert response.json()["scope"] == "Updated scope"
    assert response.json()["status"] == "active"
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "update")) is not None


def test_lead_can_add_and_remove_member(client, db_session, demo_users) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json=engagement_payload(),
    )
    engagement_id = create_response.json()["id"]
    add_response = client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=login_headers(client, demo_users["admin"].email),
        json={"user_id": demo_users["assessor"].id, "role": "assessor"},
    )
    remove_response = client.delete(
        f"/api/engagements/{engagement_id}/members/{demo_users['assessor'].id}",
        headers=login_headers(client, demo_users["admin"].email),
    )

    assert add_response.status_code == 201
    assert add_response.json()["role"] == "assessor"
    assert remove_response.status_code == 204
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "member_add")) is not None
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "member_remove")) is not None


def test_last_lead_cannot_be_removed(client, demo_users) -> None:
    create_response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json=engagement_payload(),
    )
    engagement_id = create_response.json()["id"]
    response = client.delete(
        f"/api/engagements/{engagement_id}/members/{demo_users['admin'].id}",
        headers=login_headers(client, demo_users["admin"].email),
    )

    assert response.status_code == 409
