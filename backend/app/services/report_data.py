from datetime import UTC, datetime
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import latest_ai_consent
from app.models import (
    AIAnalysis,
    AIChatMessage,
    Criterion,
    Engagement,
    EngagementAssignment,
    EngagementMember,
    EngagementScope,
    Evidence,
    Finding,
    FindingEvidence,
    FindingVersion,
    User,
)


def natural_key(value: str) -> tuple[tuple[int, int | str], ...]:
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.casefold())
        for part in re.findall(r"\d+|[A-Za-z]+", value)
    )


def iso(value: object) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value is not None else None)


def user_ref(user: User | None) -> dict[str, object] | None:
    return None if user is None else {"id": user.id, "name": user.full_name}


def latest_version(db: Session, finding_id: int) -> FindingVersion | None:
    return db.scalar(
        select(FindingVersion)
        .where(FindingVersion.finding_id == finding_id)
        .order_by(FindingVersion.version.desc(), FindingVersion.id.desc())
    )


def version_evidence_ids(db: Session, finding_id: int, version: FindingVersion | None) -> list[int]:
    ids = list(db.scalars(select(FindingEvidence.evidence_id).where(FindingEvidence.finding_id == finding_id)).all())
    if version is None:
        return ids
    ids.extend(version.evidence_ids or [])
    for procedure in version.procedures or []:
        ids.extend(procedure.get("evidence_ids", []))
    return list(dict.fromkeys(ids))


def ordered_procedures(version: FindingVersion | None) -> list[dict[str, object]]:
    if version is None:
        return []
    procedures = list(version.procedures or [])
    return sorted(procedures, key=lambda item: natural_key(str(item.get("procedure_ref", ""))))


def _warning(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def _evidence_entry(
    db: Session,
    finding: Finding,
    evidence_id: int,
    criterion_code: str,
    procedure_refs: list[str],
    warnings: list[str],
) -> dict[str, object]:
    item = db.scalar(
        select(Evidence).where(
            Evidence.id == evidence_id,
            Evidence.engagement_id == finding.engagement_id,
        )
    )
    reference = f"EV-{evidence_id}"
    if item is None:
        _warning(warnings, f"{reference} is missing or belongs to another engagement")
        return {
            "reference": reference,
            "id": evidence_id,
            "title": None,
            "file_name": None,
            "type": None,
            "original_sha256": None,
            "sanitised_sha256": None,
            "sanitisation_approved_by": None,
            "sanitisation_approved_at": None,
            "criteria": [criterion_code],
            "procedures": procedure_refs,
            "eligible": False,
        }
    eligible = item.status == "SANITISATION_APPROVED"
    if not eligible:
        _warning(warnings, f"{reference} is not eligible for reporting ({item.status})")
    return {
        "reference": reference,
        "id": item.id,
        "title": item.title,
        "file_name": item.title,
        "type": item.type,
        "original_sha256": item.sha256 if eligible else None,
        "sanitised_sha256": None,
        "sanitisation_approved_by": user_ref(item.sanitisation_decider) if eligible else None,
        "sanitisation_approved_at": iso(item.sanitisation_decided_at) if eligible else None,
        "criteria": [criterion_code],
        "procedures": procedure_refs,
        "eligible": eligible,
    }


def evidence_register_for_finding(
    db: Session,
    finding: Finding,
    criterion_code: str,
    version: FindingVersion | None,
    register: dict[str, dict[str, object]],
    warnings: list[str],
) -> list[dict[str, object]]:
    procedures = ordered_procedures(version)
    procedure_refs: dict[int, list[str]] = {}
    for procedure in procedures:
        for evidence_id in procedure.get("evidence_ids", []):
            procedure_refs.setdefault(evidence_id, []).append(str(procedure.get("procedure_ref", "")))
    entries = []
    for evidence_id in version_evidence_ids(db, finding.id, version):
        entry = _evidence_entry(
            db,
            finding,
            evidence_id,
            criterion_code,
            sorted(procedure_refs.get(evidence_id, []), key=natural_key),
            warnings,
        )
        entries.append(entry)
        existing = register.setdefault(entry["reference"], entry.copy())
        existing["criteria"] = sorted(
            set(existing["criteria"]) | {criterion_code},
            key=natural_key,
        )
        existing["procedures"] = sorted(
            set(existing.get("procedures", [])) | set(entry.get("procedures", [])),
            key=natural_key,
        )
        existing["eligible"] = bool(existing.get("eligible")) and bool(entry.get("eligible"))
    return entries


def finding_data(
    db: Session,
    finding: Finding,
    criterion: Criterion,
    version: FindingVersion | None,
    register: dict[str, dict[str, object]],
    warnings: list[str],
) -> dict[str, object]:
    author = db.get(User, finding.created_by)
    approver = db.get(User, finding.reviewed_by) if finding.reviewed_by else None
    procedures = [
        {
            "procedure_ref": str(item.get("procedure_ref", "")),
            "response": str(item.get("response", "")),
            "evidence_references": [f"EV-{value}" for value in item.get("evidence_ids", [])],
        }
        for item in ordered_procedures(version)
    ]
    evidence = evidence_register_for_finding(
        db, finding, criterion.requirement_id, version, register, warnings
    )
    if version is None:
        _warning(warnings, f"Finding {finding.id} has no versioned content")
    return {
        "criterion": {
            "id": criterion.id,
            "code": criterion.requirement_id,
            "text": criterion.requirement_text,
            "assessment_question": criterion.assessment_question,
        },
        "requirement": {"id": criterion.requirement_id, "title": criterion.title},
        "result": version.result if version else finding.result,
        "narrative": version.narrative if version else finding.narrative,
        "procedures": procedures,
        "justification": version.justification if version else None,
        "assessor": user_ref(author),
        "author": author.full_name if author else None,
        "approved_by": user_ref(approver),
        "approver": approver.full_name if approver else None,
        "approved_at": iso(finding.reviewed_at),
        "approval_date": iso(finding.reviewed_at),
        "version": version.version if version else finding.current_version,
        "approved_version": version.version if version else finding.current_version,
        "text_source": version.text_source if version else finding.text_source,
        "workpaper_evidence_references": [
            f"EV-{value}" for value in (version.evidence_ids if version else [])
        ],
        "evidence": evidence,
    }


def current_status(db: Session, engagement_id: int, criterion_id: int) -> str | None:
    rows = list(
        db.scalars(
            select(Finding).where(
                Finding.engagement_id == engagement_id,
                Finding.criterion_id == criterion_id,
            )
        ).all()
    )
    for status in ("SUBMITTED", "RETURNED", "DRAFT", "APPROVED"):
        if any(item.status == status for item in rows):
            return status
    return None


def build_report(db: Session, engagement_id: int, user: User) -> dict[str, object]:
    engagement = db.get(Engagement, engagement_id)
    criteria = list(
        db.scalars(
            select(Criterion)
            .join(EngagementScope, EngagementScope.criterion_id == Criterion.id)
            .where(EngagementScope.engagement_id == engagement_id)
        ).all()
    )
    criteria.sort(key=lambda item: natural_key(item.requirement_id))
    scope_ids = {item.id for item in criteria}
    approved = list(
        db.scalars(
            select(Finding).where(
                Finding.engagement_id == engagement_id,
                Finding.criterion_id.in_(scope_ids),
                Finding.status == "APPROVED",
            )
        ).all()
    ) if criteria else []
    grouped: dict[int, list[Finding]] = {}
    for finding in approved:
        grouped.setdefault(finding.criterion_id, []).append(finding)
    warnings: list[str] = []
    conflicts: dict[int, list[Finding]] = {
        criterion_id: items for criterion_id, items in grouped.items() if len(items) > 1
    }
    criterion_by_id = {item.id: item for item in criteria}
    for criterion_id, items in conflicts.items():
        ids = ", ".join(str(item.id) for item in sorted(items, key=lambda item: item.id))
        _warning(
            warnings,
            f"Conflicting approved findings for {criterion_by_id[criterion_id].requirement_id}: {ids}",
        )
    resolved = [
        (items[0], latest_version(db, items[0].id), criterion_by_id[criterion_id])
        for criterion_id, items in grouped.items()
        if len(items) == 1
    ]
    resolved.sort(key=lambda item: natural_key(item[2].requirement_id))
    register: dict[str, dict[str, object]] = {}
    data = [finding_data(db, finding, criterion, version, register, warnings) for finding, version, criterion in resolved]
    by_criterion = {item["criterion"]["id"]: item for item in data}
    counts: dict[str, int] = {
        "criteria_in_scope": len(criteria),
        "approved": len(resolved),
        "missing": len(criteria) - len(resolved),
        "awaiting_review": 0,
        "returned": 0,
        "draft": 0,
        "not_started": 0,
        "conflicts": len(conflicts),
        "IN_PLACE": 0,
        "NOT_IN_PLACE": 0,
        "NOT_APPLICABLE": 0,
        "NOT_TESTED": 0,
    }
    for item in data:
        result = item["result"]
        if result in {"IN_PLACE", "NOT_IN_PLACE", "NOT_APPLICABLE", "NOT_TESTED"}:
            counts[result] += 1
    overall = "NON_COMPLIANT" if counts["NOT_IN_PLACE"] else "INCOMPLETE" if counts["NOT_TESTED"] else None
    open_items = []
    for criterion in criteria:
        if criterion.id in by_criterion:
            continue
        status = "CONFLICTING_APPROVED" if criterion.id in conflicts else current_status(db, engagement_id, criterion.id)
        if status == "CONFLICTING_APPROVED":
            pass
        elif status == "SUBMITTED":
            counts["awaiting_review"] += 1
        elif status == "RETURNED":
            counts["returned"] += 1
        elif status == "DRAFT":
            counts["draft"] += 1
        else:
            counts["not_started"] += 1
            status = status or "NOT_STARTED"
        open_items.append({
            "criterion": {"id": criterion.id, "code": criterion.requirement_id, "text": criterion.requirement_text},
            "status": status,
            "assignee": None,
        })
    if overall is None:
        overall = "INCOMPLETE" if open_items else "COMPLIANT"
    counts["outstanding"] = len(open_items)
    summary: dict[str, dict[str, int | str]] = {}
    for criterion in criteria:
        principal = re.match(r"\d+", criterion.requirement_id)
        principal_id = principal.group(0) if principal else criterion.requirement_id.split(".", 1)[0]
        row = summary.setdefault(
            principal_id,
            {"principal_requirement": principal_id, "IN_PLACE": 0, "NOT_IN_PLACE": 0, "NOT_APPLICABLE": 0, "NOT_TESTED": 0, "missing": 0},
        )
        result = by_criterion.get(criterion.id, {}).get("result")
        row["missing" if result is None else result] += 1
    members = db.execute(
        select(EngagementMember, User)
        .join(User, User.id == EngagementMember.user_id)
        .where(EngagementMember.engagement_id == engagement_id)
        .order_by(EngagementMember.id)
    ).all()
    assignments = {item.criterion_id: item for item in db.scalars(select(EngagementAssignment).where(EngagementAssignment.engagement_id == engagement_id)).all()}
    for item in open_items:
        criterion_id = item["criterion"]["id"]
        assignment = assignments.get(criterion_id)
        item["assignee"] = user_ref(db.get(User, assignment.assessor_user_id)) if assignment else None
    ai_sources = []
    chat_count = 0
    for finding, _, _ in resolved:
        if finding.text_source not in {"AI_SUGGESTION", "AI_SUGGESTION_EDITED"}:
            continue
        chat = db.get(AIChatMessage, finding.source_chat_message_id) if finding.source_chat_message_id else None
        analysis = db.get(AIAnalysis, finding.source_analysis_id) if finding.source_analysis_id else None
        source = {"model": chat.model if chat else analysis.model if analysis else None, "prompt_version": chat.prompt_version if chat else analysis.prompt_version if analysis else None, "provider": analysis.provider if analysis else "chat"}
        if source not in ai_sources:
            ai_sources.append(source)
        chat_count += 1
    lead = next((account for member, account in members if member.role == "lead"), None)
    consent = latest_ai_consent(db, engagement_id)
    return {
        "engagement": {"id": engagement.id, "name": engagement.client_name, "client_name": engagement.client_name, "lead": lead.full_name if lead else None, "lead_user": user_ref(lead), "creator": user_ref(engagement.created_by_user), "created_by": engagement.created_by_user_id, "created_by_name": engagement.created_by_user.full_name if engagement.created_by_user else None, "creator_name": engagement.created_by_user.full_name if engagement.created_by_user else None, "team": [{"id": account.id, "name": account.full_name, "role": member.role} for member, account in members], "generated_at": datetime.now(UTC).isoformat(), "generated_by": user_ref(user), "generated_by_name": user.full_name},
        "overall_result": overall,
        "assessment_type": "FULL",
        "completion_status": "COMPLETE" if not open_items else "INCOMPLETE",
        "counts": counts,
        "summary_by_requirement": sorted(summary.values(), key=lambda item: natural_key(str(item["principal_requirement"]))),
        "findings": data,
        "approved_findings": data,
        "not_applicable": [{"criterion": item["criterion"], "justification": item["justification"]} for item in data if item["result"] == "NOT_APPLICABLE"],
        "open_requirements": open_items,
        "open_requirement_count": len(open_items),
        "evidence_register": sorted(register.values(), key=lambda item: natural_key(str(item["reference"]))),
        "warnings": warnings,
        "ai_use": {"consent_active": consent is not None and not consent.withdrawn, "approved_ai_finding_count": chat_count, "sources": ai_sources, "disclosure": "AI output was a suggestion; every conclusion was edited or accepted by an assessor and approved by the lead assessor.", "label": "AI-generated suggestions require assessor review"},
    }
