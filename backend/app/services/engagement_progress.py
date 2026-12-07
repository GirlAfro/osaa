from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AIConsent, Engagement, Evidence, EngagementAssignment, EngagementMember, EngagementScope, Finding, User
from app.services.report_data import build_report


def build_progress(db: Session, engagement_id: int, user: User) -> dict[str, object]:
    scope_ids = set(db.scalars(select(EngagementScope.criterion_id).where(EngagementScope.engagement_id == engagement_id)).all())
    assignments = set(db.scalars(select(EngagementAssignment.criterion_id).where(EngagementAssignment.engagement_id == engagement_id)).all())
    assessor_count = db.scalar(select(func.count()).select_from(EngagementMember).join(User).where(EngagementMember.engagement_id == engagement_id, EngagementMember.role == "assessor", User.is_active.is_(True))) or 0
    engagement = db.get(Engagement, engagement_id)
    consent = db.scalar(select(AIConsent).where(AIConsent.engagement_id == engagement_id).order_by(AIConsent.id.desc()).limit(1))
    approved_evidence = db.scalar(select(func.count()).select_from(Evidence).where(Evidence.engagement_id == engagement_id, Evidence.status == "SANITISATION_APPROVED")) or 0
    rows = db.scalars(select(Finding).where(Finding.engagement_id == engagement_id, Finding.criterion_id.in_(scope_ids)).order_by(Finding.updated_at.desc(), Finding.id.desc())).all() if scope_ids else []
    latest = {row.criterion_id: row for row in rows}
    submitted = sum(latest.get(criterion_id) is not None and latest[criterion_id].status in {"SUBMITTED", "APPROVED"} for criterion_id in scope_ids)
    waiting = sum(latest.get(criterion_id) is not None and latest[criterion_id].status == "SUBMITTED" for criterion_id in scope_ids)
    report = build_report(db, engagement_id, user)
    open_count = int(report["open_requirement_count"])
    consent_done = bool(engagement and engagement.ai_consent) or bool(consent and not consent.withdrawn)
    done = [True, consent_done, bool(scope_ids), bool(assessor_count and assignments >= scope_ids), bool(approved_evidence), submitted == len(scope_ids), waiting == 0, open_count == 0]
    details = ["Engagement created", "Recorded" if done[1] else "Not recorded", f"{len(scope_ids)} in scope", f"{len(assignments & scope_ids)} of {len(scope_ids)} assigned", str(approved_evidence), f"{submitted} of {len(scope_ids)} submitted or approved", f"{waiting} waiting", "Complete" if not open_count else f"{open_count} open"]
    keys = ["created", "consent", "scope", "team", "evidence", "workpapers", "review", "report"]
    current = next((index for index, value in enumerate(done) if not value), len(done) - 1)
    steps = [{"key": key, "state": "done" if done[index] else "current" if index == current else "upcoming", "detail": details[index]} for index, key in enumerate(keys)]
    return {"steps": steps, "current_step": keys[current]}
