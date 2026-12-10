from pathlib import Path

from sqlalchemy import select

from app.models import AIChatMessage, AuditLog
from app.services import ai as ai_service
from conftest import login_headers
from test_chat import chat, setup_chat
from test_pan_dlp import _add_assessor_member, _create_engagement


EVIDENCE = Path(__file__).parents[2] / "test-data" / "screenshot.png"


def upload(client, user, engagement_id):
    return client.post(
        f"/api/engagements/{engagement_id}/evidence",
        headers=login_headers(client, user.email),
        files={"file": ("screenshot.png", EVIDENCE.read_bytes(), "image/png")},
    )


def audit_rows(db, action=None):
    query = select(AuditLog).order_by(AuditLog.id)
    if action:
        query = query.where(AuditLog.action == action)
    return list(db.scalars(query).all())


def test_login_success_is_single_and_failed_login_has_no_secret(client, db_session, demo_users):
    good = {"username": demo_users["admin"].email,
            "password": "TEST_ONLY_AUTH_PASSWORD_NOT_REUSABLE"}
    bad = {"username": demo_users["admin"].email, "password": "wrong-password"}
    assert client.post("/api/auth/login", data=good).status_code == 200
    assert client.post("/api/auth/login", data=bad).status_code == 401
    rows = audit_rows(db_session)
    assert len([row for row in rows if row.action == "login_success"]) == 1
    assert not [row for row in rows if row.action == "login"]
    failed = next(row for row in rows if row.action == "login_failed")
    assert failed.outcome in {"DENIED", "FAILURE"}
    assert "password" not in str(failed.details).lower() and "token" not in str(failed.details).lower()


def test_evidence_upload_review_denial_and_original_delete_are_audited(
    client, db_session, demo_users, lead_assessor
):
    engagement_id = _create_engagement(client, lead_assessor)
    _add_assessor_member(db_session, engagement_id, demo_users)
    assessor = demo_users["assessor"]
    first = upload(client, assessor, engagement_id).json()["id"]
    lead_headers = login_headers(client, lead_assessor.email)
    approve = f"/api/engagements/{engagement_id}/evidence/{first}/sanitisation/approve"
    reject = f"/api/engagements/{engagement_id}/evidence/{first}/sanitisation/reject"
    assert client.post(approve, headers=lead_headers, json={}).status_code == 403
    assert client.post(reject, headers=lead_headers, json={"comment": "no"}).status_code == 403
    assessor_headers = login_headers(client, assessor.email)
    assert client.post(approve, headers=assessor_headers, json={}).status_code == 200
    second = upload(client, assessor, engagement_id).json()["id"]
    reject_second = f"/api/engagements/{engagement_id}/evidence/{second}/sanitisation/reject"
    assert client.post(reject_second, headers=assessor_headers, json={"comment": "needs review"}).status_code == 200
    own = upload(client, lead_assessor, engagement_id).json()["id"]
    approve_own = f"/api/engagements/{engagement_id}/evidence/{own}/sanitisation/approve"
    assert client.post(approve_own, headers=lead_headers, json={}).status_code == 200
    delete = f"/api/engagements/{engagement_id}/evidence/{own}/original"
    assert client.delete(delete, headers=lead_headers).status_code == 204
    actions = {row.action for row in audit_rows(db_session)}
    expected = {"evidence_upload", "sanitisation_result_produced", "sanitisation_approve",
                "sanitisation_reject", "original_deleted"}
    assert expected <= actions
    denied = [row for row in audit_rows(db_session, "access_denied") if row.outcome == "DENIED"]
    assert len(denied) >= 2
    reject = next(row for row in audit_rows(db_session, "sanitisation_reject"))
    assert reject.details["reason_length"] == len("needs review") and "needs review" not in str(reject.details)


def test_integer_detection_counts_do_not_break_audit_logging(client, db_session, lead_assessor):
    engagement_id = _create_engagement(client, lead_assessor)
    evidence_id = upload(client, lead_assessor, engagement_id).json()["id"]
    headers = login_headers(client, lead_assessor.email)
    approve = f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve"
    assert client.post(approve, headers=headers, json={}).status_code == 200
    assert any(row.action == "sanitisation_approve" for row in audit_rows(db_session))


def test_chat_conversations_assignments_and_pan_are_audited(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "safe answer")
    headers = login_headers(client, lead_assessor.email)
    response = chat(client, lead_assessor, engagement.id, "hello")
    conversation_id = response.json()["conversation_id"]
    assert chat(client, lead_assessor, engagement.id, "4111 1111 1111 1111").status_code == 422
    assert client.put(f"/api/engagements/{engagement.id}/assignments", headers=headers, json=[]).status_code == 200
    base = f"/api/engagements/{engagement.id}/chat/conversations/{conversation_id}"
    assert client.delete(base, headers=headers).status_code == 204
    actions = {row.action for row in audit_rows(db_session)}
    expected = {"chat_message", "chat_blocked", "conversation_created",
                "conversation_deleted", "assignments_changed"}
    assert expected <= actions
    assert "4111 1111 1111 1111" not in str(audit_rows(db_session))
    assert "hello" not in str(next(row.details for row in audit_rows(db_session, "chat_message")))


def test_audit_details_never_contain_sensitive_values(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "answer")
    chat(client, lead_assessor, engagement.id, "4111 1111 1111 1111")
    for row in audit_rows(db_session):
        text = str(row.details).lower()
        assert "4111 1111 1111 1111" not in text
        assert "test_only_auth_password_not_reusable" not in text
        assert "api_key" not in text and "access_token" not in text
