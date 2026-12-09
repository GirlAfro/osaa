from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AIChatMessage, Criterion, Evidence
from app.schemas import DraftWorkpaperOut
from app.services.evidence import get_ai_ready_text
from app.services.ai import _normalise

CONTEXT_LIMIT = 60000
CHAT_PROMPT_VERSION = "chat_v1"
DRAFT_PROMPT_VERSION = "workpaper_draft_v1"
HISTORY_LIMIT = 12000


def system_prompt(mode: str) -> str:
    filename = "chat_v1.txt" if mode == "chat" else "workpaper_draft_v1.txt"
    return (Path(__file__).resolve().parent.parent / "prompts" / filename).read_text(encoding="utf-8")


def build_context(
    db: Session, engagement_id: int, criterion_id: int | None, notes: str | None
) -> tuple[str, set[int], bool, dict[int, str]]:
    rows = list(db.scalars(
        select(Evidence).options(selectinload(Evidence.pages)).where(
            Evidence.engagement_id == engagement_id,
            Evidence.status == "SANITISATION_APPROVED",
        ).order_by(Evidence.id)
    ).all())
    if criterion_id is not None:
        rows.sort(key=lambda item: (item.criterion_id != criterion_id, item.id))
    criterion = db.get(Criterion, criterion_id) if criterion_id is not None else None
    parts = []
    if criterion:
        procedures = "\n".join(f"{item.get('ref', '')}: {item.get('text', '')}" for item in (criterion.testing_procedures or []))
        parts.append(
            "criterion code: %s\ncriterion text: %s\nassessment question: %s\ntesting procedures:\n%s"
            % (criterion.requirement_id, criterion.requirement_text or "", criterion.assessment_question, procedures)
        )
    if notes:
        parts.append("assessor notes:\n" + notes)
    parts.append("approved sanitised evidence:")
    used: set[int] = set()
    evidence_text: dict[int, str] = {}
    truncated = False
    current = "\n".join(parts)
    for item in rows:
        text = get_ai_ready_text(item)
        label = f"[E{item.id}]\n{text}\n"
        remaining = CONTEXT_LIMIT - len(current) - 1
        if remaining <= 0:
            truncated = True
            break
        if len(label) > remaining:
            label = label[:remaining]
            truncated = True
        current += "\n" + label
        used.add(item.id)
        evidence_text[item.id] = text
        if truncated:
            break
    return current, used, truncated, evidence_text


def citations(text: str) -> list[int]:
    return list(dict.fromkeys(int(value) for value in re.findall(r"\[E(\d+)\]", text)))


def validate_citations(text: str, valid_ids: set[int]) -> tuple[list[int], list[int]]:
    cited = citations(text)
    return [value for value in cited if value in valid_ids], [value for value in cited if value not in valid_ids]


def conversation_history(db: Session, conversation_id: int) -> str:
    rows = list(db.scalars(select(AIChatMessage).where(
        AIChatMessage.conversation_id == conversation_id,
        AIChatMessage.status == "OK",
        AIChatMessage.role.in_(["user", "assistant"]),
    ).order_by(AIChatMessage.created_at, AIChatMessage.id)).all())
    turns = [f"{item.role}: {item.content}" for item in rows]
    while turns and len("\n".join(turns)) > HISTORY_LIMIT:
        turns.pop(0)
    return "\n".join(turns)


def parse_draft(raw: str, valid_ids: set[int], evidence_text: dict[int, str]) -> tuple[DraftWorkpaperOut, list[int]]:
    payload = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", payload, re.IGNORECASE | re.DOTALL)
    if fenced:
        payload = fenced.group(1).strip()
    start = payload.find("{")
    if start < 0:
        raise ValueError("Draft JSON object not found")
    depth = 0
    quoted = False
    escaped = False
    end = None
    for index in range(start, len(payload)):
        char = payload[index]
        if char == '"' and not escaped:
            quoted = not quoted
        escaped = char == "\\" and not escaped
        if quoted:
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    if end is None:
        raise ValueError("Draft JSON object is incomplete")
    draft = DraftWorkpaperOut.model_validate_json(payload[start:end])
    _, invalid_citations = validate_citations(raw, valid_ids)
    invalid = list(invalid_citations)
    for procedure in draft.procedures:
        for value in procedure.evidence_ids:
            if value not in valid_ids and value not in invalid:
                invalid.append(value)
        procedure.evidence_ids = [value for value in procedure.evidence_ids if value in valid_ids]
    for procedure in draft.procedures:
        if any(not any(_normalise(quote) in _normalise(text) for text in evidence_text.values())
               for quote in re.findall(r'"([^"]{2,})"', procedure.response)):
            draft.gaps.append("A quoted procedure response was not found in approved evidence.")
    return draft, sorted(invalid)


def draft_json(draft: DraftWorkpaperOut) -> str:
    return json.dumps(draft.model_dump())
