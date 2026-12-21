from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AIConsent, AuditLog, EngagementAssignment, EngagementScope, Evidence, Finding, FindingVersion
from app.services import ai as ai_service
from app.models import EvidencePage
from conftest import TEST_PASSWORD, login_headers
from test_findings import make_criterion, make_engagement, make_user


def scoped_context(client, db_session):
    lead = make_user(db_session, "workpaper.lead@example.test")
    engagement_id = make_engagement(client, lead)
    criterion = make_criterion(db_session, str(engagement_id))
    db_session.add(EngagementScope(engagement_id=engagement_id, criterion_id=criterion.id, added_by=lead.id))
    db_session.commit()
    return lead, engagement_id, criterion


def add_assessor(client, lead, assessor, engagement_id):
    response = client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=login_headers(client, lead.email),
        json={"user_id": assessor.id, "role": "assessor"},
    )
    assert response.status_code == 201


def create_finding(client, user, engagement_id, criterion_id):
    return client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=login_headers(client, user.email),
        json={"criterion_id": criterion_id},
    )


def test_workpaper_fields_are_saved_and_versions_keep_old_values(client, db_session):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    first = {"result": "IN_PLACE", "narrative": "First", "notes": "Old notes", "procedures": [{"procedure_ref": "1.2.1.a", "response": "Done", "evidence_ids": []}]}
    assert client.patch(path, headers=login_headers(client, lead.email), json=first).status_code == 200
    second = client.patch(path, headers=login_headers(client, lead.email), json={"notes": "New notes"})
    versions = client.get(f"{path}/versions", headers=login_headers(client, lead.email))
    assert second.status_code == 200
    assert second.json()["notes"] == "New notes"
    assert versions.json()[1]["notes"] == "Old notes"
    assert versions.json()[1]["procedures"][0]["procedure_ref"] == "1.2.1.a"


def test_procedure_evidence_must_be_approved_and_in_same_engagement(client, db_session):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    other_engagement = make_engagement(client, lead)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    pending = Evidence(engagement_id=engagement_id, criterion_id=criterion.id, type="document", title="Pending", collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_PENDING")
    foreign = Evidence(engagement_id=other_engagement, criterion_id=criterion.id, type="document", title="Foreign", collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_APPROVED")
    db_session.add_all([pending, foreign]); db_session.commit()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    for evidence_id in (pending.id, foreign.id):
        response = client.patch(path, headers=login_headers(client, lead.email), json={"procedures": [{"procedure_ref": "1", "response": "Checked", "evidence_ids": [evidence_id]}]})
        assert response.status_code == 422


def test_not_applicable_requires_justification_on_edit_and_submit(client, db_session):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    headers = login_headers(client, lead.email)
    assert client.patch(path, headers=headers, json={"result": "NOT_APPLICABLE", "narrative": "Not applicable"}).status_code == 422
    assert client.patch(path, headers=headers, json={"result": "NOT_APPLICABLE", "narrative": "Not applicable", "justification": "Out of scope"}).status_code == 200
    item = db_session.get(Finding, finding["id"])
    latest = db_session.scalar(select(FindingVersion).where(FindingVersion.finding_id == item.id).order_by(FindingVersion.version.desc()))
    latest.justification = None; db_session.commit()
    assert client.post(f"{path}/submit", headers=headers).status_code == 422


def test_lead_can_assign_and_assessor_cannot(client, db_session):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    assessor = make_user(db_session, "assigned.assessor@example.test", "assessor")
    add_assessor(client, lead, assessor, engagement_id)
    payload = [{"criterion_id": criterion.id, "assessor_user_id": assessor.id}]
    assert client.put(f"/api/engagements/{engagement_id}/assignments", headers=login_headers(client, lead.email), json=payload).status_code == 200
    denied = client.put(f"/api/engagements/{engagement_id}/assignments", headers=login_headers(client, assessor.email), json=payload)
    audit = db_session.scalar(select(EngagementAssignment).where(EngagementAssignment.engagement_id == engagement_id))
    audit_log = db_session.scalar(select(AuditLog).where(AuditLog.action == "assignments_replaced"))
    assert denied.status_code == 403
    assert audit is not None
    assert audit_log is not None
    assert audit_log.details["engagement_id"] == engagement_id


def test_assignment_controls_finding_creation_and_my_workpapers(client, db_session):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    second = make_criterion(db_session, "second")
    db_session.add(EngagementScope(engagement_id=engagement_id, criterion_id=second.id, added_by=lead.id)); db_session.commit()
    assessor = make_user(db_session, "owner.assessor@example.test", "assessor")
    other = make_user(db_session, "other.assessor@example.test", "assessor")
    add_assessor(client, lead, assessor, engagement_id); add_assessor(client, lead, other, engagement_id)
    payload = [{"criterion_id": criterion.id, "assessor_user_id": assessor.id}, {"criterion_id": second.id, "assessor_user_id": assessor.id}]
    assert client.put(f"/api/engagements/{engagement_id}/assignments", headers=login_headers(client, lead.email), json=payload).status_code == 200
    assert create_finding(client, assessor, engagement_id, criterion.id).status_code == 201
    assert create_finding(client, other, engagement_id, criterion.id).status_code == 403
    workpapers = client.get(f"/api/engagements/{engagement_id}/my-workpapers", headers=login_headers(client, assessor.email))
    assert [(row["criterion_id"], row["status"]) for row in workpapers.json()] == [(criterion.id, "DRAFT"), (second.id, "NOT_STARTED")]


def test_lead_can_use_ai_and_submit_a_self_assigned_workpaper(client, db_session, monkeypatch):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    db_session.add(AIConsent(engagement_id=engagement_id, consent_date=datetime.now(UTC), given_by_name="Client",
        given_by_role="Owner", scope_of_ai_use="Workpapers", recorded_by=lead.id))
    db_session.commit()
    headers = login_headers(client, lead.email)
    assigned = client.put(f"/api/engagements/{engagement_id}/assignments", headers=headers,
        json=[{"criterion_id": criterion.id, "assessor_user_id": lead.id}])
    assert assigned.status_code == 200
    evidence = Evidence(
        engagement_id=engagement_id, criterion_id=criterion.id, type="document",
        title="Reviewed record", collected_at=datetime.now(UTC), collected_by=lead.id,
        status="SANITISATION_APPROVED",
    )
    evidence.pages.append(EvidencePage(page_number=1, text="Review incomplete.", method="pdf_text"))
    db_session.add(evidence)
    db_session.commit()
    monkeypatch.setattr(ai_service, "call_model", lambda *_: '{"procedures": [], "narrative": "Review incomplete.", "suggested_result": "NOT_TESTED", "justification": "", "gaps": []}')
    draft = client.post(f"/api/engagements/{engagement_id}/chat", headers=headers,
        json={"message": "Draft this workpaper", "mode": "draft_workpaper",
              "criterion_id": criterion.id, "evidence_ids": [evidence.id]})
    assert draft.status_code == 200
    assert draft.json()["draft"]["narrative"] == "Review incomplete."
    finding = client.post(f"/api/engagements/{engagement_id}/findings", headers=headers, json={
        "criterion_id": criterion.id, "result": "NOT_TESTED", "narrative": "AI-assisted assessment narrative.", "procedures": [], "justification": "",
        "source_chat_message_id": draft.json()["message_id"]})
    assert finding.status_code == 201
    submitted = client.post(f"/api/engagements/{engagement_id}/findings/{finding.json()['id']}/submit", headers=headers)
    assert submitted.status_code == 200


def test_assignment_rejects_out_of_scope_and_inactive_assessor(client, db_session):
    lead, engagement_id, criterion = scoped_context(client, db_session)
    outside = make_criterion(db_session, "outside")
    inactive = make_user(db_session, "inactive.assessor@example.test", "assessor")
    outsider = make_user(db_session, "unassigned.assessor@example.test", "assessor")
    inactive.is_active = False; db_session.commit()
    path = f"/api/engagements/{engagement_id}/assignments"
    for assessor_id, criterion_id in ((inactive.id, criterion.id), (outsider.id, criterion.id), (lead.id, outside.id)):
        response = client.put(path, headers=login_headers(client, lead.email), json=[{"criterion_id": criterion_id, "assessor_user_id": assessor_id}])
        assert response.status_code == 422
