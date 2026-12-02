from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AIChatMessage, AIConsent, AuditLog, Criterion, Engagement, EngagementMember, EngagementScope, Evidence, EvidencePage, Finding
from app.services import ai as ai_service
from conftest import login_headers


def setup_chat(db, lead_assessor):
    engagement = Engagement(client_name="Chat", location="Test", purpose="Chat", scope="Synthetic",
        start_date=datetime.now(UTC).date(), end_date=(datetime.now(UTC) + timedelta(days=1)).date(), created_by=lead_assessor.id)
    criterion = Criterion(requirement_id="6.1", title="Control", requirement_text="Protect it.", assessment_question="Examine it.")
    evidence = Evidence(engagement=engagement, criterion=criterion, type="document", title="Approved",
        collected_at=datetime.now(UTC), collected_by=lead_assessor.id, status="SANITISATION_APPROVED")
    evidence.pages.append(EvidencePage(page_number=1, text="Approved control evidence.", method="pdf_text"))
    pending = Evidence(engagement=engagement, criterion=criterion, type="document", title="Pending",
        collected_at=datetime.now(UTC), collected_by=lead_assessor.id, status="SANITISATION_PENDING")
    pending.pages.append(EvidencePage(page_number=1, text="MUST IGNORE THIS PENDING TEXT", method="pdf_text"))
    db.add_all([engagement, criterion]); db.flush()
    db.add_all([EngagementMember(engagement_id=engagement.id, user_id=lead_assessor.id, role="lead"),
        EngagementScope(engagement_id=engagement.id, criterion_id=criterion.id, added_by=lead_assessor.id),
        AIConsent(engagement_id=engagement.id, consent_date=datetime.now(UTC), given_by_name="Client",
            given_by_role="Owner", scope_of_ai_use="Chat", recorded_by=lead_assessor.id)])
    db.commit()
    return engagement, criterion, evidence, pending


def chat(client, user, engagement_id, message="hello", **extra):
    body = {"message": message, **extra}
    return client.post(f"/api/engagements/{engagement_id}/chat", headers=login_headers(client, user.email), json=body)


def test_chat_gates_member_consent_scope_and_draft_criterion(client, db_session, demo_users, lead_assessor):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    outsider = demo_users["assessor"]
    assert chat(client, outsider, engagement.id).status_code == 404
    db_session.execute(select(AIConsent).where(AIConsent.engagement_id == engagement.id)).scalar_one().withdrawn = True
    db_session.commit()
    assert chat(client, lead_assessor, engagement.id).status_code == 409
    db_session.execute(select(AIConsent).where(AIConsent.engagement_id == engagement.id)).scalar_one().withdrawn = False
    db_session.commit()
    other = Criterion(requirement_id="9.9", title="Other", requirement_text="Other", assessment_question="Other")
    db_session.add(other); db_session.commit()
    assert chat(client, lead_assessor, engagement.id, criterion_id=other.id).status_code == 422
    assert chat(client, lead_assessor, engagement.id, mode="draft_workpaper").status_code == 422


def test_typed_pan_is_blocked_without_storing_input_or_calling_model(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: (_ for _ in ()).throw(AssertionError("called")))
    response = chat(client, lead_assessor, engagement.id, "4111111111111111")
    assert response.status_code == 422
    messages = db_session.scalars(select(AIChatMessage)).all()
    assert [item.content for item in messages] == ["[blocked: card number detected]"]
    assert "4111111111111111" not in str(db_session.scalars(select(AuditLog)).all())


def test_notes_pan_is_blocked(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: (_ for _ in ()).throw(AssertionError("called")))
    response = chat(client, lead_assessor, engagement.id, notes="4111111111111111")
    assert response.status_code == 422
    assert db_session.scalar(select(AIChatMessage)).content == "[blocked: card number detected]"


def test_prompt_has_only_approved_evidence_and_citations_are_validated(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, pending = setup_chat(db_session, lead_assessor)
    captured = {}
    def capture(system, prompt, *_):
        captured["prompt"] = prompt
        return f"See [E{evidence.id}] and [E999]"
    monkeypatch.setattr(ai_service, "call_model", capture)
    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id)
    assert response.status_code == 200
    assert f"[E{evidence.id}]" in captured["prompt"] and pending.pages[0].text not in captured["prompt"]
    assert response.json()["cited_evidence_ids"] == [evidence.id]
    assert response.json()["invalid_citations"] == [999]


def test_output_pan_and_invalid_draft_are_failed(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "4111111111111111")
    response = chat(client, lead_assessor, engagement.id)
    assert response.status_code == 502 and "4111111111111111" not in response.text
    assert all("4111111111111111" not in item.content for item in db_session.scalars(select(AIChatMessage)).all())
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "not json")
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id)
    assert response.status_code == 502
    assert db_session.scalars(select(AIChatMessage).where(AIChatMessage.status == "FAILED")).all()


def test_draft_is_structured_does_not_create_finding_and_invalid_evidence_is_reported(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: '{"procedures":[{"procedure_ref":"1.1","response":"check","evidence_ids":[999]}],"suggested_result":"NOT_TESTED","justification":"","gaps":[]}')
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id)
    assert response.status_code == 200 and response.json()["draft"]["procedures"][0]["evidence_ids"] == []
    assert response.json()["invalid_citations"] == [999]
    assert db_session.scalar(select(Finding)) is None


def test_history_is_limited_to_calling_user_and_audit_has_no_content(client, db_session, demo_users, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "answer")
    assert chat(client, lead_assessor, engagement.id, "secret request").status_code == 200
    db_session.add(EngagementMember(engagement_id=engagement.id, user_id=demo_users["assessor"].id, role="assessor")); db_session.commit()
    assert chat(client, demo_users["assessor"], engagement.id).status_code == 200
    history = client.get(f"/api/engagements/{engagement.id}/chat", headers=login_headers(client, lead_assessor.email)).json()
    assert all(item["user_id"] == lead_assessor.id for item in history)
    audits = db_session.scalars(select(AuditLog)).all()
    chat_audit = next(item for item in audits if item.action == "chat_message")
    assert chat_audit.details["engagement_id"] == engagement.id
    assert "secret request" not in str(audits)
