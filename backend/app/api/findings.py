from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership
from app.models import Finding, FindingEvidence, FindingVersion, User
from app.schemas import FindingCreate, FindingOut, FindingPatch, FindingReviewRequest, FindingVersionOut
from app.services.findings import _UNSET, approve_finding, create_finding, edit_finding, reopen_finding, return_finding, submit_finding

router = APIRouter(prefix="/api/engagements", tags=["findings"])


def _finding_out(db: Session, finding: Finding) -> FindingOut:
    evidence_ids = list(
        db.scalars(select(FindingEvidence.evidence_id).where(FindingEvidence.finding_id == finding.id)).all()
    )
    version = db.scalar(
        select(FindingVersion)
        .where(FindingVersion.finding_id == finding.id)
        .order_by(FindingVersion.version.desc())
    )
    return FindingOut.model_validate({
        **finding.__dict__,
        "evidence_ids": evidence_ids,
        "procedures": version.procedures if version else None,
        "notes": version.notes if version else None,
        "justification": version.justification if version else None,
    })


@router.post("/{engagement_id}/findings", response_model=FindingOut, status_code=201)
def create(
    engagement_id: int,
    payload: FindingCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    finding = create_finding(
        db, user, engagement_id, payload.criterion_id, payload.source_analysis_id,
        payload.source_chat_message_id, payload.result, payload.narrative, payload.evidence_ids,
        [procedure.model_dump() for procedure in payload.procedures] if payload.procedures is not None else None,
        payload.notes, payload.justification,
    )
    db.commit()
    db.refresh(finding)
    return _finding_out(db, finding)


@router.get("/{engagement_id}/findings", response_model=list[FindingOut])
def list_findings(
    engagement_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[FindingOut]:
    get_membership(db, engagement_id, user)
    findings = list(
        db.scalars(
            select(Finding)
            .where(Finding.engagement_id == engagement_id)
            .order_by(Finding.criterion_id, Finding.updated_at.desc(), Finding.id.desc())
        ).all()
    )
    return [_finding_out(db, finding) for finding in findings]


@router.get("/{engagement_id}/findings/{finding_id}", response_model=FindingOut)
def get(
    engagement_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    return _finding_out(db, finding)


@router.patch("/{engagement_id}/findings/{finding_id}", response_model=FindingOut)
def edit(
    engagement_id: int,
    finding_id: int,
    payload: FindingPatch,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    finding = edit_finding(
        db,
        user,
        finding,
        payload.result,
        payload.narrative,
        payload.evidence_ids,
        [procedure.model_dump() for procedure in payload.procedures] if "procedures" in payload.model_fields_set else _UNSET,
        payload.notes if "notes" in payload.model_fields_set else _UNSET,
        payload.justification if "justification" in payload.model_fields_set else _UNSET,
        source_chat_message_id=payload.source_chat_message_id,
    )
    db.commit()
    db.refresh(finding)
    return _finding_out(db, finding)


@router.post("/{engagement_id}/findings/{finding_id}/submit", response_model=FindingOut)
def submit(
    engagement_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    finding = submit_finding(db, user, finding)
    db.commit()
    db.refresh(finding)
    return _finding_out(db, finding)


@router.post("/{engagement_id}/findings/{finding_id}/approve", response_model=FindingOut)
def approve(
    engagement_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    finding = approve_finding(db, user, finding)
    db.commit()
    db.refresh(finding)
    return _finding_out(db, finding)


@router.post("/{engagement_id}/findings/{finding_id}/return", response_model=FindingOut)
def return_for_revision(
    engagement_id: int,
    finding_id: int,
    payload: FindingReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    finding = return_finding(db, user, finding, payload.comment)
    db.commit()
    db.refresh(finding)
    return _finding_out(db, finding)


@router.post("/{engagement_id}/findings/{finding_id}/reopen", response_model=FindingOut)
def reopen(
    engagement_id: int,
    finding_id: int,
    payload: FindingReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FindingOut:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    finding = reopen_finding(db, user, finding, payload.comment)
    db.commit()
    db.refresh(finding)
    return _finding_out(db, finding)


@router.get("/{engagement_id}/findings/{finding_id}/versions", response_model=list[FindingVersionOut])
def versions(
    engagement_id: int,
    finding_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[FindingVersion]:
    get_membership(db, engagement_id, user)
    finding = db.scalar(select(Finding).where(Finding.id == finding_id, Finding.engagement_id == engagement_id))
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    return list(db.scalars(select(FindingVersion).where(FindingVersion.finding_id == finding_id).order_by(FindingVersion.version)).all())
