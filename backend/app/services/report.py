from datetime import UTC, datetime
from html import escape
import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deps import get_membership
from app.models import AIAnalysis, Criterion, Engagement, EngagementMember, EngagementScope, Evidence, Finding, FindingEvidence, User
from app.services.audit import log
from app.services.masking import sanitize_pan_candidates


AI_DISCLOSURE = "AI output was a suggestion; every conclusion was edited or accepted by an assessor and approved by the lead assessor."


def _lead_for(db: Session, engagement_id: int) -> User:
    return db.scalar(
        select(User)
        .join(EngagementMember, EngagementMember.user_id == User.id)
        .where(EngagementMember.engagement_id == engagement_id, EngagementMember.role == "lead")
    )


def _require_report_lead(db: Session, engagement_id: int, user: User) -> Engagement:
    membership = get_membership(db, engagement_id, user)
    if membership.role != "lead":
        raise HTTPException(status_code=403, detail="Engagement lead role required")
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(status_code=404, detail="Engagement not found")
    return engagement


def _iso(value: object) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _evidence_references(db: Session, finding_id: int) -> list[dict[str, object]]:
    rows = db.execute(
        select(Evidence).join(FindingEvidence, FindingEvidence.evidence_id == Evidence.id).where(
            FindingEvidence.finding_id == finding_id,
            Evidence.status == "SANITISATION_APPROVED",
        ).order_by(Evidence.id)
    ).scalars().all()
    return [
        {
            "id": evidence.id,
            "title": evidence.title,
            "original_sha256": evidence.sha256,
            "sanitised_sha256": None,
        }
        for evidence in rows
    ]


def _approved_finding(db: Session, finding: Finding) -> dict[str, object]:
    criterion = db.get(Criterion, finding.criterion_id)
    author = db.get(User, finding.created_by)
    approver = db.get(User, finding.reviewed_by) if finding.reviewed_by else None
    return {
        "requirement": {"id": criterion.requirement_id, "title": criterion.title},
        "result": finding.result,
        "narrative": finding.narrative,
        "author": author.full_name if author else None,
        "approver": approver.full_name if approver else None,
        "approval_date": _iso(finding.reviewed_at),
        "version": finding.current_version,
        "evidence": _evidence_references(db, finding.id),
        "_source_analysis_id": finding.source_analysis_id,
        "_text_source": finding.text_source,
    }


def build_report(db: Session, engagement_id: int, user: User) -> dict[str, object]:
    engagement = _require_report_lead(db, engagement_id, user)
    lead = _lead_for(db, engagement_id)
    requirements = list(
        db.scalars(
            select(Criterion)
            .join(EngagementScope, EngagementScope.criterion_id == Criterion.id)
            .where(EngagementScope.engagement_id == engagement_id)
            .order_by(Criterion.id)
        ).all()
    )
    scope_criterion_ids = {criterion.id for criterion in requirements}
    approved_rows = list(
        db.scalars(
            select(Finding).where(
                Finding.engagement_id == engagement_id,
                Finding.criterion_id.in_(scope_criterion_ids),
                Finding.status == "APPROVED",
            ).order_by(Finding.id)
        ).all()
    )
    approved = [_approved_finding(db, finding) for finding in approved_rows]
    approved_ids = {item["requirement"]["id"] for item in approved}
    open_requirements = [
        {"id": criterion.requirement_id, "title": criterion.title, "status": "open"}
        for criterion in requirements
        if criterion.requirement_id not in approved_ids
    ]
    ai_sources = []
    for finding in approved:
        if finding["_text_source"] not in {"AI_SUGGESTION", "AI_SUGGESTION_EDITED"}:
            continue
        analysis = db.get(AIAnalysis, finding["_source_analysis_id"])
        if analysis is not None:
            source = {"provider": analysis.provider, "model": analysis.model, "prompt_version": analysis.prompt_version}
            if source not in ai_sources:
                ai_sources.append(source)
    for finding in approved:
        finding.pop("_source_analysis_id", None)
        finding.pop("_text_source", None)
    return {
        "engagement": {
            "id": engagement.id,
            "client_name": engagement.client_name,
            "location": engagement.location,
            "purpose": engagement.purpose,
            "scope": engagement.scope,
            "assessment_period": {"start": _iso(engagement.start_date), "end": _iso(engagement.end_date)},
            "lead": lead.full_name if lead else None,
            "generated_at": datetime.now(UTC).isoformat(),
        },
        "in_scope_requirements": [{"id": criterion.requirement_id, "title": criterion.title} for criterion in requirements],
        "approved_findings": approved,
        "open_requirements": open_requirements,
        "open_requirement_count": len(open_requirements),
        "ai_use": {
            "approved_ai_finding_count": sum(
                finding.text_source in {"AI_SUGGESTION", "AI_SUGGESTION_EDITED"} for finding in approved_rows
            ),
            "sources": ai_sources,
            "disclosure": AI_DISCLOSURE,
        },
    }


def _html_value(value: object) -> str:
    return escape("Not stored" if value is None else str(value), quote=True)


def _table(headers: list[str], rows: list[list[object]]) -> str:
    head = "".join(f"<th>{_html_value(item)}</th>" for item in headers)
    body = "".join("<tr>" + "".join(f"<td>{_html_value(item)}</td>" for item in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_html(report: dict[str, object]) -> str:
    engagement = report["engagement"]
    title = f"{engagement['client_name']} Assessment report"
    finding_rows = []
    evidence_rows = []
    for finding in report["approved_findings"]:
        requirement = finding["requirement"]
        finding_rows.append([requirement["id"], requirement["title"], finding["result"], finding["narrative"], finding["author"], finding["approver"], finding["approval_date"], finding["version"]])
        for evidence in finding["evidence"]:
            evidence_rows.append([requirement["id"], evidence["id"], evidence["title"], evidence["original_sha256"], evidence["sanitised_sha256"]])
    requirement_rows = [[item["id"], item["title"]] for item in report["in_scope_requirements"]]
    open_rows = [[item["id"], item["title"], item["status"]] for item in report["open_requirements"]]
    ai_use = report["ai_use"]
    source_rows = [[item["provider"], item["model"], item["prompt_version"]] for item in ai_use["sources"]]
    html = f"""<!doctype html>
<html><head><meta charset=\"utf-8\"><title>{_html_value(title)}</title>
<style>@page {{ size: A4; margin: 18mm; }} body {{ font-family: Arial, sans-serif; color: #172033; line-height: 1.4; }} h1, h2 {{ page-break-after: avoid; }} section {{ page-break-before: always; }} section:first-of-type {{ page-break-before: auto; }} table {{ width: 100%; border-collapse: collapse; font-size: 11px; }} th, td {{ border: 1px solid #aeb8c7; padding: 6px; text-align: left; vertical-align: top; word-break: break-word; }} th {{ background: #e8edf4; }} .meta p {{ margin: 4px 0; }}</style>
</head><body><h1>{_html_value(title)}</h1>
<section class=\"meta\"><h2>Engagement</h2><p><strong>Client:</strong> {_html_value(engagement['client_name'])}</p><p><strong>Location:</strong> {_html_value(engagement['location'])}</p><p><strong>Purpose:</strong> {_html_value(engagement['purpose'])}</p><p><strong>Scope:</strong> {_html_value(engagement['scope'])}</p><p><strong>Assessment period:</strong> {_html_value(engagement['assessment_period']['start'])} to {_html_value(engagement['assessment_period']['end'])}</p><p><strong>Lead:</strong> {_html_value(engagement['lead'])}</p><p><strong>Generated:</strong> {_html_value(engagement['generated_at'])}</p></section>
<section><h2>In-scope requirements</h2>{_table(['Requirement', 'Title'], requirement_rows)}</section>
<section><h2>Approved findings</h2>{_table(['Requirement', 'Title', 'Result', 'Narrative', 'Author', 'Approver', 'Approval date', 'Version'], finding_rows)}</section>
<section><h2>Evidence references</h2>{_table(['Requirement', 'Evidence ID', 'Title', 'Original SHA-256', 'Sanitised SHA-256'], evidence_rows)}</section>
<section><h2>Open requirements ({_html_value(report['open_requirement_count'])})</h2>{_table(['Requirement', 'Title', 'Status'], open_rows)}</section>
<section><h2>AI-use disclosure</h2><p><strong>Approved AI-based findings:</strong> {_html_value(ai_use['approved_ai_finding_count'])}</p>{_table(['Provider', 'Model', 'Prompt version'], source_rows)}<p>{_html_value(ai_use['disclosure'])}</p></section>
</body></html>"""
    return sanitize_pan_candidates(html)[0]


def generate_report(db: Session, engagement_id: int, user: User, format_name: str) -> dict[str, object] | str:
    report = build_report(db, engagement_id, user)
    log(
        db,
        user,
        "report_generated",
        "engagement_report",
        str(engagement_id),
        engagement_id=engagement_id,
        format=format_name,
        approved_count=len(report["approved_findings"]),
        open_count=report["open_requirement_count"],
    )
    db.commit()
    if format_name == "html":
        return render_html(report)
    masked = sanitize_pan_candidates(json.dumps(report, ensure_ascii=False))[0]
    return json.loads(masked)
