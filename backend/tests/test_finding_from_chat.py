import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import AIAnalysis, AIChatMessage, AuditLog, EngagementScope
from conftest import login_headers
from test_chat import setup_chat


def draft_message(db, user, engagement_id, criterion_id, **changes):
    draft = {"procedures": [{"procedure_ref": "1.1", "response": "Check logs", "evidence_ids": []}],
             "suggested_result": "NOT_TESTED", "justification": "", "gaps": []}
    draft.update(changes.pop("draft", {}))
    message = AIChatMessage(engagement_id=engagement_id, user_id=changes.pop("user_id", user.id), criterion_id=criterion_id,
        role=changes.pop("role", "assistant"), mode=changes.pop("mode", "draft_workpaper"), content=json.dumps(draft),
        status=changes.pop("status", "OK"), prompt_version="workpaper_draft_v1", model="mock")
    db.add(message); db.commit(); return message


def create(client, user, engagement_id, criterion_id, message_id, **fields):
    return client.post(f"/api/engagements/{engagement_id}/findings", headers=login_headers(client, user.email),
        json={"criterion_id": criterion_id, "source_chat_message_id": message_id, **fields})


def test_unchanged_chat_draft_is_ai_suggestion_and_audited(client, db_session, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id)
    response = create(client, lead_assessor, engagement.id, criterion.id, message.id,
        result="NOT_TESTED", procedures=[{"procedure_ref": "1.1", "response": " Check logs ", "evidence_ids": []}], justification="")
    assert response.status_code == 201 and response.json()["text_source"] == "AI_SUGGESTION"
    assert response.json()["source_chat_message_id"] == message.id
    audit = db_session.scalar(select(AuditLog).where(AuditLog.action == "finding_created").order_by(AuditLog.id.desc()))
    assert audit.details["engagement_id"] == engagement.id and audit.details["source_chat_message_id"] == message.id
    assert "Check logs" not in str(audit.details)


def test_changed_chat_draft_is_ai_suggestion_edited(client, db_session, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id)
    response = create(client, lead_assessor, engagement.id, criterion.id, message.id,
        result="NOT_TESTED", procedures=[{"procedure_ref": "1.1", "response": "Changed", "evidence_ids": []}], justification="")
    assert response.status_code == 201 and response.json()["text_source"] == "AI_SUGGESTION_EDITED"


def test_editing_chat_sourced_finding_marks_it_edited(client, db_session, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id)
    finding = create(client, lead_assessor, engagement.id, criterion.id, message.id).json()
    response = client.patch(f"/api/engagements/{engagement.id}/findings/{finding['id']}",
        headers=login_headers(client, lead_assessor.email), json={"justification": "Changed by assessor"})
    assert response.status_code == 200 and response.json()["text_source"] == "AI_SUGGESTION_EDITED"


def test_chat_draft_must_belong_to_user_engagement_and_criterion(client, db_session, demo_users, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id, user_id=demo_users["assessor"].id)
    assert create(client, lead_assessor, engagement.id, criterion.id, message.id).status_code == 403
    other, other_criterion, _, _ = setup_chat(db_session, lead_assessor)
    other_message = draft_message(db_session, lead_assessor, other.id, other_criterion.id)
    assert create(client, lead_assessor, engagement.id, criterion.id, other_message.id).status_code == 422
    second = type(criterion)(requirement_id="9.9", title="Other", requirement_text="Other", assessment_question="Other")
    db_session.add(second); db_session.flush(); db_session.add(EngagementScope(engagement_id=engagement.id, criterion_id=second.id, added_by=lead_assessor.id)); db_session.commit()
    lead_message = draft_message(db_session, lead_assessor, engagement.id, criterion.id)
    assert create(client, lead_assessor, engagement.id, second.id, lead_message.id).status_code == 422


@pytest.mark.parametrize("mode,status", [("chat", "OK"), ("draft_workpaper", "FAILED"), ("draft_workpaper", "BLOCKED")])
def test_chat_source_must_be_successful_workpaper_draft(client, db_session, lead_assessor, mode, status):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id, mode=mode, status=status)
    assert create(client, lead_assessor, engagement.id, criterion.id, message.id).status_code == 422


def test_chat_source_cannot_be_combined_with_analysis_or_client_text_source(client, db_session, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id)
    analysis = AIAnalysis(engagement_id=engagement.id, criterion_id=criterion.id, evidence_ids=[], input_hashes={}, provider="mock", model="mock", prompt_version="test", requested_by=lead_assessor.id, requested_at=datetime.now(UTC), completed_at=datetime.now(UTC), status="COMPLETED", output_json={})
    db_session.add(analysis); db_session.commit()
    headers = login_headers(client, lead_assessor.email); path = f"/api/engagements/{engagement.id}/findings"
    assert client.post(path, headers=headers, json={"criterion_id": criterion.id, "source_chat_message_id": message.id, "source_analysis_id": analysis.id}).status_code == 422
    assert client.post(path, headers=headers, json={"criterion_id": criterion.id, "source_chat_message_id": message.id, "text_source": "AI_SUGGESTION"}).status_code == 422
