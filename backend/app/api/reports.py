from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import User
from app.services.report import generate_report
from app.services.audit import log

router = APIRouter(prefix="/api/engagements", tags=["reports"])


@router.get("/{engagement_id}/report")
def report_json(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, object]:
    return generate_report(db, engagement_id, user, "json")


@router.get("/{engagement_id}/report.html", response_class=Response)
def report_html(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    html = generate_report(db, engagement_id, user, "html")
    log(db, user, "report_exported", "engagement_report", str(engagement_id), engagement_id=engagement_id, format="html")
    db.commit()
    return Response(content=html, media_type="text/html")
