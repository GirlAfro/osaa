import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.deps import get_membership
from app.models import Engagement, User
from app.services.audit import log
from app.services.masking import sanitize_pan_candidates
from app.services.report_data import build_report
from app.services.report_html import render_html


def require_report_lead(db: Session, engagement_id: int, user: User) -> Engagement:
    membership = get_membership(db, engagement_id, user)
    if membership.role != "lead":
        raise HTTPException(status_code=403, detail="Engagement lead role required")
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(status_code=404, detail="Engagement not found")
    return engagement


def generate_report(db: Session, engagement_id: int, user: User, format_name: str) -> dict[str, object] | str:
    require_report_lead(db, engagement_id, user)
    report = build_report(db, engagement_id, user)
    log(db, user, "report_generated", "engagement_report", str(engagement_id), engagement_id=engagement_id, format=format_name, approved_count=report["counts"]["approved"], open_count=report["counts"]["missing"])
    db.commit()
    if format_name == "html":
        return sanitize_pan_candidates(render_html(report))[0]
    masked = sanitize_pan_candidates(json.dumps(report, ensure_ascii=False))[0]
    return json.loads(masked)
