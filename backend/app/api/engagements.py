from datetime import UTC, datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership, require_lead, require_system_role
from app.models import Criterion, Engagement, EngagementMember, Evidence, User
from app.schemas import (
    EngagementCreate,
    EngagementOut,
    EngagementPatch,
    EvidenceOut,
    MemberAdd,
    MemberOut,
    SanitiseTextRequest,
    SanitiseTextResponse,
)
from app.services.audit import log
from app.services.evidence import save_upload
from app.services.masking import DETECTOR_VERSION, sanitize_pan_candidates

router = APIRouter(prefix="/api/engagements", tags=["engagements"])


def _engagement_out(engagement: Engagement, role: str | None) -> EngagementOut:
    return EngagementOut.model_validate({**engagement.__dict__, "my_role": role})


@router.post("", response_model=EngagementOut, status_code=status.HTTP_201_CREATED)
def create_engagement(
    payload: EngagementCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_system_role("admin", "lead_assessor")),
) -> EngagementOut:
    engagement = Engagement(
        client_name=payload.client_name,
        location=payload.location,
        purpose=payload.purpose,
        scope=payload.scope,
        start_date=payload.start_date,
        end_date=payload.end_date,
        ai_consent=payload.ai_consent,
        ai_consent_date=datetime.now(UTC) if payload.ai_consent else None,
        created_by=user.id,
    )
    db.add(engagement)
    db.flush()
    membership = EngagementMember(engagement_id=engagement.id, user_id=user.id, role="lead")
    db.add(membership)
    db.flush()
    log(db, user, "create", "engagement", str(engagement.id), engagement_id=engagement.id)
    log(
        db,
        user,
        "member_add",
        "engagement_member",
        str(membership.id),
        engagement_id=engagement.id,
        user_id=user.id,
        role="lead",
    )
    db.commit()
    db.refresh(engagement)
    return _engagement_out(engagement, "lead")


@router.get("", response_model=list[EngagementOut])
def list_engagements(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[EngagementOut]:
    if user.role == "admin":
        rows = [(engagement, None) for engagement in db.scalars(select(Engagement).order_by(Engagement.id)).all()]
    else:
        rows = list(
            db.execute(
                select(Engagement, EngagementMember.role)
                .join(EngagementMember, EngagementMember.engagement_id == Engagement.id)
                .where(EngagementMember.user_id == user.id)
                .order_by(Engagement.id)
            ).all()
        )
    return [_engagement_out(engagement, role) for engagement, role in rows]


@router.get("/{engagement_id}", response_model=EngagementOut)
def get_engagement(
    engagement_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EngagementOut:
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found")
    membership = get_membership(db, engagement_id, user)
    return _engagement_out(engagement, membership.role)


@router.patch("/{engagement_id}", response_model=EngagementOut)
def update_engagement(
    engagement_id: int,
    payload: EngagementPatch,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EngagementOut:
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found")
    require_lead(db, engagement_id, user)
    changes = payload.model_dump(exclude_unset=True)
    if "ai_consent" in changes:
        engagement.ai_consent = changes["ai_consent"]
        engagement.ai_consent_date = datetime.now(UTC) if changes["ai_consent"] else None
        changes["ai_consent_date"] = engagement.ai_consent_date.isoformat() if engagement.ai_consent_date else None
    for field, value in changes.items():
        if field != "ai_consent_date":
            setattr(engagement, field, value)
    log(db, user, "update", "engagement", str(engagement.id), engagement_id=engagement.id, fields=list(changes))
    db.commit()
    db.refresh(engagement)
    return _engagement_out(engagement, "lead")


@router.post("/{engagement_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(
    engagement_id: int,
    payload: MemberAdd,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EngagementMember:
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found")
    require_lead(db, engagement_id, user)
    member_user = db.get(User, payload.user_id)
    if member_user is None or not member_user.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    existing = db.scalar(
        select(EngagementMember).where(
            EngagementMember.engagement_id == engagement_id,
            EngagementMember.user_id == payload.user_id,
        )
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already a member")
    membership = EngagementMember(engagement_id=engagement_id, user_id=payload.user_id, role=payload.role)
    db.add(membership)
    db.flush()
    log(
        db,
        user,
        "member_add",
        "engagement_member",
        str(membership.id),
        engagement_id=engagement_id,
        user_id=payload.user_id,
        role=payload.role,
    )
    db.commit()
    db.refresh(membership)
    return membership


@router.delete("/{engagement_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    engagement_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Engagement not found")
    require_lead(db, engagement_id, user)
    membership = db.scalar(
        select(EngagementMember).where(
            EngagementMember.engagement_id == engagement_id,
            EngagementMember.user_id == user_id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found")
    if membership.role == "lead":
        lead_count = db.scalar(
            select(func.count()).select_from(EngagementMember).where(
                EngagementMember.engagement_id == engagement_id,
                EngagementMember.role == "lead",
            )
        )
        if lead_count <= 1:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot remove the last lead")
    db.delete(membership)
    log(
        db,
        user,
        "member_remove",
        "engagement_member",
        str(membership.id),
        engagement_id=engagement_id,
        user_id=user_id,
        role=membership.role,
    )
    db.commit()


@router.post("/{engagement_id}/evidence", response_model=EvidenceOut, status_code=status.HTTP_201_CREATED)
def upload_evidence(
    engagement_id: int,
    file: UploadFile = File(...),
    criterion_id: int | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Evidence:
    get_membership(db, engagement_id, user)
    if criterion_id is not None and db.get(Criterion, criterion_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Criterion not found")
    evidence = save_upload(file, file.content_type, engagement_id, user.id, criterion_id, db)
    log(
        db,
        user,
        "evidence_upload",
        "evidence",
        str(evidence.id),
        engagement_id=engagement_id,
        evidence_id=evidence.id,
        sha256=evidence.sha256,
        size_bytes=evidence.size_bytes,
        content_type=evidence.content_type,
        status=evidence.status,
        criterion_id=criterion_id,
    )
    db.commit()
    db.refresh(evidence)
    return evidence


@router.get("/{engagement_id}/evidence", response_model=list[EvidenceOut])
def list_evidence(
    engagement_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Evidence]:
    get_membership(db, engagement_id, user)
    return list(
        db.scalars(
            select(Evidence).where(Evidence.engagement_id == engagement_id).order_by(Evidence.id)
        ).all()
    )


@router.get("/{engagement_id}/evidence/{evidence_id}", response_model=EvidenceOut)
def get_evidence(
    engagement_id: int,
    evidence_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Evidence:
    get_membership(db, engagement_id, user)
    evidence = db.scalar(
        select(Evidence).where(
            Evidence.id == evidence_id,
            Evidence.engagement_id == engagement_id,
        )
    )
    if evidence is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence not found")
    return evidence


@router.post("/{engagement_id}/sanitise", response_model=SanitiseTextResponse)
def sanitise_text(
    engagement_id: int,
    payload: SanitiseTextRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, object]:
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement not found",
        )

    get_membership(db, engagement_id, user)

    sanitised_text, candidate_count, warnings = sanitize_pan_candidates(payload.text)
    success = "success"
    if candidate_count == 0:
        warnings.append("No PAN candidate matches were detected; this result is a low-confidence heuristic only.")
        success = "no_candidate"

    log(
        db,
        user,
        "pan_redact",
        "engagement",
        str(engagement_id),
        engagement_id=engagement_id,
        candidate_count=candidate_count,
        detector_version=DETECTOR_VERSION,
        status=success,
    )
    db.commit()

    return {
        "sanitised_text": sanitised_text,
        "candidate_count": candidate_count,
        "warnings": warnings,
        "detector_version": DETECTOR_VERSION,
    }
