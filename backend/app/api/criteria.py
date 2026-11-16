from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Criterion, User
from app.schemas import CriterionOut

router = APIRouter(prefix="/api/criteria", tags=["criteria"])


@router.get("", response_model=list[CriterionOut])
def list_criteria(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[Criterion]:
    return list(db.scalars(select(Criterion).order_by(Criterion.id)).all())
