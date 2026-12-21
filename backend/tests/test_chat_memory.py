from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AIChatMessage, EngagementMember, Finding
from app.services import ai as ai_service
from conftest import login_headers
from test_chat import chat, setup_chat


def test_second_message_includes_first_turn_in_prompt(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    prompts = []
    monkeypatch.setattr(ai_service, "call_model", lambda system, prompt, *_: prompts.append(prompt) or "first reply")
    first = chat(client, lead_assessor, engagement.id, "first question")
    conversation_id = first.json()["conversation_id"]
    monkeypatch.setattr(ai_service, "call_model", lambda system, prompt, *_: prompts.append(prompt) or "second reply")
    assert chat(client, lead_assessor, engagement.id, "second question", conversation_id=conversation_id).status_code == 200
    assert "user: first question" in prompts[-1] and "assistant: first reply" in prompts[-1]


def test_new_conversation_does_not_receive_other_history(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    prompts = []
    monkeypatch.setattr(ai_service, "call_model", lambda system, prompt, *_: prompts.append(prompt) or "reply")
    chat(client, lead_assessor, engagement.id, "private first")
    chat(client, lead_assessor, engagement.id, "new conversation")
    assert "private first" not in prompts[-1]


def test_blocked_turn_is_not_sent_in_later_history(client, db_session, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    prompts = []
    monkeypatch.setattr(ai_service, "call_model", lambda system, prompt, *_: prompts.append(prompt) or "reply")
    first = chat(client, lead_assessor, engagement.id, "safe")
    assert chat(client, lead_assessor, engagement.id, "4111111111111111", conversation_id=first.json()["conversation_id"]).status_code == 422
    assert chat(client, lead_assessor, engagement.id, "after block", conversation_id=first.json()["conversation_id"]).status_code == 200
    assert "[blocked: card number detected]" not in prompts[-1]


def test_conversation_owner_controls_list_messages_and_delete(client, db_session, demo_users, lead_assessor, monkeypatch):
    engagement, _, _, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "reply")
    response = chat(client, lead_assessor, engagement.id, "private")
    conversation_id = response.json()["conversation_id"]
    base = f"/api/engagements/{engagement.id}/chat/conversations/{conversation_id}"
    assert client.get(f"/api/engagements/{engagement.id}/chat/conversations", headers=login_headers(client, lead_assessor.email)).status_code == 200
    assert client.get(base + "/messages", headers=login_headers(client, lead_assessor.email)).status_code == 200
    assert client.get(base + "/messages", headers=login_headers(client, demo_users["assessor"].email)).status_code == 404
    assert client.delete(base, headers=login_headers(client, lead_assessor.email)).status_code == 204
    db_session.add(EngagementMember(engagement_id=engagement.id, user_id=demo_users["assessor"].id, role="assessor"))
    db_session.commit()
    other = chat(client, demo_users["assessor"], engagement.id, "assessor private")
    other_base = f"/api/engagements/{engagement.id}/chat/conversations/{other.json()['conversation_id']}"
    assert client.get(other_base + "/messages", headers=login_headers(client, lead_assessor.email)).status_code == 404


def test_general_question_without_approved_evidence_returns_200(client, db_session, lead_assessor, monkeypatch):
    engagement, _, evidence, _ = setup_chat(db_session, lead_assessor)
    evidence.status = "SANITISATION_PENDING"
    db_session.commit()
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "A general answer")
    assert chat(client, lead_assessor, engagement.id, "What is an audit trail?").status_code == 200


def test_prompt_uses_real_citation_example_not_placeholder():
    from pathlib import Path
    prompt = (Path(__file__).parents[1] / "app" / "prompts" / "chat_v1.txt").read_text(encoding="utf-8")
    assert "[E<id>]" not in prompt and "[E12]" in prompt


def test_fenced_draft_parses_and_does_not_create_finding(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: '```json\n{"procedures": [], "narrative": "The supplied evidence was reviewed; no final conclusion is supported.", "suggested_result": "NOT_TESTED", "justification": "", "gaps": []}\n```')
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id,
        evidence_ids=[evidence.id])
    assert response.status_code == 200 and db_session.scalar(select(Finding)) is None


def test_invalid_draft_retries_once_then_succeeds(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    replies = iter(["not json", '{"procedures": [], "narrative": "The supplied evidence was reviewed; no final conclusion is supported.", "suggested_result": "NOT_TESTED", "justification": "", "gaps": []}'])
    monkeypatch.setattr(ai_service, "call_model", lambda *_: next(replies))
    assert chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id,
        evidence_ids=[evidence.id]).status_code == 200


def test_invalid_draft_twice_returns_readable_502_and_failed_message(client, db_session, lead_assessor, monkeypatch):
    engagement, criterion, evidence, _ = setup_chat(db_session, lead_assessor)
    monkeypatch.setattr(ai_service, "call_model", lambda *_: "garbage")
    response = chat(client, lead_assessor, engagement.id, mode="draft_workpaper", criterion_id=criterion.id,
        evidence_ids=[evidence.id])
    assert response.status_code == 502
    assert "structured draft" in response.json()["detail"]
    failed = list(db_session.scalars(select(AIChatMessage).where(
        AIChatMessage.conversation_id.is_not(None), AIChatMessage.status == "FAILED"
    ).order_by(AIChatMessage.id)).all())
    user_row = next(item for item in failed if item.role == "user")
    assistant_row = next(item for item in failed if item.role == "assistant")
    assert user_row.content == "hello" and user_row.status != "OK"
    assert assistant_row.content == "[failed: invalid structured draft]" and assistant_row.status != "OK"
    assert "garbage" not in assistant_row.content
    prompts = []
    monkeypatch.setattr(ai_service, "call_model", lambda system, prompt, *_: prompts.append(prompt) or "normal reply")
    assert chat(client, lead_assessor, engagement.id, "next question", conversation_id=assistant_row.conversation_id).status_code == 200
    assert "hello" not in prompts[-1] and "garbage" not in prompts[-1]
