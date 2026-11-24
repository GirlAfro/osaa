from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.deps import get_membership, require_in_scope
from app.models import AIAnalysis, Evidence, Finding, FindingEvidence, FindingVersion, User
from app.services.ai import COMPLETED
from app.services.audit import log
from app.services.masking import sanitize_pan_candidates


EDITABLE_STATUSES = {"DRAFT", "RETURNED"}
ASSESSOR_ROLES = {"assessor", "lead"}


def _assessor_membership(db: Session, engagement_id: int, user: User):
    membership = get_membership(db, engagement_id, user)
    if membership.role not in ASSESSOR_ROLES:
        raise HTTPException(status_code=403, detail="Assessor or lead membership required")
    return membership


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


def _save_version(db: Session, finding: Finding, user_id: int, evidence_ids: list[int]) -> FindingVersion:
    version = FindingVersion(
        finding_id=finding.id,
        version=finding.current_version,
        result=finding.result,
        narrative=finding.narrative,
        text_source=finding.text_source,
        evidence_ids=evidence_ids,
        changed_by=user_id,
        changed_at=finding.updated_at,
    )
    db.add(version)
    return version


def create_finding(db: Session, user: User, engagement_id: int, criterion_id: int, source_analysis_id: int | None) -> Finding:
    _assessor_membership(db, engagement_id, user)
    require_in_scope(db, engagement_id, criterion_id)
    narrative = ""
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
        current_version=1,
        created_by=user.id,
        created_at=now,
        updated_at=now,
    )
    db.add(finding)
    db.flush()
    _save_version(db, finding, user.id, [])
    log(db, user, "finding_created", "finding", str(finding.id), engagement_id=engagement_id, finding_id=finding.id, pan_masked_count=pan_count)
    return finding


def edit_finding(db: Session, user: User, finding: Finding, result: str | None, narrative: str | None, evidence_ids: list[int] | None) -> Finding:
    _assessor_membership(db, finding.engagement_id, user)
    if finding.status not in EDITABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Finding cannot be edited in its current status")
    existing_ids = _current_evidence_ids(db, finding.id)
    linked_ids = existing_ids if evidence_ids is None else _evidence_ids(db, finding.engagement_id, evidence_ids)
    pan_count = 0
    if result is not None:
        finding.result = result
    if narrative is not None:
        finding.narrative, pan_count = _masked(narrative)
        if finding.text_source == "AI_SUGGESTION":
            finding.text_source = "AI_SUGGESTION_EDITED"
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
    _save_version(db, finding, user.id, linked_ids)
    log(db, user, "finding_edited", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, pan_masked_count=pan_count)
    return finding


def submit_finding(db: Session, user: User, finding: Finding) -> Finding:
    _assessor_membership(db, finding.engagement_id, user)
    if finding.status != "DRAFT":
        raise HTTPException(status_code=409, detail="Finding cannot be submitted in its current status")
    if finding.result is None or not finding.narrative.strip():
        raise HTTPException(status_code=422, detail="Result and narrative are required")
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
    _save_version(db, finding, user.id, _current_evidence_ids(db, finding.id))
    log(db, user, "finding_reopened", "finding", str(finding.id), engagement_id=finding.engagement_id, finding_id=finding.id, comment_length=len(masked_comment), pan_masked_count=pan_count)
    return finding


def _current_evidence_ids(db: Session, finding_id: int) -> list[int]:
    return list(db.scalars(select(FindingEvidence.evidence_id).where(FindingEvidence.finding_id == finding_id)).all())
