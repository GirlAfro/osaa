import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AIChatMessage, AIConsent, AuditLog, Criterion, Engagement, EngagementMember, EngagementScope, Evidence, EvidencePage, Finding
from app.services import ai as ai_service
from app.services.chat import parse_draft, system_prompt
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
    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[evidence.id])
    assert response.status_code == 200
    assert evidence.pages[0].text in captured["prompt"]
    assert f"[E{evidence.id}]" in captured["prompt"] and pending.pages[0].text not in captured["prompt"]
    assert response.json()["cited_evidence_ids"] == [evidence.id]
    assert response.json()["invalid_citations"] == [999]
    assert "Response withheld" in response.json()["answer"]
    stored = db_session.get(AIChatMessage, response.json()["message_id"])
    assert stored.content == response.json()["answer"]
    assert "[E999]" not in stored.content


# DEF-AI-01: an example ID is not a source for the current assessment.
@pytest.mark.parametrize("mode", ["chat", "draft_workpaper"])
def test_prompt_explains_redaction_and_limits_claims_to_selected_evidence(mode):
    prompt = system_prompt(mode)
    assert "[E12]" not in prompt
    assert "audit application inserts [PAN_REDACTED]" in prompt
    assert "does not prove that the assessed system masked" in prompt
    assert "Use only evidence selected for this request" in prompt
    assert "If evidence is insufficient, use NOT_TESTED" in prompt


def test_selected_reference_remains_visible(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    answer = f"Approved control evidence [E{evidence.id}]"
    monkeypatch.setattr(ai_service, "call_model", lambda *_: answer)
    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id,
                    evidence_ids=[evidence.id])
    assert response.status_code == 200
    assert response.json()["answer"] == answer
    assert response.json()["cited_evidence_ids"] == [evidence.id]
    assert response.json()["invalid_citations"] == []


def test_no_selection_withholds_invented_policy_claim(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "Policies verified [E12]")
    response = chat(client, lead_assessor, engagement.id, evidence_ids=[])
    assert response.status_code == 200
    assert response.json()["invalid_citations"] == [12]
    assert "Response withheld" in response.json()["answer"]
    assert "Policies verified" not in response.json()["answer"]


@pytest.mark.parametrize("correct_retry", [True, False])
def test_draft_rechecks_inline_sources_after_retry(
    client, db_session, lead_assessor, monkeypatch, correct_retry
):
    engagement, criterion, evidence, pending = setup_chat(db_session, lead_assessor)
    calls = []

    def provider(*_):
        calls.append(True)
        source = evidence if correct_retry and len(calls) == 2 else pending
        return json.dumps({
            "procedures": [], "narrative": f"Control reviewed [E{source.id}]",
            "suggested_result": "NOT_TESTED", "justification": "", "gaps": [],
        })

    monkeypatch.setattr(ai_service, "call_model", provider)
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper",
                    criterion_id=criterion.id, evidence_ids=[evidence.id])
    assert len(calls) == 2
    if correct_retry:
        assert response.status_code == 200
        assert response.json()["cited_evidence_ids"] == [evidence.id]
        assert response.json()["draft"]["narrative"] == f"Control reviewed [E{evidence.id}]"
    else:
        assert response.status_code == 502
        assert "structured draft" in response.json()["detail"]
    replies = db_session.scalars(select(AIChatMessage).where(
        AIChatMessage.engagement_id == engagement.id, AIChatMessage.role == "assistant"
    )).all()
    assert len(replies) == 1
    assert f"[E{pending.id}]" not in replies[0].content


def test_chat_sends_only_explicitly_selected_evidence(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, selected, _ = setup_chat(db_session, lead_assessor)
    other = Evidence(engagement=engagement, criterion=criterion, type="document", title="Other approved",
        collected_at=datetime.now(UTC), collected_by=lead_assessor.id, status="SANITISATION_APPROVED")
    other.pages.append(EvidencePage(page_number=1, text="UNSELECTED_MARKER", method="pdf_text"))
    db_session.add(other); db_session.commit()
    captured = {}
    monkeypatch.setattr(ai_service, "call_model", lambda _, prompt, *_args: captured.setdefault("prompt", prompt) or "answer")

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[selected.id])

    assert response.status_code == 200
    assert f"[E{selected.id}]" in captured["prompt"]
    assert selected.pages[0].text in captured["prompt"]
    assert "UNSELECTED_MARKER" not in captured["prompt"]


def test_chat_without_evidence_does_not_attach_approved_evidence(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    captured = {}
    monkeypatch.setattr(ai_service, "call_model", lambda _, prompt, *_args: captured.setdefault("prompt", prompt) or "answer")

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id)

    assert response.status_code == 200
    assert "Approved control evidence." not in captured["prompt"]


def test_empty_evidence_selection_does_not_attach_approved_evidence(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    captured = {}
    monkeypatch.setattr(ai_service, "call_model", lambda _, prompt, *_args: captured.setdefault("prompt", prompt) or "answer")

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[])

    assert response.status_code == 200
    assert "Approved control evidence." not in captured["prompt"]


def test_draft_requires_explicit_evidence_selection(client, db_session, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)

    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id)

    assert response.status_code == 422


def test_cross_requirement_approved_evidence_is_allowed(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    other_criterion = Criterion(requirement_id="9.9", title="Other", requirement_text="Other", assessment_question="Other")
    other = Evidence(engagement=engagement, criterion=other_criterion, type="document", title="Cross requirement",
        collected_at=datetime.now(UTC), collected_by=lead_assessor.id, status="SANITISATION_APPROVED")
    other.pages.append(EvidencePage(page_number=1, text="CROSS_REQUIREMENT_MARKER", method="pdf_text"))
    db_session.add_all([other_criterion, other]); db_session.commit()
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "answer")

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[other.id])

    assert response.status_code == 200


def test_mixed_valid_and_invalid_evidence_is_rejected(client, db_session, lead_assessor):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[evidence.id, 999999])

    assert response.status_code == 409


def test_cross_engagement_evidence_is_rejected_for_chat(client, db_session, lead_assessor):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    _, _, other_evidence, _ = setup_chat(db_session, lead_assessor)

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id,
        evidence_ids=[other_evidence.id])

    assert response.status_code == 409


@pytest.mark.parametrize("status", ["SANITISATION_PENDING", "SANITISATION_REJECTED"])
def test_ineligible_evidence_is_rejected_for_chat(client, db_session, lead_assessor, status):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    evidence.status = status
    db_session.commit()

    response = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[evidence.id])

    assert response.status_code == 409


def test_previous_citation_is_not_valid_without_current_selection(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    replies = iter([f"See [E{evidence.id}]", f"See [E{evidence.id}]"])
    monkeypatch.setattr(ai_service, "call_model", lambda *_: next(replies))
    first = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id, evidence_ids=[evidence.id])

    second = chat(client, lead_assessor, engagement.id, criterion_id=criterion.id,
        conversation_id=first.json()["conversation_id"])

    assert second.status_code == 200
    assert second.json()["cited_evidence_ids"] == []
    assert second.json()["invalid_citations"] == [evidence.id]


def test_consent_withdrawal_blocks_draft_retry(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, _, _ = setup_chat(db_session, lead_assessor)
    calls = 0

    def provider(*_):
        nonlocal calls
        calls += 1
        db_session.add(AIConsent(engagement_id=engagement.id, consent_date=datetime.now(UTC),
            given_by_name="Client", given_by_role="Owner", scope_of_ai_use="Draft", withdrawn=True,
            recorded_by=lead_assessor.id))
        db_session.commit()
        return "not json"

    monkeypatch.setattr(ai_service, "call_model", provider)
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper",
        criterion_id=criterion.id, evidence_ids=[db_session.scalar(select(Evidence).where(Evidence.engagement_id == engagement.id)).id])

    assert response.status_code == 409
    assert calls == 1


def test_output_pan_and_invalid_draft_are_failed(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "4111111111111111")
    response = chat(client, lead_assessor, engagement.id)
    assert response.status_code == 502 and "4111111111111111" not in response.text
    assert all("4111111111111111" not in item.content for item in db_session.scalars(select(AIChatMessage)).all())
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "not json")
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id,
        evidence_ids=[evidence.id])
    assert response.status_code == 502
    assert db_session.scalars(select(AIChatMessage).where(AIChatMessage.status == "FAILED")).all()


def test_draft_is_structured_does_not_create_finding_and_invalid_evidence_is_reported(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: '{"procedures":[{"procedure_ref":"1.1","response":"check","evidence_ids":[999]}],"narrative":"The supplied evidence was reviewed; the cited procedure reference is invalid.","suggested_result":"NOT_TESTED","justification":"","gaps":[]}')
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id,
        evidence_ids=[evidence.id])
    assert response.status_code == 200 and response.json()["draft"]["procedures"][0]["evidence_ids"] == []
    assert response.json()["invalid_citations"] == [999]
    assert any("unselected evidence" in gap for gap in response.json()["draft"]["gaps"])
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


def test_official_openai_draft_uses_strict_json_schema(monkeypatch):
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "{}"}}]}

    def post(url, headers, json, timeout):
        captured["request"] = json
        return Response()

    monkeypatch.setattr(ai_service.settings, "ai_provider", "openai")
    monkeypatch.setattr(ai_service.settings, "ai_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(ai_service.httpx, "post", post)

    ai_service.call_model("draft instructions", "draft request", 0.1, True, True)

    response_format = captured["request"]["response_format"]
    assert response_format["type"] == "json_schema"
    assert response_format["json_schema"]["strict"] is True
    assert response_format["json_schema"]["schema"]["additionalProperties"] is False
    schema = response_format["json_schema"]["schema"]
    assert "narrative" in schema["required"]
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["properties"]["narrative"]["minLength"] == 1


def test_structured_draft_preserves_narrative(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(
        ai_service,
        "call_model",
        lambda *_: '{"procedures":[],"narrative":"The supplied evidence was reviewed; limitations remain.","suggested_result":"NOT_TESTED","justification":"More evidence is needed.","gaps":["Additional evidence is needed."]}',
    )

    response = chat(
        client,
        lead_assessor,
        engagement.id,
        mode="draft_workpaper",
        criterion_id=criterion.id,
        evidence_ids=[evidence.id],
    )

    assert response.status_code == 200
    assert response.json()["draft"]["narrative"] == "The supplied evidence was reviewed; limitations remain."


def test_historical_draft_without_narrative_defaults_empty():
    draft, invalid = parse_draft(
        '{"procedures":[],"suggested_result":"NOT_TESTED","justification":"","gaps":[]}',
        set(),
        {},
    )

    assert draft.narrative == ""
    assert invalid == []


@pytest.mark.parametrize(
    "draft_json",
    [
        '{"procedures":[],"suggested_result":"NOT_TESTED","justification":"","gaps":[]}',
        '{"procedures":[],"narrative":"   ","suggested_result":"NOT_TESTED","justification":"","gaps":[]}',
    ],
)
def test_new_draft_rejects_missing_or_blank_narrative(
    client, db_session, lead_assessor, monkeypatch, draft_json
):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: draft_json)

    response = chat(
        client,
        lead_assessor,
        engagement.id,
        mode="draft_workpaper",
        criterion_id=criterion.id,
        evidence_ids=[evidence.id],
    )

    assert response.status_code == 502
    assert "structured draft" in response.json()["detail"]
    failure = db_session.scalars(select(AuditLog).where(AuditLog.action == "chat_failed")).all()[-1]
    assert failure.details["reason_code"] == "INVALID_DRAFT_SCHEMA"


@pytest.mark.parametrize("refusal_call", [1, 2], ids=["initial", "retry"])
def test_draft_provider_refusal_returns_safe_error(client, db_session, lead_assessor, monkeypatch, refusal_call):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    calls = 0

    def refuse(*_):
        nonlocal calls
        calls += 1
        if calls < refusal_call:
            return "invalid draft"
        raise ai_service.AIProviderRefusal("provider refused")

    monkeypatch.setattr(ai_service, "call_model", refuse)
    response = chat(
        client,
        lead_assessor,
        engagement.id,
        mode="draft_workpaper",
        criterion_id=criterion.id,
        evidence_ids=[evidence.id],
    )

    assert response.status_code == 502
    assert "structured draft" in response.json()["detail"]
    assert "provider refused" not in response.text
    assert calls == refusal_call
    assert response.json()["detail"] == (
        "The assistant could not produce a structured draft. Try again or write the workpaper manually."
    )
    failure = db_session.scalars(select(AuditLog).where(AuditLog.action == "chat_failed")).all()[-1]
    assert failure.details["reason_code"] == "PROVIDER_REFUSAL"


@pytest.mark.parametrize("mode, error_type, reason", [
    ("chat", ai_service.AIProviderRefusal, "PROVIDER_REFUSAL"),
    ("draft_workpaper", ai_service.AIProviderError, "PROVIDER_ERROR"),
])
def test_other_initial_provider_errors_remain_generic(
    client, db_session, lead_assessor, monkeypatch, mode, error_type, reason
):
    # FR-24: keep the specific cause in the audit trail.
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)

    def fail(*_):
        raise error_type("private provider detail")

    monkeypatch.setattr(ai_service, "call_model", fail)
    response = chat(client, lead_assessor, engagement.id, mode=mode,
                    criterion_id=criterion.id, evidence_ids=[evidence.id])
    assert response.status_code == 502
    assert response.json()["detail"] == "AI provider failed"
    assert "private provider detail" not in response.text
    event = db_session.scalars(select(AuditLog).where(AuditLog.action == "chat_failed")).one()
    assert event.details["reason_code"] == reason
