from datetime import UTC, datetime, timedelta

from app.models import AuditLog
from app.services.audit import log
from conftest import login_headers
from test_pan_dlp import _create_engagement


def test_removed_engagement_audit_route_is_not_available(client, db_session, lead_assessor):
    engagement_id = _create_engagement(client, lead_assessor)
    response = client.get(
        f"/api/engagements/{engagement_id}/audit",
        headers=login_headers(client, lead_assessor.email),
    )
    assert response.status_code in {404, 405}


def seed_rows(db, admin, lead, engagement_id):
    log(db, admin, "user_created", "user", "10", target_id="10")
    log(db, lead, "evidence_upload", "evidence", "12", engagement_id=engagement_id, file_name="safe.pdf")
    log(db, lead, "chat_message", "ai_chat", "13", engagement_id=engagement_id, mode="chat")
    db.commit()


def test_admin_reads_paginated_audit_and_read_does_not_mutate(client, db_session, demo_users, lead_assessor):
    engagement_id = _create_engagement(client, lead_assessor)
    seed_rows(db_session, demo_users["admin"], lead_assessor, engagement_id)
    headers = login_headers(client, demo_users["admin"].email)
    before = db_session.query(AuditLog).count()
    response = client.get("/api/audit?page=1&page_size=2", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"items", "page", "page_size", "total"}
    assert body["page"] == 1 and body["page_size"] == 2 and body["total"] >= 3
    assert db_session.query(AuditLog).count() == before


def test_non_admin_cannot_read_or_export_audit(client, demo_users, lead_assessor):
    lead_headers = login_headers(client, lead_assessor.email)
    assessor_headers = login_headers(client, demo_users["assessor"].email)
    assert client.get("/api/audit", headers=lead_headers).status_code == 403
    assert client.get("/api/audit/export.csv", headers=lead_headers).status_code == 403
    assert client.get("/api/audit", headers=assessor_headers).status_code == 403
    assert client.get("/api/audit/export.csv", headers=assessor_headers).status_code == 403


def test_filters_pagination_and_csv_match(client, db_session, demo_users, lead_assessor):
    engagement_id = _create_engagement(client, lead_assessor)
    seed_rows(db_session, demo_users["admin"], lead_assessor, engagement_id)
    admin_headers = login_headers(client, demo_users["admin"].email)
    user_rows = client.get(f"/api/audit?user_id={lead_assessor.id}", headers=admin_headers).json()["items"]
    assert user_rows and all(row["user_id"] == lead_assessor.id for row in user_rows)
    action_rows = client.get("/api/audit?action=chat_message", headers=admin_headers).json()["items"]
    assert action_rows and all(row["action"] == "chat_message" for row in action_rows)
    engagement_rows = client.get(f"/api/audit?engagement_id={engagement_id}", headers=admin_headers).json()["items"]
    assert engagement_rows and all(row["engagement_id"] == engagement_id for row in engagement_rows)
    outcome_rows = client.get("/api/audit?outcome=SUCCESS", headers=admin_headers).json()["items"]
    assert outcome_rows and all(row["outcome"] == "SUCCESS" for row in outcome_rows)
    start = (datetime.now(UTC) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    end = (datetime.now(UTC) + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    date_rows = client.get(f"/api/audit?date_from={start}&date_to={end}", headers=admin_headers).json()["items"]
    assert date_rows
    first = client.get("/api/audit?page=1&page_size=2", headers=admin_headers).json()
    second = client.get("/api/audit?page=2&page_size=2", headers=admin_headers).json()
    assert {item["id"] for item in first["items"]}.isdisjoint({item["id"] for item in second["items"]})
    csv = client.get("/api/audit/export.csv?action=chat_message", headers=admin_headers)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert "action" in csv.text.splitlines()[0] and "chat_message" in csv.text
    assert len(csv.text.splitlines()) - 1 == len(action_rows)
    assert "4111 1111 1111 1111" not in csv.text and "password" not in csv.text.lower()


def test_page_size_is_capped(client, demo_users):
    response = client.get("/api/audit?page_size=101", headers=login_headers(client, demo_users["admin"].email))
    assert response.status_code == 422
