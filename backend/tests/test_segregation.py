from pathlib import Path

from sqlalchemy import select

from app.models import AuditLog, EngagementMember, Evidence
from conftest import login_headers


def create_engagement(client, lead_assessor):
    response = client.post("/api/engagements", headers=login_headers(client, lead_assessor.email), json={
        "lead_user_id": lead_assessor.id, "client_name": "SoD", "location": "London", "purpose": "Test", "scope": "Test",
        "start_date": "2026-01-01", "end_date": "2026-01-02",
    })
    assert response.status_code == 201
    return response.json()["id"]


def add_member(db_session, engagement_id, user_id, role="assessor"):
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=user_id, role=role))
    db_session.commit()


def upload(client, engagement_id, user, filename="screenshot.png"):
    return client.post(f"/api/engagements/{engagement_id}/evidence", headers=login_headers(client, user.email), files={
        "file": (filename, (Path(__file__).parents[2] / "test-data" / filename).read_bytes(), "image/png"),
    })


def test_uploader_cannot_approve_or_reject_and_member_role_rules(client, db_session, demo_users, lead_assessor, monkeypatch):
    from app.services import evidence as evidence_service
    monkeypatch.setattr(evidence_service, "_ocr_image", lambda image: ("safe", [], 90.0))
    engagement_id = create_engagement(client, lead_assessor)
    add_member(db_session, engagement_id, demo_users["assessor"].id, "lead")
    response = upload(client, engagement_id, demo_users["assessor"])
    evidence_id = response.json()["id"]
    lead_headers = login_headers(client, lead_assessor.email)
    base = f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation"
    assert client.post(base + "/approve", headers=login_headers(client, demo_users["assessor"].email), json={}).status_code == 403
    assert client.post(base + "/reject", headers=login_headers(client, demo_users["assessor"].email), json={"comment": "no"}).status_code == 403
    demoted = client.patch(f"/api/engagements/{engagement_id}/members/{demo_users['assessor'].id}", headers=lead_headers, json={"engagement_role": "assessor"})
    assert demoted.status_code == 200
    denied = client.patch(f"/api/engagements/{engagement_id}/members/{demo_users['assessor'].id}", headers=login_headers(client, demo_users["assessor"].email), json={"engagement_role": "assessor"})
    assert denied.status_code == 403
    last_lead = client.patch(f"/api/engagements/{engagement_id}/members/{lead_assessor.id}", headers=lead_headers, json={"engagement_role": "assessor"})
    assert last_lead.status_code == 409
    assert db_session.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == lead_assessor.id)).role == "lead"


def test_original_is_lead_only_and_deleted_after_approval(client, db_session, demo_users, lead_assessor, monkeypatch):
    from app.services import evidence as evidence_service
    monkeypatch.setattr(evidence_service, "_ocr_image", lambda image: ("safe", [], 90.0))
    engagement_id = create_engagement(client, lead_assessor)
    add_member(db_session, engagement_id, demo_users["assessor"].id)
    uploaded = upload(client, engagement_id, demo_users["assessor"])
    evidence_id = uploaded.json()["id"]
    lead_headers = login_headers(client, lead_assessor.email)
    assessor_headers = login_headers(client, demo_users["assessor"].email)
    original_url = f"/api/engagements/{engagement_id}/evidence/{evidence_id}/original"
    assert client.get(original_url, headers=assessor_headers).status_code == 403
    original = client.get(original_url, headers=lead_headers)
    assert original.status_code == 200
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "original_viewed")) is not None
    assert client.delete(original_url, headers=lead_headers).status_code == 409
    approved = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve",
        headers=lead_headers,
        json={},
    )
    assert approved.status_code == 200
    assert client.delete(original_url, headers=lead_headers).status_code == 204
    row = db_session.get(Evidence, evidence_id)
    assert row.storage_path is None
    assert row.sha256
    assert db_session.scalar(__import__("sqlalchemy", fromlist=["select"]).select(AuditLog).where(AuditLog.action == "original_deleted"))
