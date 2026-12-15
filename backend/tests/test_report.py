from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AIAnalysis, AuditLog, Evidence, Finding, FindingEvidence
from conftest import login_headers
from test_finding_review import create_assessor_finding
from test_findings import create_finding, make_analysis, make_criterion, make_finding_context, make_user


def set_finding_status(db_session, finding_id: int, status: str, user_id: int) -> Finding:
    finding = db_session.get(Finding, finding_id)
    finding.status = status
    if status == "APPROVED":
        finding.reviewed_by = user_id
        finding.reviewed_at = datetime.now(UTC)
    db_session.commit()
    return finding


def add_approved_finding(client, db_session, lead, engagement_id: int, criterion_id: int, narrative: str) -> Finding:
    response = create_finding(client, lead, engagement_id, criterion_id)
    assert response.status_code == 201
    finding = set_finding_status(db_session, response.json()["id"], "APPROVED", lead.id)
    finding.narrative = narrative
    db_session.commit()
    return finding


def report_json(client, engagement_id: int, user) -> dict:
    response = client.get(
        f"/api/engagements/{engagement_id}/report",
        headers=login_headers(client, user.email),
    )
    assert response.status_code == 200
    return response.json()


def test_report_requires_lead_membership(client, db_session) -> None:
    # FR-34: report access checks membership before the engagement lead role.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    outsider = make_user(db_session, "report.outsider@example.test", "assessor")
    assert client.get(f"/api/engagements/{engagement_id}/report", headers=login_headers(client, assessor.email)).status_code == 403
    assert client.get(f"/api/engagements/{engagement_id}/report", headers=login_headers(client, outsider.email)).status_code == 404
    assert report_json(client, engagement_id, lead)["engagement"]["lead"] == lead.full_name


def test_report_contains_only_approved_in_scope_findings_and_open_count(client, db_session) -> None:
    # FR-35: completeness includes every in-scope requirement without approval.
    lead, engagement_id, approved_criterion = make_finding_context(client, db_session)
    open_criterion = make_criterion(db_session, "open")
    out_of_scope = make_criterion(db_session, "out")
    from test_findings import add_scope

    add_scope(db_session, engagement_id, open_criterion.id, lead.id)
    add_approved_finding(client, db_session, lead, engagement_id, approved_criterion.id, "approved marker")
    for status, narrative in (("DRAFT", "draft marker"), ("SUBMITTED", "submitted marker"), ("RETURNED", "returned marker")):
        response = create_finding(client, lead, engagement_id, open_criterion.id)
        assert response.status_code == 201
        set_finding_status(db_session, response.json()["id"], status, lead.id)
        db_session.get(Finding, response.json()["id"]).narrative = narrative
        db_session.commit()
    out_of_scope_finding = Finding(
        engagement_id=engagement_id,
        criterion_id=out_of_scope.id,
        result="IN_PLACE",
        narrative="out of scope marker",
        status="APPROVED",
        text_source="MANUAL",
        current_version=1,
        created_by=lead.id,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
        reviewed_by=lead.id,
        reviewed_at=datetime.now(UTC),
    )
    db_session.add(out_of_scope_finding)
    db_session.commit()
    report = report_json(client, engagement_id, lead)
    assert len(report["approved_findings"]) == 1
    assert report["approved_findings"][0]["narrative"] == "approved marker"
    assert report["open_requirement_count"] == 1
    # The latest updated finding is RETURNED, so it is the deterministic current status.
    assert report["open_requirements"] == [{"criterion": {"id": open_criterion.id, "code": open_criterion.requirement_id, "text": open_criterion.requirement_text}, "status": "RETURNED", "assignee": None}]
    html = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email)).text
    for marker in ("draft marker", "submitted marker", "returned marker", "out of scope marker"):
        assert marker not in html


def test_report_evidence_references_use_stored_hash_and_no_text(client, db_session) -> None:
    # FR-34/NFR-07: reports reference evidence without exposing its content.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = add_approved_finding(client, db_session, lead, engagement_id, criterion.id, "approved")
    evidence = Evidence(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        sha256="a" * 64,
        title="Evidence title",
        type="document",
        collected_at=datetime.now(UTC),
        collected_by=lead.id,
        status="SANITISATION_APPROVED",
        notes="SECRET EVIDENCE BODY",
    )
    db_session.add(evidence)
    db_session.commit()
    db_session.add(FindingEvidence(finding_id=finding.id, evidence_id=evidence.id))
    db_session.commit()
    report = report_json(client, engagement_id, lead)
    reference = report["approved_findings"][0]["evidence"][0]
    assert reference["id"] == evidence.id
    assert reference["title"] == evidence.title
    assert reference["original_sha256"] == evidence.sha256
    assert reference["sanitised_sha256"] is None
    assert reference["sanitisation_approved_by"] is None
    assert reference["sanitisation_approved_at"] is None
    assert "SECRET EVIDENCE BODY" not in str(report)


def test_report_evidence_reference_keeps_sanitisation_decision_metadata(client, db_session) -> None:
    # FR-22: the evidence register retains the durable sanitisation decision.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = add_approved_finding(client, db_session, lead, engagement_id, criterion.id, "approved")
    decided_at = datetime.now(UTC)
    evidence = Evidence(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        sha256="b" * 64,
        title="Evidence title",
        type="document",
        collected_at=decided_at,
        collected_by=lead.id,
        status="SANITISATION_APPROVED",
        sanitisation_decided_by=lead.id,
        sanitisation_decided_at=decided_at,
    )
    db_session.add(evidence)
    db_session.commit()
    db_session.add(FindingEvidence(finding_id=finding.id, evidence_id=evidence.id))
    db_session.commit()

    reference = report_json(client, engagement_id, lead)["evidence_register"][0]

    assert reference["sanitisation_approved_by"] == {"id": lead.id, "name": lead.full_name}
    assert reference["sanitisation_approved_at"] == decided_at.isoformat()


def test_report_discloses_approved_ai_finding_source(client, db_session) -> None:
    # NFR-14: reports disclose approved AI-based finding provenance.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    analysis = make_analysis(db_session, engagement_id, criterion.id, lead.id)
    response = create_finding(client, lead, engagement_id, criterion.id, analysis.id)
    assert response.status_code == 201
    set_finding_status(db_session, response.json()["id"], "APPROVED", lead.id)
    report = report_json(client, engagement_id, lead)
    assert report["ai_use"]["approved_ai_finding_count"] == 1
    assert report["ai_use"]["sources"] == [{"provider": "mock", "model": "mock", "prompt_version": "test"}]
    assert report["ai_use"]["disclosure"] == "AI output was a suggestion; every conclusion was edited or accepted by an assessor and approved by the lead assessor."


def test_report_html_escapes_narrative_and_has_print_stylesheet(client, db_session) -> None:
    # FR-36: printable HTML escapes stored text and includes print layout rules.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    add_approved_finding(client, db_session, lead, engagement_id, criterion.id, '<script>alert("x")</script>')
    response = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<script>alert" not in response.text
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in response.text
    assert "@page" in response.text
    assert "size: A4" in response.text
    assert "page-break-before" in response.text
    assert "Report on Compliance - draft" not in response.text


def test_report_masks_pan_in_json_and_html(client, db_session) -> None:
    # NFR-07: final report text cannot expose a PAN.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    add_approved_finding(client, db_session, lead, engagement_id, criterion.id, "Observed 4111 1111 1111 1111.")
    report = report_json(client, engagement_id, lead)
    assert "4111 1111 1111 1111" not in str(report)
    assert "[PAN_REDACTED]" in str(report)
    html = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email)).text
    assert "4111 1111 1111 1111" not in html
    assert "[PAN_REDACTED]" in html


def test_report_generation_is_audited(client, db_session) -> None:
    # FR-34: report generation records format and completeness counts.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    add_approved_finding(client, db_session, lead, engagement_id, criterion.id, "approved")
    report_json(client, engagement_id, lead)
    client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email))
    events = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "report_generated", AuditLog.engagement_id == engagement_id)
    ).all()
    assert {event.details["format"] for event in events} == {"json", "html"}
    assert all(event.details["approved_count"] == 1 for event in events)
    assert all(event.details["open_count"] == 0 for event in events)
