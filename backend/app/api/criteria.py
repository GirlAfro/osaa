from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Criterion, User
from app.schemas import CriterionOut

router = APIRouter(prefix="/api/criteria", tags=["criteria"])


@router.get("", response_model=list[CriterionOut])
def list_criteria(principal: str | None = Query(None), q: str | None = Query(None), db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Criterion]:
    query = select(Criterion).order_by(Criterion.id)
    if principal:
        query = query.where(Criterion.principal == principal)
    if q:
        pattern = f"%{q}%"
        query = query.where((Criterion.requirement_id.ilike(pattern)) | (Criterion.title.ilike(pattern)))
    return list(db.scalars(query).all())
