from datetime import UTC, datetime

from sqlalchemy import select

from app.models import Finding, FindingVersion
from conftest import login_headers
from test_findings import add_scope, create_finding, make_criterion, make_finding_context


def test_report_html_escapes_not_applicable_justification(client, db_session) -> None:
    # FR-35: printable reports escape assessor-supplied justification text.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    response = create_finding(client, lead, engagement_id, criterion.id)
    finding = db_session.get(Finding, response.json()["id"])
    version = db_session.scalar(select(FindingVersion).where(FindingVersion.finding_id == finding.id))
    finding.result = "NOT_APPLICABLE"; finding.status = "APPROVED"; finding.reviewed_by = lead.id; finding.reviewed_at = datetime.now(UTC)
    version.result = "NOT_APPLICABLE"; version.justification = '<script>alert("justification")</script>'
    db_session.commit()
    html = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email)).text
    assert "&lt;script&gt;alert(&quot;justification&quot;)&lt;/script&gt;" in html


def test_report_html_lists_open_requirements(client, db_session) -> None:
    # FR-35: printable reports include scoped criteria without approved findings.
    lead, engagement_id, _ = make_finding_context(client, db_session)
    open_criterion = make_criterion(db_session, "html-open")
    add_scope(db_session, engagement_id, open_criterion.id, lead.id)
    html = client.get(f"/api/engagements/{engagement_id}/report.html", headers=login_headers(client, lead.email)).text
    assert open_criterion.requirement_id in html
