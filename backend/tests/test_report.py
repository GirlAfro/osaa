from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.models import AIAnalysis, AuditLog, Criterion, EngagementScope, Evidence, Finding, FindingEvidence, FindingVersion
from conftest import login_headers
from test_finding_review import create_assessor_finding
from test_findings import make_engagement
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
    version = db_session.scalars(select(FindingVersion).where(
        FindingVersion.finding_id == finding.id,
        FindingVersion.version == finding.current_version,
    )).one()
    version.narrative = narrative
    db_session.commit()
    return finding


def report_json(client, engagement_id: int, user) -> dict:
    response = client.get(
        f"/api/engagements/{engagement_id}/report",
        headers=login_headers(client, user.email),
    )
    assert response.status_code == 200
    return response.json()


# FR-22, FR-27: JSON and printable reports follow the latest consent decision.
@pytest.mark.parametrize("withdrawals, expected", [
    ([], False),
    ([False], True),
    ([False, True], False),
    ([False, True, False], True),
], ids=["missing", "recorded", "withdrawn", "renewed"])
def test_report_current_consent(client, db_session, withdrawals, expected):
    lead, engagement_id, _ = make_finding_context(client, db_session)
    headers = login_headers(client, lead.email)
    base = f"/api/engagements/{engagement_id}"
    for withdrawn in withdrawals:
        decision = client.post(f"{base}/ai-consent", headers=headers, json={
            "consent_date": datetime.now(UTC).isoformat(),
            "given_by_name": "Test contact", "given_by_role": "Owner",
            "scope_of_ai_use": "Assessment", "withdrawn": withdrawn,
        })
        assert decision.status_code == 201
    report = client.get(f"{base}/report", headers=headers)
    assert report.status_code == 200
    assert report.json()["ai_use"]["consent_active"] is expected
    printable = client.get(f"{base}/report.html", headers=headers)
    assert printable.status_code == 200
    label = "Yes" if expected else "No"
    assert f"<p>Consent active: {label}</p>" in printable.text


def test_report_requires_lead_membership(client, db_session) -> None:
    # FR-34: report access checks membership before the engagement lead role.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    outsider = make_user(db_session, "report.outsider@example.test", "assessor")
    assert client.get(f"/api/engagements/{engagement_id}/report", headers=login_headers(client, assessor.email)).status_code == 403
    assert client.get(f"/api/engagements/{engagement_id}/report", headers=login_headers(client, outsider.email)).status_code == 404
    assert report_json(client, engagement_id, lead)["engagement"]["lead"] == lead.full_name


def test_report_contains_only_approved_in_scope_findings_and_open_count(client, db_session) -> None:
    # FR-23: exercise each unfinished state without creating duplicate findings.
    lead, engagement_id, approved_criterion = make_finding_context(client, db_session)
    open_criterion = make_criterion(db_session, "open")
    out_of_scope = make_criterion(db_session, "out")
    from test_findings import add_scope

    add_scope(db_session, engagement_id, open_criterion.id, lead.id)
    add_approved_finding(client, db_session, lead, engagement_id, approved_criterion.id, "approved marker")
    response = create_finding(client, lead, engagement_id, open_criterion.id)
    assert response.status_code == 201
    finding_id = response.json()["id"]
    version = db_session.scalars(select(FindingVersion).where(FindingVersion.finding_id == finding_id)).one()
    for status, narrative in (("DRAFT", "draft marker"), ("SUBMITTED", "submitted marker"), ("RETURNED", "returned marker")):
        finding = set_finding_status(db_session, finding_id, status, lead.id)
        finding.narrative = version.narrative = narrative
        db_session.commit()
        current = report_json(client, engagement_id, lead)
        assert current["open_requirements"][0]["status"] == status
        assert narrative not in str(current)
        page = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email))
        assert page.status_code == 200
        assert "approved marker" in page.text
        assert narrative not in page.text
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
    assert report["open_requirements"] == [{"criterion": {"id": open_criterion.id, "code": open_criterion.requirement_id, "text": open_criterion.requirement_text}, "status": "RETURNED", "assignee": None}]
    html = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email)).text
    for marker in ("draft marker", "submitted marker", "returned marker", "out of scope marker"):
        assert "approved marker" in html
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
    masked = report["approved_findings"][0]["narrative"] == "Observed [PAN_REDACTED]."
    assert masked
    html = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email)).text
    assert "4111 1111 1111 1111" not in html
    assert "Observed [PAN_REDACTED]." in html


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


def test_report_evidence_register_unions_workpaper_and_procedure_references(client, db_session) -> None:
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    evidence_one = Evidence(engagement_id=engagement_id, criterion_id=criterion.id, type="document", title="Workpaper evidence", collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_APPROVED")
    evidence_two = Evidence(engagement_id=engagement_id, criterion_id=criterion.id, type="record", title="Procedure evidence", collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_APPROVED")
    db_session.add_all([evidence_one, evidence_two]); db_session.commit()
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    response = client.patch(path, headers=login_headers(client, lead.email), json={
        "result": "IN_PLACE",
        "narrative": "Approved finding",
        "procedures": [{"procedure_ref": "1.2.10", "response": "Checked", "evidence_ids": [evidence_two.id]}],
        "evidence_ids": [evidence_one.id, evidence_two.id],
    })
    assert response.status_code == 200
    set_finding_status(db_session, finding["id"], "APPROVED", lead.id)
    report = report_json(client, engagement_id, lead)
    references = {item["reference"]: item for item in report["evidence_register"]}
    assert set(references) == {f"EV-{evidence_one.id}", f"EV-{evidence_two.id}"}
    assert references[f"EV-{evidence_two.id}"]["procedures"] == ["1.2.10"]
    assert {item["reference"] for item in report["findings"][0]["evidence"]} == set(references)


def test_report_deduplicates_shared_evidence_across_requirements(client, db_session) -> None:
    lead, engagement_id, first_criterion = make_finding_context(client, db_session)
    second_criterion = Criterion(requirement_id="12.1", title="Second", assessment_question="Question")
    db_session.add(second_criterion); db_session.flush()
    db_session.add(EngagementScope(engagement_id=engagement_id, criterion_id=second_criterion.id, added_by=lead.id))
    evidence = Evidence(engagement_id=engagement_id, criterion_id=None, type="document", title="Shared evidence", collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_APPROVED")
    db_session.add(evidence); db_session.commit()
    for criterion in (first_criterion, second_criterion):
        finding = create_finding(client, lead, engagement_id, criterion.id).json()
        path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
        assert client.patch(path, headers=login_headers(client, lead.email), json={"result": "IN_PLACE", "narrative": "Approved", "evidence_ids": [evidence.id]}).status_code == 200
        set_finding_status(db_session, finding["id"], "APPROVED", lead.id)
    report = report_json(client, engagement_id, lead)
    shared = [item for item in report["evidence_register"] if item["reference"] == f"EV-{evidence.id}"]
    assert len(shared) == 1
    assert set(shared[0]["criteria"]) == {first_criterion.requirement_id, second_criterion.requirement_id}


def test_conflicting_approved_findings_are_excluded_and_warned(client, db_session) -> None:
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    first = add_approved_finding(client, db_session, lead, engagement_id, criterion.id, "First")
    duplicate = Finding(engagement_id=engagement_id, criterion_id=criterion.id, result="NOT_IN_PLACE", narrative="Conflicting", status="APPROVED", text_source="MANUAL", current_version=1, created_by=lead.id, reviewed_by=lead.id, reviewed_at=datetime.now(UTC))
    db_session.add(duplicate); db_session.commit()
    report = report_json(client, engagement_id, lead)
    assert report["approved_findings"] == []
    assert report["counts"]["approved"] == 0
    assert report["counts"]["conflicts"] == 1
    assert any("Conflicting approved findings" in warning for warning in report["warnings"])
    assert report["open_requirements"][0]["status"] == "CONFLICTING_APPROVED"
    assert db_session.get(Finding, first.id) is not None


def test_report_uses_approved_version_content_and_excludes_internal_notes(client, db_session) -> None:
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    assert client.patch(path, headers=login_headers(client, lead.email), json={
        "result": "NOT_APPLICABLE",
        "narrative": "Versioned narrative",
        "notes": "Internal assessor note",
        "justification": "Versioned justification",
        "procedures": [{"procedure_ref": "1.2.1.b", "response": "Response", "evidence_ids": []}],
    }).status_code == 200
    set_finding_status(db_session, finding["id"], "APPROVED", lead.id)
    report = report_json(client, engagement_id, lead)
    item = report["findings"][0]
    assert item["result"] == "NOT_APPLICABLE"
    assert item["narrative"] == "Versioned narrative"
    assert item["justification"] == "Versioned justification"
    assert item["approved_version"] == 2
    assert "Internal assessor note" not in str(report)


def test_report_orders_requirements_and_procedures_naturally(client, db_session) -> None:
    lead, engagement_id, _ = make_finding_context(client, db_session)
    criteria = []
    for code in ("1.2.10", "1.2.2", "1.2.1.b", "1.2.1.a"):
        criterion = Criterion(requirement_id=code, title=code, assessment_question="Question")
        db_session.add(criterion); db_session.flush()
        db_session.add(EngagementScope(engagement_id=engagement_id, criterion_id=criterion.id, added_by=lead.id))
        criteria.append(criterion)
    db_session.commit()
    for criterion in criteria:
        finding = create_finding(client, lead, engagement_id, criterion.id).json()
        path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
        assert client.patch(path, headers=login_headers(client, lead.email), json={"result": "IN_PLACE", "narrative": "Approved", "procedures": [{"procedure_ref": criterion.requirement_id, "response": "Checked", "evidence_ids": []}]}).status_code == 200
        set_finding_status(db_session, finding["id"], "APPROVED", lead.id)
    report = report_json(client, engagement_id, lead)
    assert [item["criterion"]["code"] for item in report["findings"]] == ["1.2.1.a", "1.2.1.b", "1.2.2", "1.2.10"]


def test_report_warns_without_exposing_missing_or_foreign_evidence(client, db_session) -> None:
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    other_engagement = make_engagement(client, lead)
    foreign = Evidence(engagement_id=other_engagement, type="document", title="Foreign evidence", collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_APPROVED")
    db_session.add(foreign); db_session.commit()
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    version = db_session.scalar(select(FindingVersion).where(FindingVersion.finding_id == finding["id"]).order_by(FindingVersion.version.desc()))
    version.evidence_ids = [foreign.id, 999999]
    db_session.commit()
    set_finding_status(db_session, finding["id"], "APPROVED", lead.id)
    report = report_json(client, engagement_id, lead)
    assert {item["reference"] for item in report["evidence_register"]} == {f"EV-{foreign.id}", "EV-999999"}
    assert all(item["eligible"] is False for item in report["evidence_register"])
    assert any("missing or belongs to another engagement" in warning for warning in report["warnings"])
    assert "Foreign evidence" not in str(report)
