from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AIAnalysis, Criterion, EngagementScope, Evidence, Finding
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def make_user(db_session, email: str, role: str = "lead_assessor"):
    from app.models import User

    user = User(email=email, full_name=email.split("@", 1)[0], password_hash=hash_password(TEST_PASSWORD), role=role)
    db_session.add(user)
    db_session.commit()
    return user


def make_engagement(client, lead) -> int:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead.email),
        json={
            "lead_user_id": lead.id,
            "client_name": "Findings test",
            "location": "London",
            "purpose": "Findings",
            "scope": "Synthetic scope",
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
            "ai_consent": False,
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def make_criterion(db_session, suffix: str) -> Criterion:
    criterion = Criterion(
        requirement_id=f"REQ-{suffix}",
        title=f"Criterion {suffix}",
        assessment_question="Is the control implemented?",
    )
    db_session.add(criterion)
    db_session.commit()
    return criterion


def add_scope(db_session, engagement_id: int, criterion_id: int, lead_id: int) -> None:
    db_session.add(EngagementScope(engagement_id=engagement_id, criterion_id=criterion_id, added_by=lead_id))
    db_session.commit()


def make_analysis(db_session, engagement_id: int, criterion_id: int, user_id: int, status: str = "COMPLETED") -> AIAnalysis:
    analysis = AIAnalysis(
        engagement_id=engagement_id,
        criterion_id=criterion_id,
        evidence_ids=[],
        input_hashes={},
        provider="mock",
        model="mock",
        prompt_version="test",
        requested_by=user_id,
        requested_at=datetime.now(UTC),
        completed_at=datetime.now(UTC) if status == "COMPLETED" else None,
        status=status,
        output_json={"rationale": "The control is implemented."},
    )
    db_session.add(analysis)
    db_session.commit()
    return analysis


def make_finding_context(client, db_session):
    lead = make_user(db_session, "findings.lead@example.test")
    engagement_id = make_engagement(client, lead)
    criterion = make_criterion(db_session, str(engagement_id))
    add_scope(db_session, engagement_id, criterion.id, lead.id)
    return lead, engagement_id, criterion


def create_finding(client, lead, engagement_id: int, criterion_id: int, source_analysis_id: int | None = None):
    payload = {"criterion_id": criterion_id}
    if source_analysis_id is not None:
        payload["source_analysis_id"] = source_analysis_id
    return client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=login_headers(client, lead.email),
        json=payload,
    )


def test_completed_analysis_creates_ai_suggestion_without_result(client, db_session) -> None:
    # FR-28/NFR-14: AI can suggest narrative but never sets the result.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    analysis = make_analysis(db_session, engagement_id, criterion.id, lead.id)
    response = create_finding(client, lead, engagement_id, criterion.id, analysis.id)
    assert response.status_code == 201
    assert response.json()["result"] is None
    assert response.json()["text_source"] == "AI_SUGGESTION"
    assert response.json()["narrative"] == "The control is implemented."
    assert response.json()["current_version"] == 1


def test_analysis_from_other_engagement_or_criterion_is_rejected(client, db_session) -> None:
    # FR-29: an AI suggestion must match the finding engagement and criterion.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    other_engagement = make_engagement(client, lead)
    other_analysis = make_analysis(db_session, other_engagement, criterion.id, lead.id)
    assert create_finding(client, lead, engagement_id, criterion.id, other_analysis.id).status_code == 409
    other_criterion = make_criterion(db_session, "other")
    other_analysis = make_analysis(db_session, engagement_id, other_criterion.id, lead.id)
    assert create_finding(client, lead, engagement_id, criterion.id, other_analysis.id).status_code == 409


def test_failed_analysis_is_rejected(client, db_session) -> None:
    # FR-29: only completed AI analyses can seed findings.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    analysis = make_analysis(db_session, engagement_id, criterion.id, lead.id, "FAILED")
    assert create_finding(client, lead, engagement_id, criterion.id, analysis.id).status_code == 409


def test_nonmember_cannot_create_finding(client, db_session) -> None:
    # FR-29: engagement membership is checked before finding access.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    outsider = make_user(db_session, "findings.outsider@example.test", "assessor")
    response = create_finding(client, outsider, engagement_id, criterion.id)
    assert response.status_code == 404


def test_out_of_scope_criterion_cannot_create_finding(client, db_session) -> None:
    # FR-29: findings must use an in-scope criterion.
    lead, engagement_id, _ = make_finding_context(client, db_session)
    criterion = make_criterion(db_session, "out")
    assert create_finding(client, lead, engagement_id, criterion.id).status_code == 422


def test_unapproved_or_foreign_evidence_cannot_be_linked(client, db_session) -> None:
    # FR-30: only approved evidence from this engagement may be linked.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    unapproved = Evidence(
        engagement_id=engagement_id, criterion_id=criterion.id, type="document", title="Pending",
        collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_PENDING",
    )
    other_engagement = make_engagement(client, lead)
    foreign = Evidence(
        engagement_id=other_engagement, criterion_id=criterion.id, type="document", title="Foreign",
        collected_at=datetime.now(UTC), collected_by=lead.id, status="SANITISATION_APPROVED",
    )
    db_session.add_all([unapproved, foreign])
    db_session.commit()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    headers = login_headers(client, lead.email)
    assert client.patch(path, headers=headers, json={"evidence_ids": [unapproved.id]}).status_code == 409
    assert client.patch(path, headers=headers, json={"evidence_ids": [foreign.id]}).status_code == 409


def test_submitted_or_approved_finding_cannot_be_edited(client, db_session) -> None:
    # FR-30: submitted and approved findings are immutable in this part.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    item = db_session.get(Finding, finding["id"])
    for status in ("SUBMITTED", "APPROVED"):
        item.status = status
        db_session.commit()
        response = client.patch(
            f"/api/engagements/{engagement_id}/findings/{item.id}",
            headers=login_headers(client, lead.email),
            json={"narrative": "Changed"},
        )
        assert response.status_code == 409


def test_editing_returned_finding_returns_it_to_draft(client, db_session) -> None:
    # FR-30: saving a returned finding reopens it as draft.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    item = db_session.get(Finding, finding["id"])
    item.status = "RETURNED"
    db_session.commit()
    response = client.patch(
        f"/api/engagements/{engagement_id}/findings/{item.id}",
        headers=login_headers(client, lead.email),
        json={"narrative": "Updated narrative"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "DRAFT"


def test_submit_requires_result_narrative_and_evidence(client, db_session) -> None:
    # FR-31: normal findings require result, narrative, and approved evidence.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    headers = login_headers(client, lead.email)
    for patch in ({}, {"result": "IN_PLACE"}, {"narrative": "Narrative"}):
        finding = create_finding(client, lead, engagement_id, criterion.id).json()
        path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
        if patch:
            assert client.patch(path, headers=headers, json=patch).status_code == 200
        assert client.post(f"{path}/submit", headers=headers).status_code == 422


def test_not_tested_finding_can_submit_without_evidence(client, db_session) -> None:
    # FR-31: NOT_TESTED is the only result that needs no evidence.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    headers = login_headers(client, lead.email)
    assert client.patch(path, headers=headers, json={"result": "NOT_TESTED", "narrative": "Not tested"}).status_code == 200
    assert client.post(f"{path}/submit", headers=headers).status_code == 200


def test_finding_versions_accumulate_and_pan_is_masked(client, db_session) -> None:
    # NFR-07: finding text is PAN-masked and every save is versioned.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    response = client.patch(
        path,
        headers=login_headers(client, lead.email),
        json={"narrative": "Card number 4111 1111 1111 1111 was observed."},
    )
    assert response.status_code == 200
    assert "4111" not in response.json()["narrative"]
    versions = client.get(f"{path}/versions", headers=login_headers(client, lead.email))
    assert versions.status_code == 200
    assert [item["version"] for item in versions.json()] == [1, 2]


def test_findings_have_no_delete_or_client_timestamp_routes(client, db_session) -> None:
    # NFR-14: finding timestamps are server-controlled and findings have no delete route.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    response = client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=login_headers(client, lead.email),
        json={"criterion_id": criterion.id, "created_at": "2026-01-01T00:00:00Z"},
    )
    assert response.status_code == 422
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    timestamp_response = client.patch(
        f"/api/engagements/{engagement_id}/findings/{finding['id']}",
        headers=login_headers(client, lead.email),
        json={"updated_at": "2026-01-01T00:00:00Z"},
    )
    assert timestamp_response.status_code == 422
    delete_response = client.delete(
        f"/api/engagements/{engagement_id}/findings/{finding['id']}",
        headers=login_headers(client, lead.email),
    )
    assert delete_response.status_code == 405
