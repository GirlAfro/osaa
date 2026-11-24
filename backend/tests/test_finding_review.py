from sqlalchemy import select

from app.models import AuditLog, EngagementMember, Finding
from conftest import login_headers
from test_findings import (
    create_finding,
    make_analysis,
    make_engagement,
    make_finding_context,
    make_user,
)


def add_assessor(db_session, engagement_id: int, assessor) -> None:
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=assessor.id, role="assessor"))
    db_session.commit()


def create_assessor_finding(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    assessor = make_user(db_session, "review.assessor@example.test", "assessor")
    add_assessor(db_session, engagement_id, assessor)
    response = client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=login_headers(client, assessor.email),
        json={"criterion_id": criterion.id},
    )
    assert response.status_code == 201
    finding_id = response.json()["id"]
    path = f"/api/engagements/{engagement_id}/findings/{finding_id}"
    updated = client.patch(
        path,
        headers=login_headers(client, assessor.email),
        json={"result": "NOT_TESTED", "narrative": "Assessor narrative"},
    )
    assert updated.status_code == 200
    submitted = client.post(f"{path}/submit", headers=login_headers(client, assessor.email))
    assert submitted.status_code == 200
    return lead, assessor, engagement_id, finding_id, path


def test_assessor_cannot_approve(client, db_session) -> None:
    # FR-32: only the engagement lead reviews findings.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    response = client.post(f"{path}/approve", headers=login_headers(client, assessor.email))
    assert response.status_code == 403


def test_lead_approves_assessor_finding_and_stores_reviewer(client, db_session) -> None:
    # FR-32/FR-33: a lead can approve another member's submitted finding.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    response = client.post(f"{path}/approve", headers=login_headers(client, lead.email))
    assert response.status_code == 200
    assert response.json()["status"] == "APPROVED"
    finding = db_session.get(Finding, finding_id)
    assert finding.reviewed_by == lead.id
    assert finding.reviewed_at is not None


def test_lead_cannot_approve_own_finding(client, db_session) -> None:
    # FR-33: the finding author cannot approve their own finding.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    headers = login_headers(client, lead.email)
    assert client.patch(path, headers=headers, json={"result": "NOT_TESTED", "narrative": "Lead narrative"}).status_code == 200
    assert client.post(f"{path}/submit", headers=headers).status_code == 200
    assert client.post(f"{path}/approve", headers=headers).status_code == 403


def test_approve_requires_submitted_status(client, db_session) -> None:
    # FR-31: approval is valid only from SUBMITTED.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    finding = db_session.get(Finding, finding_id)
    for status in ("DRAFT", "RETURNED", "APPROVED"):
        finding.status = status
        db_session.commit()
        assert client.post(f"{path}/approve", headers=login_headers(client, lead.email)).status_code == 409


def test_return_requires_comment(client, db_session) -> None:
    # FR-32: a returned finding must explain the requested changes.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    response = client.post(
        f"{path}/return",
        headers=login_headers(client, lead.email),
        json={"comment": "  "},
    )
    assert response.status_code == 422


def test_return_then_assessor_edit_moves_finding_to_draft(client, db_session) -> None:
    # FR-31: RETURNED findings return to DRAFT on assessor save.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    comment = "Please revise 4111 1111 1111 1111."
    returned = client.post(
        f"{path}/return",
        headers=login_headers(client, lead.email),
        json={"comment": comment},
    )
    assert returned.status_code == 200
    assert returned.json()["status"] == "RETURNED"
    assert "4111 1111 1111 1111" not in returned.json()["review_comment"]
    edited = client.patch(
        path,
        headers=login_headers(client, assessor.email),
        json={"narrative": "Revised assessor narrative"},
    )
    assert edited.status_code == 200
    assert edited.json()["status"] == "DRAFT"


def test_approved_finding_cannot_be_edited(client, db_session) -> None:
    # FR-31: APPROVED findings remain locked until reopened.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    assert client.post(f"{path}/approve", headers=login_headers(client, lead.email)).status_code == 200
    response = client.patch(
        path,
        headers=login_headers(client, assessor.email),
        json={"narrative": "Attempted edit"},
    )
    assert response.status_code == 409


def test_reopen_creates_version_and_returns_to_draft(client, db_session) -> None:
    # FR-31: APPROVED findings can return to DRAFT only through reopen.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    assert client.post(f"{path}/approve", headers=login_headers(client, lead.email)).status_code == 200
    before_finding = client.get(path, headers=login_headers(client, lead.email))
    before_versions_response = client.get(f"{path}/versions", headers=login_headers(client, lead.email))
    assert before_finding.status_code == 200
    assert before_versions_response.status_code == 200
    before_version = before_finding.json()["current_version"]
    before_versions = before_versions_response.json()
    response = client.post(
        f"{path}/reopen",
        headers=login_headers(client, lead.email),
        json={"comment": "Reopen for additional evidence."},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "DRAFT"
    after_versions_response = client.get(f"{path}/versions", headers=login_headers(client, lead.email))
    assert after_versions_response.status_code == 200
    after_versions = after_versions_response.json()
    assert response.json()["current_version"] == before_version + 1
    assert len(after_versions) == len(before_versions) + 1
    newest = after_versions[-1]
    assert newest["version"] == before_versions[-1]["version"] + 1
    assert newest["finding_id"] == finding_id
    assert newest["changed_by"] == lead.id
    for field in ("result", "narrative", "text_source", "evidence_ids"):
        assert newest[field] == before_versions[-1][field]


def test_reopen_requires_approved_status(client, db_session) -> None:
    # FR-31: only APPROVED findings may be reopened.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    finding = db_session.get(Finding, finding_id)
    for status in ("DRAFT", "SUBMITTED", "RETURNED"):
        finding.status = status
        db_session.commit()
        assert client.post(f"{path}/reopen", headers=login_headers(client, lead.email), json={"comment": "Reopen"}).status_code == 409


def test_nonmember_cannot_review_finding(client, db_session) -> None:
    # FR-32: membership remains deny-by-default for review routes.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    outsider = make_user(db_session, "review.outsider@example.test", "assessor")
    response = client.post(f"{path}/approve", headers=login_headers(client, outsider.email))
    assert response.status_code == 404


def test_review_audit_events_store_comment_lengths_without_text(client, db_session) -> None:
    # NFR-14: review audit events identify the finding without storing comments.
    lead, assessor, engagement_id, finding_id, path = create_assessor_finding(client, db_session)
    returned = client.post(
        f"{path}/return",
        headers=login_headers(client, lead.email),
        json={"comment": "Please revise."},
    )
    assert returned.status_code == 200
    assert client.patch(path, headers=login_headers(client, assessor.email), json={"narrative": "Revised"}).status_code == 200
    assert client.post(f"{path}/submit", headers=login_headers(client, assessor.email)).status_code == 200
    assert client.post(f"{path}/approve", headers=login_headers(client, lead.email)).status_code == 200
    assert client.post(f"{path}/reopen", headers=login_headers(client, lead.email), json={"comment": "Reopen."}).status_code == 200
    events = db_session.scalars(
        select(AuditLog).where(AuditLog.engagement_id == engagement_id, AuditLog.object_id == str(finding_id))
    ).all()
    by_action = {event.action: event for event in events}
    assert by_action["finding_returned"].details["comment_length"] == len("Please revise.")
    assert by_action["finding_approved"].details["comment_length"] == 0
    assert by_action["finding_reopened"].details["comment_length"] == len("Reopen.")
    assert "comment" not in by_action["finding_returned"].details


def test_ai_finding_cannot_be_approved_without_submit(client, db_session) -> None:
    # NFR-14: AI-based findings follow the same submit-before-approve state gate.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    analysis = make_analysis(db_session, engagement_id, criterion.id, lead.id)
    finding = create_finding(client, lead, engagement_id, criterion.id, analysis.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    response = client.post(f"{path}/approve", headers=login_headers(client, lead.email))
    assert response.status_code == 409
