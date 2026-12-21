import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import AIAnalysis, AIChatMessage, AuditLog, EngagementScope, Finding, FindingVersion
from conftest import login_headers
from test_chat import setup_chat
from test_findings import make_analysis


@pytest.fixture
def editable_workpaper(client, db_session, lead_assessor):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    original = create(client, lead_assessor, engagement.id, criterion.id, None,
                      narrative="Manual observation", notes="Keep these notes")
    assert original.status_code == 201
    finding = db_session.get(Finding, original.json()["id"])
    message = draft_message(db_session, lead_assessor, engagement.id, criterion.id,
                            draft={"narrative": "Review incomplete"})
    path = f"/api/engagements/{engagement.id}/findings/{finding.id}"
    payload = {
        "source_chat_message_id": message.id,
        "result": "NOT_TESTED",
        "narrative": "Review incomplete",
        "procedures": json.loads(message.content)["procedures"],
        "evidence_ids": [evidence.id],
        "justification": "",
    }
    return path, login_headers(client, lead_assessor.email), finding, message, payload


# FR-17, FR-19: applying a draft saves a new version only on explicit PATCH.
@pytest.mark.parametrize("status", ["DRAFT", "RETURNED"])
def test_apply_chat_to_existing_version(client, db_session, editable_workpaper, status):
    path, headers, finding, message, payload = editable_workpaper
    finding.status = status
    db_session.commit()
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == 200
    saved = response.json()
    assert saved["id"] == finding.id
    assert saved["current_version"] == 2 and saved["status"] == "DRAFT"
    assert saved["text_source"] == "AI_SUGGESTION"
    assert saved["notes"] == "Keep these notes"
    for field in payload:
        assert saved[field] == payload[field]
    original = db_session.scalar(select(FindingVersion).where(
        FindingVersion.finding_id == finding.id, FindingVersion.version == 1))
    assert original.narrative == "Manual observation"
    assert original.text_source == "MANUAL"
    assert original.evidence_ids == []
    assert client.get(path, headers=headers).json()["source_chat_message_id"] == message.id


# FR-17, FR-28: an incomplete draft may be saved before it is ready for review.
def test_save_ai_draft_without_direct_references(client, editable_workpaper):
    path, headers, _, message, payload = editable_workpaper
    payload.update(result="IN_PLACE", evidence_ids=[])
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == 200
    assert response.json()["source_chat_message_id"] == message.id
    assert response.json()["status"] == "DRAFT"
    assert client.post(f"{path}/submit", headers=headers).status_code == 422


# FR-19, FR-30: a structured citation can supply an approved direct reference.
def test_saved_ai_draft_appears_in_version_history(client, db_session, editable_workpaper):
    path, headers, _, message, payload = editable_workpaper
    payload["procedures"][0]["evidence_ids"] = payload["evidence_ids"]
    draft = json.loads(message.content)
    draft.update(procedures=payload["procedures"], suggested_result="IN_PLACE")
    message.content = json.dumps(draft)
    db_session.commit()
    payload["result"] = "IN_PLACE"
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == 200
    history = client.get(f"{path}/versions", headers=headers)
    assert history.status_code == 200
    versions = {row["version"]: row for row in history.json()}
    assert versions[1]["text_source"] == "MANUAL"
    assert versions[2]["text_source"] == "AI_SUGGESTION"
    assert versions[2]["narrative"] == payload["narrative"]
    assert versions[2]["evidence_ids"] == payload["evidence_ids"]


def test_apply_revised_chat_text(client, editable_workpaper):
    path, headers, _, message, payload = editable_workpaper
    payload["narrative"] = "Assessor revision"
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == 200
    assert response.json()["text_source"] == "AI_SUGGESTION_EDITED"
    assert response.json()["source_chat_message_id"] == message.id


# FR-30: only one current source, with the transition recorded by ID.
def test_apply_chat_replaces_analysis(client, db_session, lead_assessor, editable_workpaper):
    path, headers, finding, message, payload = editable_workpaper
    analysis = make_analysis(db_session, finding.engagement_id, finding.criterion_id, lead_assessor.id)
    finding.source_analysis_id = analysis.id
    db_session.commit()
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == 200
    assert response.json()["source_analysis_id"] is None
    assert response.json()["source_chat_message_id"] == message.id
    event = db_session.scalars(select(AuditLog).where(AuditLog.action == "workpaper_draft_applied")).one()
    assert event.details["previous_analysis_id"] == analysis.id
    assert event.details["source_chat_message_id"] == message.id
    assert payload["narrative"] not in str(event.details)


@pytest.mark.parametrize("status", ["APPROVED", "SUBMITTED"])
def test_apply_chat_refuses_locked_workpaper(client, db_session, editable_workpaper, status):
    path, headers, finding, _, payload = editable_workpaper
    finding.status = status
    db_session.commit()
    assert client.patch(path, headers=headers, json=payload).status_code == 409
    db_session.refresh(finding)
    assert finding.current_version == 1 and finding.source_chat_message_id is None


@pytest.mark.parametrize("invalid", ["other_owner", "chat", "failed", "wrong_criterion", "missing"])
def test_apply_invalid_source_leaves_draft_unchanged(
    client, db_session, demo_users, editable_workpaper, invalid
):
    path, headers, finding, message, payload = editable_workpaper
    if invalid == "other_owner":
        message.user_id = demo_users["assessor"].id
    elif invalid == "chat":
        message.mode = "chat"
    elif invalid == "failed":
        message.status = "FAILED"
    elif invalid == "wrong_criterion":
        message.criterion_id = None
    else:
        payload["source_chat_message_id"] = message.id + 100
    db_session.commit()
    response = client.patch(path, headers=headers, json=payload)
    assert response.status_code == (403 if invalid == "other_owner" else 422)
    db_session.refresh(finding)
    assert finding.narrative == "Manual observation"
    assert finding.current_version == 1 and finding.source_chat_message_id is None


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
