from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership, require_lead
from app.models import Criterion, EngagementAssignment, EngagementMember, EngagementScope, Finding, User
from app.schemas import AssignmentCreate, AssignmentOut, MyWorkpaperOut
from app.services.audit import log
from app.services.findings import select_current_finding

router = APIRouter(prefix="/api/engagements", tags=["assignments"])


@router.put("/{engagement_id}/assignments", response_model=list[AssignmentOut])
def replace_assignments(
    engagement_id: int,
    payload: list[AssignmentCreate],
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AssignmentOut]:
    require_lead(db, engagement_id, user)
    criterion_ids = [item.criterion_id for item in payload]
    if len(criterion_ids) != len(set(criterion_ids)):
        raise HTTPException(status_code=422, detail="A criterion can only be assigned once")
    scoped_ids = set(db.scalars(select(EngagementScope.criterion_id).where(EngagementScope.engagement_id == engagement_id)).all())
    if any(criterion_id not in scoped_ids for criterion_id in criterion_ids):
        raise HTTPException(status_code=422, detail="Every assignment criterion must be in the engagement scope")
    for item in payload:
        member = db.scalar(
            select(EngagementMember)
            .join(User, User.id == EngagementMember.user_id)
            .where(
                EngagementMember.engagement_id == engagement_id,
                EngagementMember.user_id == item.assessor_user_id,
                User.is_active.is_(True),
            )
        )
        if member is None:
            raise HTTPException(status_code=422, detail="Every assigned assessor must be an active engagement member")
    db.execute(delete(EngagementAssignment).where(EngagementAssignment.engagement_id == engagement_id))
    for item in payload:
        db.add(EngagementAssignment(engagement_id=engagement_id, assigned_by=user.id, **item.model_dump()))
    log(db, user, "assignments_replaced", "engagement", str(engagement_id), engagement_id=engagement_id, criterion_count=len(payload))
    log(db, user, "assignments_changed", "engagement", str(engagement_id), engagement_id=engagement_id, criterion_count=len(payload))
    db.commit()
    return list_assignments(engagement_id, db, user)


@router.get("/{engagement_id}/assignments", response_model=list[AssignmentOut])
def list_assignments(
    engagement_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AssignmentOut]:
    get_membership(db, engagement_id, user)
    rows = db.execute(
        select(EngagementAssignment, Criterion, User)
        .join(EngagementScope, (EngagementScope.engagement_id == EngagementAssignment.engagement_id)
              & (EngagementScope.criterion_id == EngagementAssignment.criterion_id))
        .join(Criterion, Criterion.id == EngagementAssignment.criterion_id)
        .join(User, User.id == EngagementAssignment.assessor_user_id)
        .where(EngagementAssignment.engagement_id == engagement_id)
        .order_by(EngagementAssignment.criterion_id)
    ).all()
    return [AssignmentOut.model_validate({"criterion_id": assignment.criterion_id, "requirement_id": criterion.requirement_id, "title": criterion.title, "assessor_user_id": assignment.assessor_user_id, "assessor_name": assessor.full_name}) for assignment, criterion, assessor in rows]


@router.get("/{engagement_id}/my-workpapers", response_model=list[MyWorkpaperOut])
def my_workpapers(
    engagement_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[MyWorkpaperOut]:
    get_membership(db, engagement_id, user)
    rows = db.execute(
        select(EngagementAssignment, Criterion)
        .join(EngagementScope, (EngagementScope.engagement_id == EngagementAssignment.engagement_id)
              & (EngagementScope.criterion_id == EngagementAssignment.criterion_id))
        .join(Criterion, Criterion.id == EngagementAssignment.criterion_id)
        .where(EngagementAssignment.engagement_id == engagement_id, EngagementAssignment.assessor_user_id == user.id)
        .order_by(EngagementAssignment.criterion_id)
    ).all()
    result = []
    for assignment, criterion in rows:
        findings = list(
            db.scalars(
                select(Finding).where(
                    Finding.engagement_id == engagement_id,
                    Finding.criterion_id == criterion.id,
                )
            ).all()
        )
        editable = [item for item in findings if item.status in {"DRAFT", "RETURNED"}]
        finding = select_current_finding(editable) or select_current_finding(findings)
        result.append(MyWorkpaperOut.model_validate({"criterion_id": criterion.id, "requirement_id": criterion.requirement_id, "title": criterion.title, "assessor_user_id": user.id, "status": finding.status if finding else "NOT_STARTED"}))
    return result
