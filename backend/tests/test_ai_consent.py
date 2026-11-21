import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.deps import require_ai_consent
from app.models import AuditLog, EngagementMember, User
from app.security import hash_password
from conftest import login_headers


def create_engagement(client, lead_assessor) -> int:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json={
            "lead_user_id": lead_assessor.id,
            "client_name": "Consent test",
            "location": "London",
            "purpose": "Consent",
            "scope": "Synthetic",
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def consent_payload(withdrawn: bool = False) -> dict[str, object]:
    return {
        "consent_date": "2026-01-01T10:00:00Z",
        "given_by_name": "Client Representative",
        "given_by_role": "Data Owner",
        "scope_of_ai_use": "Evidence classification",
        "withdrawn": withdrawn,
    }


def test_lead_records_consent_and_members_read_newest_first(client, db_session, demo_users, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=demo_users["assessor"].id, role="assessor"))
    db_session.commit()
    lead_headers = login_headers(client, lead_assessor.email)

    recorded = client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=lead_headers, json=consent_payload())
    withdrawn = client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=lead_headers, json=consent_payload(True))
    history = client.get(f"/api/engagements/{engagement_id}/ai-consent", headers=login_headers(client, demo_users["assessor"].email))

    assert recorded.status_code == 201
    assert withdrawn.status_code == 201
    assert history.status_code == 200
    assert [item["id"] for item in history.json()] == [withdrawn.json()["id"], recorded.json()["id"]]
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "ai_consent_recorded")) is not None
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "ai_consent_withdrawn")) is not None
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "ai_consent_recorded", AuditLog.engagement_id == engagement_id)) is not None
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "ai_consent_withdrawn", AuditLog.engagement_id == engagement_id)) is not None


def test_consent_access_and_withdrawal_make_active_consent_fail(client, db_session, demo_users, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=demo_users["assessor"].id, role="assessor"))
    outsider = User(
        email="consent.outsider@example.test",
        full_name="Consent Outsider",
        password_hash=hash_password("TEST_ONLY_CONSENT_OUTSIDER_PASSWORD"),
        role="assessor",
    )
    db_session.add(outsider)
    db_session.commit()
    lead_headers = login_headers(client, lead_assessor.email)
    assessor_headers = login_headers(client, demo_users["assessor"].email)
    outsider_headers = login_headers(client, outsider.email, "TEST_ONLY_CONSENT_OUTSIDER_PASSWORD")
    admin_headers = login_headers(client, demo_users["admin"].email)

    assert client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=assessor_headers, json=consent_payload()).status_code == 403
    assert client.get(f"/api/engagements/{engagement_id}/ai-consent", headers=outsider_headers).status_code == 404
    assert client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=outsider_headers, json=consent_payload()).status_code == 404
    assert client.get(f"/api/engagements/{engagement_id}/ai-consent", headers=admin_headers).status_code == 404
    client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=lead_headers, json=consent_payload())
    client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=lead_headers, json=consent_payload(True))

    with pytest.raises(HTTPException) as error:
        require_ai_consent(db_session, engagement_id)
    assert error.value.status_code == 409
    assert error.value.detail == "AI consent not recorded"


def test_consent_rejects_whitespace_identity_fields(client, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)

    response = client.post(
        f"/api/engagements/{engagement_id}/ai-consent",
        headers=headers,
        json={**consent_payload(), "given_by_name": "  ", "given_by_role": "  "},
    )

    assert response.status_code == 422
