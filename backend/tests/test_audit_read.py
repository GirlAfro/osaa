from sqlalchemy import select

from app.models import AuditLog, EngagementMember
from app.services.audit import log
from conftest import login_headers
from test_findings import make_engagement, make_user


def test_engagement_audit_is_lead_only_and_removes_content(client, db_session) -> None:
    # FR-34: only the engagement lead may read sanitised engagement audit data.
    lead = make_user(db_session, "audit.lead@example.test")
    assessor = make_user(db_session, "audit.assessor@example.test", "assessor")
    engagement_id = make_engagement(client, lead)
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=assessor.id, role="assessor"))
    log(db_session, lead, "chat_message", "chat", "12", engagement_id=engagement_id, message="private message", evidence_text="private evidence", safe_value=1)
    db_session.commit()
    response = client.get(f"/api/engagements/{engagement_id}/audit", headers=login_headers(client, lead.email))
    assert response.status_code == 200
    entry = next(item for item in response.json() if item["action"] == "chat_message")
    assert entry["user_name"] == lead.full_name
    assert "message" not in entry["details"]
    assert "evidence_text" not in entry["details"]
    assert entry["details"]["engagement_id"] == engagement_id
    assert client.get(f"/api/engagements/{engagement_id}/audit", headers=login_headers(client, assessor.email)).status_code == 403


def test_system_audit_is_admin_only_and_excludes_engagement_entries(client, db_session, demo_users) -> None:
    # FR-34: system administrators cannot read engagement audit data.
    lead = make_user(db_session, "audit.system.lead@example.test")
    engagement_id = make_engagement(client, lead)
    log(db_session, demo_users["admin"], "create", "user", "99", email="user@example.test")
    log(db_session, lead, "engagement_event", "engagement", str(engagement_id), engagement_id=engagement_id)
    db_session.commit()
    response = client.get("/api/audit", headers=login_headers(client, demo_users["admin"].email))
    assert response.status_code == 200
    assert all(item["details"].get("engagement_id") is None for item in response.json())
    assert client.get("/api/audit", headers=login_headers(client, lead.email)).status_code == 403
