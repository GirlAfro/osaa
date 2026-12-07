from app.services.audit import log
from conftest import login_headers
from test_findings import make_engagement, make_user


def test_removed_engagement_audit_route_is_not_available(client, db_session) -> None:
    # FR-34: engagement audit logs are no longer exposed through a read route.
    lead = make_user(db_session, "audit.removed.lead@example.test")
    engagement_id = make_engagement(client, lead)
    response = client.get(f"/api/engagements/{engagement_id}/audit", headers=login_headers(client, lead.email))
    assert response.status_code in {404, 405}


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
