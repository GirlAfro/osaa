from datetime import UTC, datetime
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIAnalysis, AIChatMessage, Criterion, Engagement, EngagementAssignment, EngagementMember, EngagementScope, Evidence, Finding, FindingEvidence, FindingVersion, User


def iso(value: object) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value is not None else None)


def user_ref(user: User | None) -> dict[str, object] | None:
    return None if user is None else {"id": user.id, "name": user.full_name}


def latest_version(db: Session, finding_id: int) -> FindingVersion | None:
    return db.scalar(select(FindingVersion).where(FindingVersion.finding_id == finding_id).order_by(FindingVersion.version.desc()))


def evidence_register(db: Session, finding: Finding, criterion_code: str) -> list[dict[str, object]]:
    rows = db.execute(select(Evidence).join(FindingEvidence, FindingEvidence.evidence_id == Evidence.id).where(FindingEvidence.finding_id == finding.id, Evidence.status == "SANITISATION_APPROVED").order_by(Evidence.id)).scalars().all()
    return [{"reference": f"EV-{item.id}", "id": item.id, "title": item.title, "file_name": item.title, "type": item.type, "original_sha256": item.sha256, "sanitised_sha256": None, "sanitisation_approved_by": user_ref(item.sanitisation_decider), "sanitisation_approved_at": iso(item.sanitisation_decided_at), "criteria": [criterion_code]} for item in rows]


def finding_data(db: Session, finding: Finding, criterion: Criterion) -> dict[str, object]:
    version = latest_version(db, finding.id)
    author = db.get(User, finding.created_by); approver = db.get(User, finding.reviewed_by) if finding.reviewed_by else None
    procedures = version.procedures if version and version.procedures else []
    procedures = [{"procedure_ref": item.get("procedure_ref", ""), "response": item.get("response", ""), "evidence_references": [f"EV-{value}" for value in item.get("evidence_ids", [])]} for item in procedures]
    evidence = evidence_register(db, finding, criterion.requirement_id)
    return {"criterion": {"id": criterion.id, "code": criterion.requirement_id, "text": criterion.requirement_text, "assessment_question": criterion.assessment_question}, "requirement": {"id": criterion.requirement_id, "title": criterion.title}, "result": finding.result, "narrative": finding.narrative, "procedures": procedures, "notes": version.notes if version else None, "justification": version.justification if version else None, "assessor": user_ref(author), "author": author.full_name if author else None, "approved_by": user_ref(approver), "approver": approver.full_name if approver else None, "approved_at": iso(finding.reviewed_at), "approval_date": iso(finding.reviewed_at), "version": finding.current_version, "text_source": finding.text_source, "evidence": evidence}


def build_report(db: Session, engagement_id: int, user: User) -> dict[str, object]:
    engagement = db.get(Engagement, engagement_id)
    criteria = list(db.scalars(select(Criterion).join(EngagementScope, EngagementScope.criterion_id == Criterion.id).where(EngagementScope.engagement_id == engagement_id).order_by(Criterion.requirement_id)).all())
    scope_ids = {item.id for item in criteria}
    findings = list(db.scalars(select(Finding).where(Finding.engagement_id == engagement_id, Finding.criterion_id.in_(scope_ids), Finding.status == "APPROVED")).all()) if criteria else []
    by_criterion = {item.criterion_id: item for item in findings}; data = [finding_data(db, item, next(c for c in criteria if c.id == item.criterion_id)) for item in findings]
    counts = {"criteria_in_scope": len(criteria), "approved": len(findings), "missing": len(criteria) - len(findings), "IN_PLACE": 0, "NOT_IN_PLACE": 0, "NOT_APPLICABLE": 0, "NOT_TESTED": 0}
    for item in findings: counts[item.result] = counts.get(item.result, 0) + 1
    overall = "NON_COMPLIANT" if counts["NOT_IN_PLACE"] else ("INCOMPLETE" if counts["missing"] else "COMPLIANT")
    summary: dict[str, dict[str, int | str]] = {}
    for criterion in criteria:
        principal_match = re.match(r"\d+", criterion.requirement_id); principal = principal_match.group(0) if principal_match else criterion.requirement_id.split(".", 1)[0]; row = summary.setdefault(principal, {"principal_requirement": principal, "IN_PLACE": 0, "NOT_IN_PLACE": 0, "NOT_APPLICABLE": 0, "NOT_TESTED": 0, "missing": 0})
        result = by_criterion.get(criterion.id).result if criterion.id in by_criterion else None; row["missing" if result is None else result] += 1
    members = db.execute(select(EngagementMember, User).join(User, User.id == EngagementMember.user_id).where(EngagementMember.engagement_id == engagement_id).order_by(EngagementMember.id)).all()
    assignments = {item.criterion_id: item for item in db.scalars(select(EngagementAssignment).where(EngagementAssignment.engagement_id == engagement_id)).all()}
    open_items = [{"criterion": {"id": c.id, "code": c.requirement_id, "text": c.requirement_text}, "status": current_status(db, engagement_id, c.id), "assignee": user_ref(db.get(User, assignments[c.id].assessor_user_id)) if c.id in assignments else None} for c in criteria if c.id not in by_criterion]
    evidence: dict[str, dict[str, object]] = {}
    for row in data:
        for item in row["evidence"]:
            existing = evidence.setdefault(item["reference"], item)
            existing["criteria"] = list(dict.fromkeys([*existing["criteria"], row["criterion"]["code"]]))
    ai_sources = []; chat_count = 0
    for finding in findings:
        if finding.text_source not in {"AI_SUGGESTION", "AI_SUGGESTION_EDITED"}: continue
        chat = db.get(AIChatMessage, finding.source_chat_message_id) if finding.source_chat_message_id else None; analysis = db.get(AIAnalysis, finding.source_analysis_id) if finding.source_analysis_id else None
        source = {"model": chat.model if chat else analysis.model if analysis else None, "prompt_version": chat.prompt_version if chat else analysis.prompt_version if analysis else None, "provider": analysis.provider if analysis else "chat"}
        if source not in ai_sources: ai_sources.append(source)
        chat_count += 1
    lead = next((account for member, account in members if member.role == "lead"), None)
    return {"engagement": {"id": engagement.id, "name": engagement.client_name, "client_name": engagement.client_name, "lead": lead.full_name if lead else None, "lead_user": user_ref(lead), "creator": user_ref(engagement.created_by_user), "created_by": engagement.created_by_user_id, "created_by_name": engagement.created_by_user.full_name if engagement.created_by_user else None, "creator_name": engagement.created_by_user.full_name if engagement.created_by_user else None, "team": [{"id": account.id, "name": account.full_name, "role": member.role} for member, account in members], "generated_at": datetime.now(UTC).isoformat(), "generated_by": user_ref(user), "generated_by_name": user.full_name}, "overall_result": overall, "assessment_type": "PARTIAL" if counts["NOT_TESTED"] else "FULL", "counts": counts, "summary_by_requirement": list(summary.values()), "findings": data, "approved_findings": data, "not_applicable": [{"criterion": item["criterion"], "justification": item["justification"]} for item in data if item["result"] == "NOT_APPLICABLE"], "open_requirements": open_items, "open_requirement_count": len(open_items), "evidence_register": list(evidence.values()), "ai_use": {"consent_active": bool(engagement.ai_consent), "approved_ai_finding_count": chat_count, "sources": ai_sources, "disclosure": "AI output was a suggestion; every conclusion was edited or accepted by an assessor and approved by the lead assessor.", "label": "AI-generated suggestions require assessor review"}}


def current_status(db: Session, engagement_id: int, criterion_id: int) -> str | None:
    finding = db.scalar(select(Finding).where(Finding.engagement_id == engagement_id, Finding.criterion_id == criterion_id).order_by(Finding.updated_at.desc(), Finding.id.desc()).limit(1))
    return finding.status if finding else None
