from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import get_current_user, get_membership, require_ai_consent, require_in_scope
from app.models import AIChatMessage, AIConversation, User
from app.schemas import ChatCreate, ChatMessageOut, ChatResponse
from app.services import ai as ai_service
from app.services.audit import log
from app.services.chat import CHAT_PROMPT_VERSION, DRAFT_PROMPT_VERSION, build_context, conversation_history, draft_json, parse_draft, system_prompt, validate_citations
from app.services.masking import scan_pan_candidates_with_diagnostics

router = APIRouter(prefix="/api/engagements", tags=["ai-chat"])
DRAFT_FAILURE_DETAIL = "The assistant could not produce a structured draft. Try again or write the workpaper manually."


def _provider_context(db: Session, engagement_id: int, user: User, payload: ChatCreate):
    db.flush()
    db.expire_all()
    get_membership(db, engagement_id, user)
    require_ai_consent(db, engagement_id, user)
    if payload.criterion_id is not None:
        require_in_scope(db, engagement_id, payload.criterion_id, user)
    return build_context(
        db, engagement_id, payload.criterion_id, payload.notes, payload.evidence_ids
    )


def _save(db: Session, item: AIChatMessage) -> None:
    db.add(item)
    db.flush()


def _conversation(db: Session, user: User, engagement_id: int, payload: ChatCreate) -> AIConversation:
    if payload.conversation_id is not None:
        item = db.scalar(select(AIConversation).where(
            AIConversation.id == payload.conversation_id,
            AIConversation.engagement_id == engagement_id,
            AIConversation.user_id == user.id,
        ))
        if item is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return item
    now = datetime.now(UTC)
    item = AIConversation(engagement_id=engagement_id, user_id=user.id, criterion_id=payload.criterion_id,
        title=payload.message[:60], created_at=now, updated_at=now)
    db.add(item)
    db.flush()
    log(db, user, "conversation_created", "ai_conversation", str(item.id), engagement_id=engagement_id, conversation_id=item.id)
    return item


@router.post("/{engagement_id}/chat", response_model=ChatResponse)
def send_chat(engagement_id: int, payload: ChatCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> ChatResponse:
    get_membership(db, engagement_id, user)
    require_ai_consent(db, engagement_id, user)
    if payload.mode == "draft_workpaper" and payload.criterion_id is None:
        raise HTTPException(status_code=422, detail="criterion_id is required for draft_workpaper mode")
    if payload.mode == "draft_workpaper" and not payload.evidence_ids:
        raise HTTPException(status_code=422, detail="At least one evidence item is required for a draft")
    if payload.criterion_id is not None:
        require_in_scope(db, engagement_id, payload.criterion_id, user)
    conversation = _conversation(db, user, engagement_id, payload)
    prompt_version = CHAT_PROMPT_VERSION if payload.mode == "chat" else DRAFT_PROMPT_VERSION
    model = settings.ai_model or "mock"
    typed = payload.message + ("\n" + payload.notes if payload.notes else "")
    if scan_pan_candidates_with_diagnostics(typed)[1]:
        _save(db, AIChatMessage(engagement_id=engagement_id, user_id=user.id, conversation_id=conversation.id,
            criterion_id=payload.criterion_id, role="user", mode=payload.mode, content="[blocked: card number detected]",
            status="BLOCKED", prompt_version=prompt_version, model=model))
        log(db, user, "chat_blocked", "ai_chat", None, engagement_id=engagement_id, user_id=user.id, mode=payload.mode, message_length=len(payload.message), reason_code="pan_guard", outcome="DENIED")
        db.commit()
        raise HTTPException(status_code=422, detail="Card number detected. Remove it and try again.")
    context, valid_ids, truncated, evidence_text = build_context(
        db, engagement_id, payload.criterion_id, payload.notes, payload.evidence_ids
    )
    prior = conversation_history(db, conversation.id)
    _save(db, AIChatMessage(engagement_id=engagement_id, user_id=user.id, conversation_id=conversation.id,
        criterion_id=payload.criterion_id, role="user", mode=payload.mode, content=payload.message,
        status="OK", prompt_version=prompt_version, model=model))
    context, valid_ids, truncated, evidence_text = _provider_context(db, engagement_id, user, payload)
    history = f"conversation history (oldest first):\n{prior}\n" if prior else ""
    user_prompt = history + context + "\nassessor request:\n" + payload.message
    if scan_pan_candidates_with_diagnostics(system_prompt(payload.mode) + "\n" + user_prompt)[1]:
        return _failed(db, user, engagement_id, payload, conversation, "[blocked: card number in prompt]", 502)
    try:
        raw = ai_service.call_model(system_prompt(payload.mode), user_prompt, 0.2 if payload.mode == "chat" else 0.1,
            payload.mode == "draft_workpaper", payload.mode == "draft_workpaper")
    except HTTPException:
        raise
    except Exception as error:
        detail = "AI provider failed"
        if payload.mode == "draft_workpaper" and isinstance(error, ai_service.AIProviderRefusal):
            detail = DRAFT_FAILURE_DETAIL
        return _failed(
            db,
            user,
            engagement_id,
            payload,
            conversation,
            "[failed: provider error]",
            502,
            detail=detail,
            failure_category=getattr(error, "category", "PROVIDER_ERROR"),
        )
    return _complete(db, user, engagement_id, payload, conversation, raw, valid_ids, evidence_text, truncated, prompt_version, model, prior)


def _failed(db: Session, user: User, engagement_id: int, payload: ChatCreate, conversation: AIConversation,
            content: str, code: int, detail: str = "AI provider failed",
            failure_category: str = "PROVIDER_ERROR") -> ChatResponse:
    latest_user = db.scalar(select(AIChatMessage).where(
        AIChatMessage.conversation_id == conversation.id, AIChatMessage.role == "user"
    ).order_by(AIChatMessage.id.desc()))
    if latest_user is not None and latest_user.status == "OK":
        latest_user.status = "FAILED"
    item = AIChatMessage(engagement_id=engagement_id, user_id=user.id, conversation_id=conversation.id,
        criterion_id=payload.criterion_id, role="assistant", mode=payload.mode, content=content, status="FAILED",
        prompt_version=CHAT_PROMPT_VERSION if payload.mode == "chat" else DRAFT_PROMPT_VERSION, model=settings.ai_model or "mock")
    _save(db, item)
    log(db, user, "chat_blocked" if content.startswith("[blocked:") else "chat_failed", "ai_chat", str(item.id), engagement_id=engagement_id, mode=payload.mode, message_length=len(payload.message), reason_code="PAN_GUARD" if "card number" in detail.lower() else failure_category, outcome="DENIED" if content.startswith("[blocked:") else "SUCCESS")
    db.commit()
    raise HTTPException(status_code=code, detail=detail)


def _complete(db: Session, user: User, engagement_id: int, payload: ChatCreate, conversation: AIConversation,
              raw: str, valid_ids: set[int], evidence_text: dict[int, str], truncated: bool,
              prompt_version: str, model: str, prior: str) -> ChatResponse:
    if scan_pan_candidates_with_diagnostics(raw)[1]:
        return _failed(db, user, engagement_id, payload, conversation, "[blocked: card number in output]", 502,
                       "Card number detected in assistant output")
    try:
        if payload.mode == "chat":
            cited, invalid = validate_citations(raw, valid_ids)
            answer, draft = raw, None
            if invalid:
                answer = "Response withheld because it cited unselected evidence. Check the selection and try again."
        else:
            try:
                draft, invalid = parse_draft(raw, valid_ids, evidence_text, require_narrative=True)
            except HTTPException:
                raise
            except Exception:
                context, valid_ids, truncated, evidence_text = _provider_context(db, engagement_id, user, payload)
                history = f"conversation history (oldest first):\n{prior}\n" if prior else ""
                retry_prompt = (
                    history + context + "\nassessor request:\n" + payload.message
                    + "\nPrevious response was invalid. Return only this JSON object shape, with no markdown or extra fields: "
                    + '{"procedures":[{"procedure_ref":"...","response":"...","evidence_ids":[]}],'
                    + '"narrative":"...",'
                    + '"suggested_result":"NOT_TESTED","justification":"...","gaps":["..."]}. '
                    + "All fields are mandatory, narrative must be meaningful, non-empty, and evidence-based, evidence_ids must contain numeric supplied IDs, and null is not allowed."
                )
                if scan_pan_candidates_with_diagnostics(retry_prompt)[1]:
                    return _failed(db, user, engagement_id, payload, conversation, "[blocked: card number in prompt]", 502)
                raw = ai_service.call_model(system_prompt(payload.mode), retry_prompt, 0.1, True, True)
                if scan_pan_candidates_with_diagnostics(raw)[1]:
                    return _failed(db, user, engagement_id, payload, conversation, "[blocked: card number in output]", 502,
                                   "Card number detected in assistant output")
                draft, invalid = parse_draft(raw, valid_ids, evidence_text, require_narrative=True)
            answer = draft_json(draft)
            cited, _ = validate_citations(answer, valid_ids)
    except HTTPException:
        raise
    except Exception as error:
        content = "[failed: invalid structured draft]" if payload.mode == "draft_workpaper" else "[failed: invalid model response]"
        detail = DRAFT_FAILURE_DETAIL if payload.mode == "draft_workpaper" else "AI provider failed"
        return _failed(
            db,
            user,
            engagement_id,
            payload,
            conversation,
            content,
            502,
            detail,
            getattr(error, "category", "PROVIDER_ERROR"),
        )
    assistant = AIChatMessage(engagement_id=engagement_id, user_id=user.id, conversation_id=conversation.id,
        criterion_id=payload.criterion_id, role="assistant", mode=payload.mode, content=answer, status="OK",
        prompt_version=prompt_version, model=model)
    _save(db, assistant)
    conversation.updated_at = datetime.now(UTC)
    log(db, user, "chat_message", "ai_chat", str(assistant.id), engagement_id=engagement_id, user_id=user.id,
        mode=payload.mode, criterion_id=payload.criterion_id, conversation_id=conversation.id, message_length=len(payload.message))
    if payload.mode == "draft_workpaper":
        log(db, user, "draft_requested", "ai_chat", str(assistant.id), engagement_id=engagement_id, criterion_id=payload.criterion_id)
    db.commit()
    return ChatResponse(message_id=assistant.id, conversation_id=conversation.id, answer=answer if payload.mode == "chat" else None,
        draft=draft, cited_evidence_ids=cited, invalid_citations=invalid, truncated=truncated)


@router.get("/{engagement_id}/chat", response_model=list[ChatMessageOut])
def history(engagement_id: int, limit: int = Query(100, ge=1, le=200), db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[AIChatMessage]:
    get_membership(db, engagement_id, user)
    return list(db.scalars(select(AIChatMessage).where(AIChatMessage.engagement_id == engagement_id,
        AIChatMessage.user_id == user.id).order_by(AIChatMessage.created_at, AIChatMessage.id).limit(limit)).all())
