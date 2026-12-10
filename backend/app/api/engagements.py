from datetime import UTC, datetime
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload
from app.database import get_db
from app.deps import get_current_user, get_membership, require_in_scope, require_lead
from app.models import AIConsent, Criterion, Engagement, EngagementMember, EngagementScope, Evidence, EvidencePage, User
from app.schemas import AIConsentCreate, AIConsentOut, CriterionOut, EngagementCreate, EngagementCreateConfirmation, EngagementOut, EngagementPatch, EngagementScopeUpdate, EvidenceOut, MemberAdd, MemberDetailOut, MemberOut, MemberRolePatch, SanitisationApprovalRequest, SanitisationOut, SanitisationRejectRequest, SanitiseTextRequest, SanitiseTextResponse
from app.services.audit import log, persist_denied
from app.services.evidence import redacted_image_file, save_upload
from app.services.masking import DETECTOR_VERSION, sanitize_pan_candidates
from app.services.engagement_progress import build_progress

router = APIRouter(prefix="/api/engagements", tags=["engagements"])

def _engagement_out(item: Engagement, role: str | None) -> EngagementOut:
    return EngagementOut.model_validate({
        **item.__dict__,
        "created_by_name": item.created_by_user.full_name if item.created_by_user else None,
        "my_role": role,
    })


def _evidence_out(item: Evidence, engagement_id: int) -> EvidenceOut:
    redacted_image = redacted_image_file(item)
    redacted_image_link = (
        f"/api/engagements/{engagement_id}/evidence/{item.id}/sanitised-image"
        if redacted_image is not None
        else None
    )
    return EvidenceOut.model_validate(item).model_copy(
        update={
            "redacted_image_link": redacted_image_link,
            "collected_by_name": item.collector.full_name,
            "sanitisation_decided_by_name": item.sanitisation_decider.full_name if item.sanitisation_decider else None,
        }
    )

def _get_evidence(db: Session, engagement_id: int, evidence_id: int, user: User) -> Evidence:
    try:
        membership = get_membership(db, engagement_id, user)
    except HTTPException:
        persist_denied(user, "access_denied", "evidence", str(evidence_id), engagement_id, "not_member", db=db)
        raise
    if membership.role not in {"assessor", "lead"}:
        persist_denied(user, "access_denied", "evidence", str(evidence_id), engagement_id, "wrong_role", db=db)
        raise HTTPException(status_code=403, detail="Assessor or lead membership required")
    item = db.scalar(select(Evidence).options(selectinload(Evidence.pages).selectinload(EvidencePage.boxes), selectinload(Evidence.pages).selectinload(EvidencePage.detections)).where(Evidence.id == evidence_id, Evidence.engagement_id == engagement_id))
    if item is None: raise HTTPException(status_code=404, detail="Evidence not found")
    return item

@router.post("", response_model=EngagementOut | EngagementCreateConfirmation, status_code=201)
def create_engagement(payload: EngagementCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EngagementOut | EngagementCreateConfirmation:
    if user.role != "lead_assessor":
        raise HTTPException(status_code=403, detail="Only lead assessors can create engagements")
    values = payload.model_dump(exclude={"lead_user_id"})
    item = Engagement(
        **values,
        ai_consent_date=datetime.now(UTC) if payload.ai_consent else None,
        created_by=user.id,
        created_by_user_id=user.id,
    )
    db.add(item); db.flush()
    db.add(EngagementMember(engagement_id=item.id, user_id=user.id, role="lead")); db.flush()
    log(db, user, "create", "engagement", str(item.id), engagement_id=item.id, lead_user_id=user.id, created_by=user.id); db.commit(); db.refresh(item)
    return _engagement_out(item, "lead")

@router.get("", response_model=list[EngagementOut])
def list_engagements(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[EngagementOut]:
    rows = list(db.execute(select(Engagement, EngagementMember.role).join(EngagementMember).where(EngagementMember.user_id == user.id).order_by(Engagement.id)).all())
    return [_engagement_out(item, role) for item, role in rows]

@router.get("/{engagement_id}", response_model=EngagementOut)
def get_engagement(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EngagementOut:
    item = db.get(Engagement, engagement_id)
    if item is None: raise HTTPException(status_code=404, detail="Engagement not found")
    return _engagement_out(item, get_membership(db, engagement_id, user).role)

@router.get("/{engagement_id}/progress")
def engagement_progress(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, object]:
    if db.get(Engagement, engagement_id) is None:
        raise HTTPException(status_code=404, detail="Engagement not found")
    if db.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == user.id)) is None:
        raise HTTPException(status_code=403, detail="Engagement membership required")
    return build_progress(db, engagement_id, user)

@router.get("/{engagement_id}/members", response_model=list[MemberDetailOut])
def list_members(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[MemberDetailOut]:
    get_membership(db, engagement_id, user)
    rows = db.execute(
        select(EngagementMember, User)
        .join(User, User.id == EngagementMember.user_id)
        .where(EngagementMember.engagement_id == engagement_id)
        .order_by(EngagementMember.id)
    ).all()
    return [
        MemberDetailOut.model_validate(
            {**member.__dict__, "full_name": account.full_name, "email": account.email}
        )
        for member, account in rows
    ]

@router.patch("/{engagement_id}", response_model=EngagementOut)
def update_engagement(engagement_id: int, payload: EngagementPatch, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EngagementOut:
    item = db.get(Engagement, engagement_id)
    if item is None: raise HTTPException(status_code=404, detail="Engagement not found")
    require_lead(db, engagement_id, user); changes = payload.model_dump(exclude_unset=True)
    if "ai_consent" in changes: item.ai_consent_date = datetime.now(UTC) if changes["ai_consent"] else None
    for field, value in changes.items(): setattr(item, field, value)
    log(db, user, "update", "engagement", str(item.id), engagement_id=item.id, fields=list(changes)); db.commit(); db.refresh(item)
    return _engagement_out(item, "lead")

@router.post("/{engagement_id}/members", response_model=MemberOut, status_code=201)
def add_member(engagement_id: int, payload: MemberAdd, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EngagementMember:
    if db.get(Engagement, engagement_id) is None: raise HTTPException(status_code=404, detail="Engagement not found")
    require_lead(db, engagement_id, user)
    if db.get(User, payload.user_id) is None: raise HTTPException(status_code=404, detail="User not found")
    if db.get(User, payload.user_id).role == "admin": raise HTTPException(status_code=422, detail="Administrators cannot be engagement members")
    if db.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == payload.user_id)): raise HTTPException(status_code=409, detail="User is already a member")
    member = EngagementMember(engagement_id=engagement_id, user_id=payload.user_id, role=payload.role); db.add(member); db.flush(); log(db, user, "member_add", "engagement_member", str(member.id), engagement_id=engagement_id, user_id=payload.user_id, role=payload.role); db.commit(); db.refresh(member); return member

@router.delete("/{engagement_id}/members/{user_id}", status_code=204)
def remove_member(engagement_id: int, user_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    if db.get(Engagement, engagement_id) is None: raise HTTPException(status_code=404, detail="Engagement not found")
    require_lead(db, engagement_id, user); member = db.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == user_id))
    if member is None: raise HTTPException(status_code=404, detail="Member not found")
    if member.role == "lead" and db.scalar(select(func.count()).select_from(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.role == "lead")) <= 1: raise HTTPException(status_code=409, detail="Cannot remove the last lead")
    db.delete(member); log(db, user, "member_remove", "engagement_member", str(member.id), engagement_id=engagement_id, user_id=user_id, role=member.role); db.commit()

@router.patch("/{engagement_id}/members/{user_id}", response_model=MemberOut)
def change_member_role(engagement_id: int, user_id: int, payload: MemberRolePatch, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EngagementMember:
    if db.get(Engagement, engagement_id) is None: raise HTTPException(status_code=404, detail="Engagement not found")
    require_lead(db, engagement_id, user)
    member = db.scalar(select(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.user_id == user_id))
    if member is None: raise HTTPException(status_code=404, detail="Member not found")
    if member.role == "lead" and payload.engagement_role != "lead" and db.scalar(select(func.count()).select_from(EngagementMember).where(EngagementMember.engagement_id == engagement_id, EngagementMember.role == "lead")) <= 1:
        raise HTTPException(status_code=409, detail="Cannot demote the last lead")
    previous_role = member.role
    member.role = payload.engagement_role
    if previous_role != member.role:
        log(db, user, "member_role_change", "engagement_member", str(member.id), engagement_id=engagement_id, user_id=user_id, previous_role=previous_role, role=member.role)
    db.commit(); db.refresh(member); return member


def _scope_criteria(db: Session, engagement_id: int) -> list[Criterion]:
    rows = list(db.scalars(select(EngagementScope).where(EngagementScope.engagement_id == engagement_id).order_by(EngagementScope.id)).all())
    if not rows:
        return []
    criteria = {criterion.id: criterion for criterion in db.scalars(select(Criterion).where(Criterion.id.in_([row.criterion_id for row in rows]))).all()}
    return [criteria[row.criterion_id] for row in rows if row.criterion_id in criteria]


@router.put("/{engagement_id}/scope", response_model=list[CriterionOut])
def replace_scope(engagement_id: int, payload: EngagementScopeUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Criterion]:
    require_lead(db, engagement_id, user)
    criterion_ids = list(dict.fromkeys(payload.criterion_ids))
    criteria = {criterion.id: criterion for criterion in db.scalars(select(Criterion).where(Criterion.id.in_(criterion_ids))).all()} if criterion_ids else {}
    if len(criteria) != len(criterion_ids):
        raise HTTPException(status_code=422, detail="Unknown criterion id")
    db.execute(delete(EngagementScope).where(EngagementScope.engagement_id == engagement_id))
    db.flush()
    for criterion_id in criterion_ids:
        db.add(EngagementScope(engagement_id=engagement_id, criterion_id=criterion_id, added_by=user.id))
    log(db, user, "scope_updated", "engagement_scope", str(engagement_id), engagement_id=engagement_id, criterion_ids=criterion_ids)
    db.commit()
    return [criteria[criterion_id] for criterion_id in criterion_ids]


@router.get("/{engagement_id}/scope", response_model=list[CriterionOut])
def read_scope(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Criterion]:
    get_membership(db, engagement_id, user)
    return _scope_criteria(db, engagement_id)


@router.post("/{engagement_id}/ai-consent", response_model=AIConsentOut, status_code=201)
def record_ai_consent(engagement_id: int, payload: AIConsentCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> AIConsent:
    require_lead(db, engagement_id, user)
    record = AIConsent(**payload.model_dump(), engagement_id=engagement_id, recorded_by=user.id)
    db.add(record); db.flush()
    log(db, user, "ai_consent_withdrawn" if record.withdrawn else "ai_consent_recorded", "ai_consent", str(record.id), engagement_id=engagement_id)
    db.commit(); db.refresh(record)
    return record


@router.get("/{engagement_id}/ai-consent", response_model=list[AIConsentOut])
def read_ai_consent(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[AIConsent]:
    get_membership(db, engagement_id, user)
    return list(db.scalars(select(AIConsent).where(AIConsent.engagement_id == engagement_id).order_by(AIConsent.id.desc())).all())

@router.post("/{engagement_id}/evidence", response_model=EvidenceOut, status_code=201)
def upload_evidence(engagement_id: int, file: UploadFile = File(...), criterion_id: int | None = Form(default=None), db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Evidence:
    get_membership(db, engagement_id, user)
    if criterion_id is not None:
        if db.get(Criterion, criterion_id) is None: raise HTTPException(status_code=422, detail="Unknown criterion id")
        require_in_scope(db, engagement_id, criterion_id)
    item = save_upload(file, file.content_type, engagement_id, user.id, criterion_id, db); log(db, user, "sanitisation_result_produced", "evidence", str(item.id), engagement_id=engagement_id, evidence_id=item.id, status=item.status, manual_check_required=item.manual_check_required); log(db, user, "evidence_upload", "evidence", str(item.id), engagement_id=engagement_id, evidence_id=item.id, file_name=item.title, sha256=item.sha256, size_bytes=item.size_bytes, content_type=item.content_type, status=item.status, criterion_id=criterion_id); db.commit(); db.refresh(item); return _evidence_out(item, engagement_id)

@router.get("/{engagement_id}/evidence", response_model=list[EvidenceOut])
def list_evidence(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[EvidenceOut]:
    get_membership(db, engagement_id, user)
    items = list(db.scalars(select(Evidence).options(selectinload(Evidence.pages).selectinload(EvidencePage.boxes)).where(Evidence.engagement_id == engagement_id).order_by(Evidence.id)).all())
    return [_evidence_out(item, engagement_id) for item in items]

@router.get("/{engagement_id}/evidence/{evidence_id}", response_model=EvidenceOut)
def get_evidence(engagement_id: int, evidence_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> EvidenceOut: return _evidence_out(_get_evidence(db, engagement_id, evidence_id, user), engagement_id)

def _sanitisation_result(item: Evidence, engagement_id: int) -> dict[str, object]:
    redacted_image = redacted_image_file(item)
    return {"evidence_id": item.id, "status": item.status, "sanitised_text": "\n".join(page.text for page in item.pages), "detection_counts": {page.page_number: sum(d.count for d in page.detections) for page in item.pages}, "manual_check_required": item.manual_check_required, "redacted_image_link": f"/api/engagements/{engagement_id}/evidence/{item.id}/sanitised-image" if redacted_image is not None else None, "collected_by": item.collected_by, "collected_by_name": item.collector.full_name, "sanitisation_decided_by": item.sanitisation_decided_by, "sanitisation_decided_by_name": item.sanitisation_decider.full_name if item.sanitisation_decider else None, "sanitisation_decided_at": item.sanitisation_decided_at, "sanitisation_comment": item.sanitisation_comment}

@router.get("/{engagement_id}/evidence/{evidence_id}/sanitisation", response_model=SanitisationOut)
def sanitisation(engagement_id: int, evidence_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, object]: return _sanitisation_result(_get_evidence(db, engagement_id, evidence_id, user), engagement_id)

@router.post("/{engagement_id}/evidence/{evidence_id}/sanitisation/approve", response_model=SanitisationOut)
def approve_sanitisation(engagement_id: int, evidence_id: int, payload: SanitisationApprovalRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, object]:
    if user.role == "admin":
        persist_denied(user, "access_denied", "evidence", str(evidence_id), engagement_id, "admin_forbidden", db=db)
        raise HTTPException(status_code=403, detail="Administrators cannot decide sanitisation")
    item = _get_evidence(db, engagement_id, evidence_id, user)
    if item.collected_by != user.id:
        persist_denied(user, "access_denied", "evidence", str(item.id), engagement_id, "not_uploader", db=db)
        raise HTTPException(status_code=403, detail="Only the evidence uploader can decide sanitisation")
    if item.manual_check_required and not payload.manual_check_confirmed: raise HTTPException(status_code=400, detail="manual_check_confirmed is required")
    if item.status != "SANITISATION_PENDING": raise HTTPException(status_code=409, detail="Evidence is not pending sanitisation")
    item.status = "SANITISATION_APPROVED"; item.sanitisation_decided_by = user.id; item.sanitisation_decided_at = datetime.now(UTC); item.sanitisation_comment = None; result = _sanitisation_result(item, engagement_id); log(db, user, "sanitisation_approve", "evidence", str(item.id), engagement_id=engagement_id, detection_counts=result["detection_counts"], manual_check_confirmed=payload.manual_check_confirmed); db.commit(); return result

@router.post("/{engagement_id}/evidence/{evidence_id}/sanitisation/reject", response_model=SanitisationOut)
def reject_sanitisation(engagement_id: int, evidence_id: int, payload: SanitisationRejectRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, object]:
    if user.role == "admin":
        persist_denied(user, "access_denied", "evidence", str(evidence_id), engagement_id, "admin_forbidden", db=db)
        raise HTTPException(status_code=403, detail="Administrators cannot decide sanitisation")
    item = _get_evidence(db, engagement_id, evidence_id, user)
    if item.collected_by != user.id:
        persist_denied(user, "access_denied", "evidence", str(item.id), engagement_id, "not_uploader", db=db)
        raise HTTPException(status_code=403, detail="Only the evidence uploader can decide sanitisation")
    if item.status != "SANITISATION_PENDING": raise HTTPException(status_code=409, detail="Evidence is not pending sanitisation")
    item.status = "SANITISATION_REJECTED"; item.sanitisation_decided_by = user.id; item.sanitisation_decided_at = datetime.now(UTC); item.sanitisation_comment = payload.comment; result = _sanitisation_result(item, engagement_id); log(db, user, "sanitisation_reject", "evidence", str(item.id), engagement_id=engagement_id, detection_counts=result["detection_counts"], reason_code="reviewer_rejected", reason_length=len(payload.comment)); db.commit(); return result

@router.get("/{engagement_id}/evidence/{evidence_id}/sanitised-image")
def redacted_image(engagement_id: int, evidence_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> FileResponse:
    item = _get_evidence(db, engagement_id, evidence_id, user)
    redacted_image = redacted_image_file(item)
    if redacted_image is None: raise HTTPException(status_code=404, detail="Redacted image not available")
    return FileResponse(redacted_image, media_type="image/png", filename="redacted.png")

@router.get("/{engagement_id}/evidence/{evidence_id}/original")
def original_evidence(engagement_id: int, evidence_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> FileResponse:
    try:
        require_lead(db, engagement_id, user)
    except HTTPException:
        persist_denied(user, "access_denied", "evidence", str(evidence_id), engagement_id, "lead_required", db=db)
        raise
    item = db.scalar(select(Evidence).where(Evidence.id == evidence_id, Evidence.engagement_id == engagement_id))
    if item is None: raise HTTPException(status_code=404, detail="Evidence not found")
    if not item.storage_path: raise HTTPException(status_code=404, detail="Original evidence not available")
    original = Path(item.storage_path)
    if not original.is_file(): raise HTTPException(status_code=404, detail="Original evidence not available")
    log(db, user, "original_viewed", "evidence", str(item.id), engagement_id=engagement_id)
    db.commit()
    return FileResponse(original, media_type=item.content_type or "application/octet-stream", filename=item.title)

@router.delete("/{engagement_id}/evidence/{evidence_id}/original", status_code=204)
def delete_original_evidence(engagement_id: int, evidence_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    try:
        require_lead(db, engagement_id, user)
    except HTTPException:
        persist_denied(user, "access_denied", "evidence", str(evidence_id), engagement_id, "lead_required", db=db)
        raise
    item = db.scalar(select(Evidence).where(Evidence.id == evidence_id, Evidence.engagement_id == engagement_id))
    if item is None: raise HTTPException(status_code=404, detail="Evidence not found")
    if item.status != "SANITISATION_APPROVED": raise HTTPException(status_code=409, detail="Original evidence can only be deleted after sanitisation approval")
    if item.storage_path:
        original = Path(item.storage_path)
        if original.exists(): original.unlink()
        item.storage_path = None
    log(db, user, "original_deleted", "evidence", str(item.id), engagement_id=engagement_id, sha256=item.sha256)
    db.commit()

@router.post("/{engagement_id}/sanitise", response_model=SanitiseTextResponse)
def sanitise_text(engagement_id: int, payload: SanitiseTextRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, object]:
    get_membership(db, engagement_id, user); sanitised_text, candidate_count, warnings = sanitize_pan_candidates(payload.text); log(db, user, "pan_redact", "engagement", str(engagement_id), engagement_id=engagement_id, candidate_count=candidate_count, detector_version=DETECTOR_VERSION, status="success" if candidate_count else "no_candidate"); db.commit(); return {"sanitised_text": sanitised_text, "candidate_count": candidate_count, "warnings": warnings, "detector_version": DETECTOR_VERSION}
