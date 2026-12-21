import json
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.deps import get_membership, require_in_scope
from app.models import AIAnalysis, AIChatMessage, EngagementAssignment, Evidence, Finding, FindingEvidence, FindingVersion, User
from app.schemas import DraftWorkpaperOut
from app.services.ai import COMPLETED
from app.services.audit import log
from app.services.masking import sanitize_pan_candidates


EDITABLE_STATUSES = {"DRAFT", "RETURNED"}
ASSESSOR_ROLES = {"assessor", "lead"}
FINDING_STATUS_PRIORITY = {"DRAFT": 1, "RETURNED": 2, "SUBMITTED": 3, "APPROVED": 4}


def select_current_finding(findings: list[Finding]) -> Finding | None:
    return max(
        findings,
        key=lambda item: (
            FINDING_STATUS_PRIORITY.get(item.status, 0),
            item.updated_at,
            item.id,
        ),
        default=None,
    )


def _assessor_membership(db: Session, engagement_id: int, user: User):
    membership = get_membership(db, engagement_id, user)
    if membership.role not in ASSESSOR_ROLES:
        raise HTTPException(status_code=403, detail="Assessor or lead membership required")
    return membership


def _check_assignment(db: Session, engagement_id: int, criterion_id: int, user: User, membership) -> None:
    assignment = db.scalar(
        select(EngagementAssignment).where(
            EngagementAssignment.engagement_id == engagement_id,
            EngagementAssignment.criterion_id == criterion_id,
        )
    )
    if assignment is not None and membership.role != "lead" and assignment.assessor_user_id != user.id:
        raise HTTPException(status_code=403, detail="Finding is assigned to another assessor")


def _masked(text: str) -> tuple[str, int]:
    masked, count, _ = sanitize_pan_candidates(text)
    return masked, count


def _evidence_ids(db: Session, engagement_id: int, evidence_ids: list[int]) -> list[int]:
    unique_ids = list(dict.fromkeys(evidence_ids))
    if not unique_ids:
        return []
    rows = list(
        db.scalars(
            select(Evidence).where(
                Evidence.id.in_(unique_ids),
                Evidence.engagement_id == engagement_id,
            )
        ).all()
    )
    if len(rows) != len(unique_ids) or any(item.status != "SANITISATION_APPROVED" for item in rows):
        raise HTTPException(status_code=409, detail="Evidence must belong to the engagement and be approved")
    return unique_ids


def _procedure_evidence_ids(db: Session, engagement_id: int, procedures: list[dict]) -> None:
    evidence_ids = [evidence_id for procedure in procedures for evidence_id in procedure.get("evidence_ids", [])]
    if not evidence_ids:
        return
    unique_ids = list(dict.fromkeys(evidence_ids))
    rows = list(db.scalars(select(Evidence).where(Evidence.id.in_(unique_ids), Evidence.engagement_id == engagement_id)).all())
    if len(rows) != len(unique_ids) or any(item.status != "SANITISATION_APPROVED" for item in rows):
        raise HTTPException(status_code=422, detail="Procedure evidence must belong to the engagement and be approved")


def _save_version(
    db: Session,
    finding: Finding,
    user_id: int,
    evidence_ids: list[int],
    procedures: list[dict] | None = None,
    notes: str | None = None,
    justification: str | None = None,
) -> FindingVersion:
    version = FindingVersion(
        finding_id=finding.id,
        version=finding.current_version,
        result=finding.result,
        narrative=finding.narrative,
        text_source=finding.text_source,
        evidence_ids=evidence_ids,
        procedures=procedures,
        notes=notes,
        justification=justification,
        changed_by=user_id,
        changed_at=finding.updated_at,
    )
    db.add(version)
    return version


def _chat_draft(db: Session, user: User, engagement_id: int, criterion_id: int, message_id: int | None) -> tuple[AIChatMessage | None, DraftWorkpaperOut | None]:
    if message_id is None:
        return None, None
    message = db.get(AIChatMessage, message_id)
    if message is None or message.engagement_id != engagement_id:
        raise HTTPException(status_code=422, detail="Chat draft does not belong to this engagement")
    if message.user_id != user.id:
        raise HTTPException(status_code=403, detail="Chat draft belongs to another user")
    if message.role != "assistant" or message.mode != "draft_workpaper" or message.status != "OK":
        raise HTTPException(status_code=422, detail="Chat message is not a successful workpaper draft")
    if message.criterion_id != criterion_id:
        raise HTTPException(status_code=422, detail="Chat draft does not match this criterion")
    try:
        return message, DraftWorkpaperOut.model_validate_json(message.content)
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="Chat draft JSON is invalid")


def _draft_matches(draft: DraftWorkpaperOut, result: str | None, procedures: list[dict] | None, justification: str | None) -> bool:
    submitted = procedures or []
    stored = [procedure.model_dump() for procedure in draft.procedures]
    def clean(items: list[dict]) -> list[dict]:
        return [{"procedure_ref": str(item["procedure_ref"]).strip(), "response": str(item["response"]).strip(), "evidence_ids": item["evidence_ids"]} for item in items]
    return result == draft.suggested_result and clean(submitted) == clean(stored) and (justification or "").strip() == draft.justification.strip()


def create_finding(
    db: Session, user: User, engagement_id: int, criterion_id: int, source_analysis_id: int | None,
    source_chat_message_id: int | None = None, result: str | None = None, narrative: str | None = None,
    evidence_ids: list[int] | None = None, procedures: list[dict] | None = None,
    notes: str | None = None, justification: str | None = None,
) -> Finding:
    if source_analysis_id is not None and source_chat_message_id is not None:
        raise HTTPException(status_code=422, detail="Only one AI source may be provided")
    membership = _assessor_membership(db, engagement_id, user)
    _check_assignment(db, engagement_id, criterion_id, user, membership)
    require_in_scope(db, engagement_id, criterion_id)
    chat_message, chat_draft = _chat_draft(db, user, engagement_id, criterion_id, source_chat_message_id)
    if db.scalar(
        select(Finding.id).where(
            Finding.engagement_id == engagement_id,
            Finding.criterion_id == criterion_id,
        )
    ) is not None:
        raise HTTPException(status_code=409, detail="A workpaper already exists for this criterion")
    if chat_draft is not None:
        result = result or chat_draft.suggested_result
        procedures = procedures if procedures is not None else [procedure.model_dump() for procedure in chat_draft.procedures]
        justification = justification if justification is not None else chat_draft.justification
        narrative = narrative if narrative is not None else chat_draft.narrative
    narrative = narrative or ""
    text_source = "MANUAL"
    if source_analysis_id is not None:
        analysis = db.get(AIAnalysis, source_analysis_id)
        if (
            analysis is None
            or analysis.status != COMPLETED
            or analysis.engagement_id != engagement_id
            or analysis.criterion_id != criterion_id
        ):
            raise HTTPException(status_code=409, detail="Completed analysis does not match this finding")
        output = analysis.output_json or {}
        narrative = str(output.get("summary") or output.get("rationale") or "")
        text_source = "AI_SUGGESTION"
    if result == "NOT_APPLICABLE" and not str(justification or "").strip():
        raise HTTPException(status_code=422, detail="Justification is required for NOT_APPLICABLE findings")
    procedure_evidence_ids = [evidence_id for procedure in procedures or [] for evidence_id in procedure.get("evidence_ids", [])]
    linked_ids = _evidence_ids(db, engagement_id, evidence_ids if evidence_ids is not None else procedure_evidence_ids)
    if procedures is not None:
        _procedure_evidence_ids(db, engagement_id, procedures)
    if chat_draft is not None:
        text_source = "AI_SUGGESTION" if (
            _draft_matches(chat_draft, result, procedures, justification)
            and narrative.strip() == chat_draft.narrative.strip()
        ) else "AI_SUGGESTION_EDITED"
    narrative, pan_count = _masked(narrative)
    now = datetime.now(UTC)
    finding = Finding(
        engagement_id=engagement_id,
        criterion_id=criterion_id,
        result=None,
        narrative=narrative,
        status="DRAFT",
        text_source=text_source,
        source_analysis_id=source_analysis_id,
        source_chat_message_id=chat_message.id if chat_message else None,
        current_version=1,
        created_by=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(finding)
    db.flush()
    finding.result = result
    _save_version(db, finding, user.id, linked_ids, procedures, notes, justification)
    details = {"engagement_id": engagement_id, "finding_id": finding.id, "pan_masked_count": pan_count}
    if chat_message is not None:
        details["source_chat_message_id"] = chat_message.id
    log(db, user, "finding_created", "finding", str(finding.id), **details)
    log(db, user, "workpaper_created", "finding", str(finding.id), **details)
    return finding


_UNSET = object()


def _latest_version(db: Session, finding_id: int) -> FindingVersion | None:
    return db.scalar(
        select(FindingVersion)
        .where(FindingVersion.finding_id == finding_id)
        .order_by(FindingVersion.version.desc())
    )


def edit_finding(
    db: Session,
    user: User,
    finding: Finding,
    result: str | None,
    narrative: str | None,
    evidence_ids: list[int] | None,
    procedures: object = _UNSET,
    notes: object = _UNSET,
    justification: object = _UNSET,
    source_chat_message_id: int | None = None,
) -> Finding:
    membership = _assessor_membership(db, finding.engagement_id, user)
    _check_assignment(db, finding.engagement_id, finding.criterion_id, user, membership)
    if finding.status not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Finding cannot be edited in its current status")
    _, draft = _chat_draft(db, user, finding.engagement_id, finding.criterion_id, source_chat_message_id)
    if draft is not None:
        require_in_scope(db, finding.engagement_id, finding.criterion_id)
    current_version = _latest_version(db, finding.id)
    current_procedures = current_version.procedures if current_version else None
    current_notes = current_version.notes if current_version else None
    current_justification = current_version.justification if current_version else None
    next_procedures = current_procedures if procedures is _UNSET else procedures
    next_notes = current_notes if notes is _UNSET else notes
    next_justification = current_justification if justification is _UNSET else justification
    if next_procedures is not None:
        _procedure_evidence_ids(db, finding.engagement_id, next_procedures)
    next_result = finding.result if result is None else result
    if next_result == "NOT_APPLICABLE" and not str(next_justification or "").strip():
        raise HTTPException(status_code=422, detail="Justification is required for NOT_APPLICABLE findings")
    existing_ids = _current_evidence_ids(db, finding.id)
    linked_ids = existing_ids if evidence_ids is None else _evidence_ids(db, finding.engagement_id, evidence_ids)
    changed = (
        (narrative is not None and narrative != finding.narrative)
        or (result is not None and result != finding.result)
        or (evidence_ids is not None and linked_ids != existing_ids)
        or (procedures is not _UNSET and next_procedures != current_procedures)
        or (notes is not _UNSET and next_notes != current_notes)
        or (justification is not _UNSET and next_justification != current_justification)
    )
    pan_count = 0
    if result is not None:
        finding.result = result
    if narrative is not None:
        finding.narrative, pan_count = _masked(narrative)
        if finding.text_source == "AI_SUGGESTION" and changed:
            finding.text_source = "AI_SUGGESTION_EDITED"
    elif finding.text_source == "AI_SUGGESTION" and changed:
        finding.text_source = "AI_SUGGESTION_EDITED"
    if draft is not None:
        # FR-30: replace the current source, retaining previous references in the audit trail.
        log(db, user, "workpaper_draft_applied", "finding", str(finding.id),
            engagement_id=finding.engagement_id, finding_id=finding.id,
            version=finding.current_version + 1, source_chat_message_id=source_chat_message_id,
            previous_analysis_id=finding.source_analysis_id,
            previous_chat_message_id=finding.source_chat_message_id)
        finding.source_analysis_id = None
        finding.source_chat_message_id = source_chat_message_id
        unchanged = (
            _draft_matches(draft, next_result, next_procedures, next_justification)
            and finding.narrative.strip() == draft.narrative.strip()
        )
        finding.text_source = "AI_SUGGESTION" if unchanged else "AI_SUGGESTION_EDITED"
    if finding.status == "RETURNED":
        finding.status = "DRAFT"
    finding.current_version += 1
    finding.updated_at = datetime.now(UTC)
    for evidence_id in existing_ids:
        if evidence_id not in linked_ids:
            db.execute(FindingEvidence.__table__.delete().where(FindingEvidence.finding_id == finding.id, FindingEvidence.evidence_id == evidence_id))
    for evidence_id in linked_ids:
        if evidence_id not in existing_ids:
            db.add(FindingEvidence(finding_id=finding.id, evidence_id=evidence_id))
    _save_version(db, finding, user.id, linked_ids, next_procedures, next_notes, next_justification)
    log(db, user, "finding_edited", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, pan_masked_count=pan_count)
    log(db, user, "workpaper_saved", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, pan_masked_count=pan_count)
    return finding


def submit_finding(db: Session, user: User, finding: Finding) -> Finding:
    _assessor_membership(db, finding.engagement_id, user)
    if finding.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Finding cannot be submitted in its current status")
    if finding.result is None or not finding.narrative.strip():
        raise HTTPException(status_code=422, detail="Result and narrative are required")
    current_version = _latest_version(db, finding.id)
    if finding.result == "NOT_APPLICABLE" and (
        current_version is None or not str(current_version.justification or "").strip()
    ):
        raise HTTPException(status_code=422, detail="Justification is required for NOT_APPLICABLE findings")
    if finding.result != "NOT_TESTED" and not _current_evidence_ids(db, finding.id):
        raise HTTPException(status_code=422, detail="At least one approved evidence item is required")
    finding.status = "SUBMITTED"
    finding.submitted_by = user.id
    finding.submitted_at = datetime.now(UTC)
    finding.updated_at = finding.submitted_at
    log(db, user, "finding_submitted", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id)
    return finding


def _review_membership(db: Session, user: User, finding: Finding):
    membership = get_membership(db, finding.engagement_id, user)
    if membership.role != "lead":
        raise HTTPException(status_code=403, detail="Engagement lead role required")
    return membership


def _review_comment(comment: str) -> tuple[str, int]:
    if not comment.strip():
        raise HTTPException(status_code=422, detail="Review comment is required")
    return _masked(comment)


def approve_finding(db: Session, user: User, finding: Finding) -> Finding:
    _review_membership(db, user, finding)
    if finding.status != "SUBMITTED":
        raise HTTPException(status_code=409, detail="Only submitted findings can be approved")
    authored = db.scalar(
        select(exists().where(FindingVersion.finding_id == finding.id, FindingVersion.changed_by == user.id))
    )
    if finding.created_by == user.id or authored:
        raise HTTPException(status_code=403, detail="Finding author cannot approve the finding")
    finding.status = "APPROVED"
    finding.reviewed_by = user.id
    finding.reviewed_at = datetime.now(UTC)
    finding.updated_at = finding.reviewed_at
    log(db, user, "finding_approved", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, comment_length=0)
    return finding


def return_finding(db: Session, user: User, finding: Finding, comment: str) -> Finding:
    _review_membership(db, user, finding)
    if finding.status != "SUBMITTED":
        raise HTTPException(status_code=409, detail="Only submitted findings can be returned")
    masked_comment, pan_count = _review_comment(comment)
    finding.status = "RETURNED"
    finding.review_comment = masked_comment
    finding.reviewed_by = user.id
    finding.reviewed_at = datetime.now(UTC)
    finding.updated_at = finding.reviewed_at
    log(db, user, "finding_returned", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, comment_length=len(masked_comment), pan_masked_count=pan_count)
    return finding


def reopen_finding(db: Session, user: User, finding: Finding, comment: str) -> Finding:
    _review_membership(db, user, finding)
    if finding.status != "APPROVED":
        raise HTTPException(status_code=409, detail="Only approved findings can be reopened")
    masked_comment, pan_count = _review_comment(comment)
    finding.status = "DRAFT"
    finding.review_comment = masked_comment
    finding.reviewed_by = user.id
    finding.reviewed_at = datetime.now(UTC)
    finding.current_version += 1
    finding.updated_at = finding.reviewed_at
    current_version = _latest_version(db, finding.id)
    _save_version(
        db,
        finding,
        user.id,
        _current_evidence_ids(db, finding.id),
        current_version.procedures if current_version else None,
        current_version.notes if current_version else None,
        current_version.justification if current_version else None,
    )
    log(db, user, "finding_reopened", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, comment_length=len(masked_comment), pan_masked_count=pan_count)
    return finding


def _current_evidence_ids(db: Session, finding_id: int) -> list[int]:
    return list(db.scalars(select(FindingEvidence.evidence_id).where(FindingEvidence.finding_id == finding_id)).all())
