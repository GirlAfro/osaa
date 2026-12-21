from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from urllib.parse import urlparse

from app.config import settings
from app.database import SessionLocal
from app.deps import get_membership, require_ai_consent, require_in_scope
from app.models import AIAnalysis, Criterion, Evidence, User
from app.schemas import AIAnalysisResult
from app.services.audit import log
from app.services.evidence import get_ai_ready_text
from app.services.masking import scan_pan_candidates_with_diagnostics

PROMPT_VERSION = "criterion_analysis_v1"
QUEUED = "QUEUED"
RUNNING = "RUNNING"
COMPLETED = "COMPLETED"
FAILED = "FAILED"
TIMED_OUT = "TIMED_OUT"
MAX_TOKENS = 1200


class AIProviderError(RuntimeError):
    category = "PROVIDER_ERROR"


class AIProviderRefusal(AIProviderError):
    category = "PROVIDER_REFUSAL"


class AIResponseTruncated(AIProviderError):
    category = "RESPONSE_TRUNCATED"
WORKPAPER_DRAFT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["procedures", "narrative", "suggested_result", "justification", "gaps"],
    "properties": {
        "procedures": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["procedure_ref", "response", "evidence_ids"],
                "properties": {
                    "procedure_ref": {"type": "string"},
                    "response": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "integer"}},
                },
            },
        },
        "narrative": {"type": "string", "minLength": 1},
        "suggested_result": {
            "type": "string",
            "enum": ["IN_PLACE", "NOT_IN_PLACE", "NOT_APPLICABLE", "NOT_TESTED"],
        },
        "justification": {"type": "string"},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
}


def _system_prompt() -> str:
    path = Path(__file__).resolve().parent.parent / "prompts" / "criterion_analysis_v1.txt"
    return path.read_text(encoding="utf-8")


def _mock_answer(user_prompt: str, system_prompt: str = "") -> str:
    match = re.search(r"--- evidence_id: (\d+) ---\n(.*?)\n--- end evidence", user_prompt, re.S)
    evidence_id = int(match.group(1)) if match else 0
    text = match.group(2).strip() if match else ""
    quote = text[:120]
    if '"procedures"' in system_prompt and '"narrative"' in system_prompt:
        return json.dumps({
            "procedures": [],
            "narrative": "The supplied sanitised evidence was reviewed; the available material is insufficient for a final conclusion.",
            "suggested_result": "NOT_TESTED",
            "justification": "",
            "gaps": ["Additional evidence is needed."],
        })
    if "chat_v1" in system_prompt:
        return "The supplied evidence can be reviewed against the criterion."
    return json.dumps(
        {
            "observations": [
                {
                    "text": "The supplied evidence can be reviewed against the criterion.",
                    "excerpts": [{"evidence_id": evidence_id, "quote": quote}],
                }
            ],
            "gaps": [],
            "indicative_assessment": "Insufficient evidence",
            "rationale": "The mock provider returns a deterministic suggestion for testing.",
        }
    )


def call_model(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    json_mode: bool = True,
    structured_output: bool = False,
) -> str:
    provider = (settings.ai_provider or "mock").strip().lower()
    if provider == "mock":
        return _mock_answer(user_prompt, system_prompt)
    if provider != "openai":
        raise RuntimeError("Unsupported AI provider")

    url = settings.ai_base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url += "/chat/completions"
    response_format = None
    if json_mode:
        official_openai = urlparse(settings.ai_base_url.strip()).hostname == "api.openai.com"
        if structured_output and official_openai:
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": "workpaper_draft",
                    "strict": True,
                    "schema": WORKPAPER_DRAFT_SCHEMA,
                },
            }
        else:
            response_format = {"type": "json_object"}
    request = {
        "model": settings.ai_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": MAX_TOKENS,
    }
    if response_format is not None:
        request["response_format"] = response_format
    try:
        response = httpx.post(
            url,
            headers={"Authorization": f"Bearer {settings.ai_api_key}"},
            json=request,
            timeout=settings.ai_timeout_seconds,
        )
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError, TypeError) as error:
        raise AIProviderError() from error
    try:
        choice = result["choices"][0]
        message = choice["message"]
        if choice.get("finish_reason") == "length":
            raise AIResponseTruncated()
        if choice.get("finish_reason") == "content_filter" or message.get("refusal"):
            raise AIProviderRefusal()
        content = message.get("content")
    except AIProviderError:
        raise
    except (KeyError, IndexError, TypeError):
        raise AIProviderError()
    if not isinstance(content, str) or not content.strip():
        raise AIProviderRefusal()
    return content


def build_user_prompt(criterion: Criterion, evidence: list[tuple[int, str]]) -> str:
    parts = [
        f"criterion requirement_id: {criterion.requirement_id}",
        f"criterion title: {criterion.title}",
        f"criterion requirement_text: {criterion.requirement_text or ''}",
        f"criterion assessment_question: {criterion.assessment_question}",
        "supplied sanitised evidence:",
    ]
    for evidence_id, text in evidence:
        parts.extend(
            [
                f"--- evidence_id: {evidence_id} ---",
                text,
                "--- end evidence",
            ]
        )
    return "\n".join(parts)


def _normalise(value: str) -> str:
    return " ".join(value.split()).casefold()


def _ground_result(result: AIAnalysisResult, evidence_text: dict[int, str]) -> tuple[dict, float]:
    output = result.model_dump()
    total = 0
    grounded_count = 0
    for observation in output["observations"]:
        valid_excerpts = []
        for excerpt in observation["excerpts"]:
            source = evidence_text.get(excerpt["evidence_id"], "")
            if not source:
                continue
            grounded = _normalise(excerpt["quote"]) in _normalise(source)
            excerpt["grounded"] = grounded
            valid_excerpts.append(excerpt)
            total += 1
            grounded_count += int(grounded)
        observation["excerpts"] = valid_excerpts
    return output, grounded_count / total if total else 1.0


def _record_failure(
    db,
    analysis: AIAnalysis,
    reason: str,
    status: str = FAILED,
    action: str = "ai_analysis_failed",
) -> None:
    analysis.status = status
    analysis.failure_reason = reason
    analysis.completed_at = datetime.now(UTC)
    log(db, db.get(User, analysis.requested_by), action, "ai_analysis", str(analysis.id), engagement_id=analysis.engagement_id)
    db.commit()


def run_analysis(analysis_id: int) -> None:
    with SessionLocal() as db:
        analysis = db.get(AIAnalysis, analysis_id)
        if analysis is None:
            return
        analysis.status = RUNNING
        db.commit()
        try:
            db.expire_all()
            analysis = db.get(AIAnalysis, analysis_id)
            requester = db.get(User, analysis.requested_by)
            if requester is None:
                raise RuntimeError("Analysis requester is unavailable")
            get_membership(db, analysis.engagement_id, requester)
            require_ai_consent(db, analysis.engagement_id, requester)
            require_in_scope(db, analysis.engagement_id, analysis.criterion_id, requester)
            criterion = db.get(Criterion, analysis.criterion_id)
            selected_ids = list(dict.fromkeys(analysis.evidence_ids))
            evidence_rows = list(
                db.scalars(
                    select(Evidence)
                    .options(selectinload(Evidence.pages))
                    .where(
                        Evidence.id.in_(selected_ids),
                        Evidence.engagement_id == analysis.engagement_id,
                        Evidence.status == "SANITISATION_APPROVED",
                    )
                ).all()
            )
            if len(evidence_rows) != len(selected_ids):
                raise RuntimeError("Selected evidence is no longer eligible")
            evidence_text = {item.id: get_ai_ready_text(item) for item in evidence_rows}
            current_hashes = {
                str(evidence_id): hashlib.sha256(evidence_text[evidence_id].encode("utf-8")).hexdigest()
                for evidence_id in selected_ids
            }
            if current_hashes != analysis.input_hashes:
                raise RuntimeError("Selected evidence changed after analysis was queued")
            prompt_evidence = [(evidence_id, evidence_text[evidence_id]) for evidence_id in selected_ids]
            user_prompt = build_user_prompt(criterion, prompt_evidence)
            system_prompt = _system_prompt()
            _, prompt_pan_count, _, _ = scan_pan_candidates_with_diagnostics(system_prompt + "\n" + user_prompt)
            if prompt_pan_count:
                _record_failure(
                    db=db,
                    analysis=analysis,
                    reason="PAN guard",
                    action="ai_pan_guard_triggered",
                )
                log(db, db.get(User, analysis.requested_by), "ai_analysis_failed", "ai_analysis", str(analysis.id), engagement_id=analysis.engagement_id)
                db.commit()
                return
            raw_output = call_model(system_prompt, user_prompt)
            try:
                result = AIAnalysisResult.model_validate_json(raw_output)
            except (ValidationError, json.JSONDecodeError):
                db.rollback()
                analysis = db.get(AIAnalysis, analysis_id)
                _record_failure(
                    db=db,
                    analysis=analysis,
                    reason="Invalid JSON",
                    status=FAILED,
                )
                return
            output, grounded_ratio = _ground_result(result, evidence_text)
            masked_output, pan_masked_count, _, _ = scan_pan_candidates_with_diagnostics(json.dumps(output))
            analysis.output_json = json.loads(masked_output)
            analysis.grounded_ratio = grounded_ratio
            analysis.pan_masked_count = pan_masked_count
            analysis.status = COMPLETED
            analysis.completed_at = datetime.now(UTC)
            log(db, db.get(User, analysis.requested_by), "ai_analysis_completed", "ai_analysis", str(analysis.id), engagement_id=analysis.engagement_id)
            db.commit()
        except (httpx.TimeoutException, TimeoutError):
            db.rollback()
            analysis = db.get(AIAnalysis, analysis_id)
            _record_failure(
                db=db,
                analysis=analysis,
                reason="Provider timeout",
                status=TIMED_OUT,
            )
        except Exception:
            db.rollback()
            analysis = db.get(AIAnalysis, analysis_id)
            _record_failure(
                db=db,
                analysis=analysis,
                reason="Provider error",
                status=FAILED,
            )
