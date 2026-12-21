import json
from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AIAnalysis, AIChatMessage, Criterion, EngagementScope, Evidence, Finding, FindingVersion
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
    # FR-28: isolate each invalid submission from the previous draft.
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    headers = login_headers(client, lead.email)
    for patch in ({}, {"result": "IN_PLACE"}, {"narrative": "Narrative"},
                  {"result": "IN_PLACE", "narrative": "Missing evidence"}):
        if patch:
            criterion = make_criterion(db_session, "-".join(patch))
            add_scope(db_session, engagement_id, criterion.id, lead.id)
        created = create_finding(client, lead, engagement_id, criterion.id)
        assert created.status_code == 201
        finding = created.json()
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


def test_duplicate_workpaper_creation_is_rejected_without_replacing_existing(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    first = create_finding(client, lead, engagement_id, criterion.id)
    second = create_finding(client, lead, engagement_id, criterion.id)
    assert first.status_code == 201
    assert second.status_code == 409
    assert db_session.query(Finding).filter_by(engagement_id=engagement_id, criterion_id=criterion.id).count() == 1


def test_assessor_and_lead_retrieve_the_same_current_finding(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    assessor = make_user(db_session, "findings.retrieval.assessor@example.test", "assessor")
    lead_headers = login_headers(client, lead.email)
    assert client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=lead_headers,
        json={"user_id": assessor.id, "role": "assessor"},
    ).status_code == 201
    assert client.put(
        f"/api/engagements/{engagement_id}/assignments",
        headers=lead_headers,
        json=[{"criterion_id": criterion.id, "assessor_user_id": assessor.id}],
    ).status_code == 200
    created = client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=login_headers(client, assessor.email),
        json={"criterion_id": criterion.id, "result": "NOT_TESTED", "narrative": "Assessor narrative"},
    )
    assert created.status_code == 201
    assessor_item = client.get(
        f"/api/engagements/{engagement_id}/findings", headers=login_headers(client, assessor.email)
    ).json()[0]
    lead_item = client.get(f"/api/engagements/{engagement_id}/findings", headers=lead_headers).json()[0]
    my_workpaper = client.get(
        f"/api/engagements/{engagement_id}/my-workpapers", headers=login_headers(client, assessor.email)
    ).json()[0]
    assert (assessor_item["id"], assessor_item["current_version"]) == (lead_item["id"], lead_item["current_version"])
    assert my_workpaper["status"] == assessor_item["status"]


def test_chat_draft_narrative_fallback_and_explicit_edit_are_persisted(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    draft = AIChatMessage(
        engagement_id=engagement_id,
        user_id=lead.id,
        criterion_id=criterion.id,
        role="assistant",
        mode="draft_workpaper",
        content=json.dumps({
            "procedures": [],
            "narrative": "AI narrative",
            "suggested_result": "NOT_TESTED",
            "justification": "",
            "gaps": [],
        }),
        status="OK",
        prompt_version="test",
        model="mock",
    )
    db_session.add(draft)
    db_session.commit()
    path = f"/api/engagements/{engagement_id}/findings"
    fallback = client.post(path, headers=login_headers(client, lead.email), json={
        "criterion_id": criterion.id,
        "source_chat_message_id": draft.id,
    })
    assert fallback.status_code == 201
    assert fallback.json()["narrative"] == "AI narrative"
    assert fallback.json()["text_source"] == "AI_SUGGESTION"
    edited = client.patch(
        f"{path}/{fallback.json()['id']}",
        headers=login_headers(client, lead.email),
        json={"narrative": "Assessor edit"},
    )
    assert edited.status_code == 200
    assert edited.json()["narrative"] == "Assessor edit"
    assert edited.json()["text_source"] == "AI_SUGGESTION_EDITED"


def test_complete_workpaper_fields_and_procedure_evidence_are_versioned(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    evidence = Evidence(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        type="document",
        title="Approved evidence",
        collected_at=datetime.now(UTC),
        collected_by=lead.id,
        status="SANITISATION_APPROVED",
    )
    db_session.add(evidence)
    db_session.commit()
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    response = client.patch(path, headers=login_headers(client, lead.email), json={
        "result": "NOT_TESTED",
        "narrative": "Narrative",
        "notes": "Notes",
        "justification": "Justification",
        "procedures": [{"procedure_ref": "1.1", "response": "Checked", "evidence_ids": [evidence.id]}],
        "evidence_ids": [evidence.id],
    })
    assert response.status_code == 200
    body = response.json()
    assert (body["result"], body["narrative"], body["notes"], body["justification"]) == (
        "NOT_TESTED", "Narrative", "Notes", "Justification"
    )
    assert body["evidence_ids"] == [evidence.id]
    assert body["procedures"][0]["evidence_ids"] == [evidence.id]
    versions = client.get(f"{path}/versions", headers=login_headers(client, lead.email)).json()
    assert versions[-1]["narrative"] == "Narrative"
    assert versions[-1]["notes"] == "Notes"


def test_returned_workpaper_can_be_revised_and_resubmitted(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    finding = create_finding(client, lead, engagement_id, criterion.id).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    headers = login_headers(client, lead.email)
    assert client.patch(path, headers=headers, json={"result": "NOT_TESTED", "narrative": "Initial"}).status_code == 200
    assert client.post(f"{path}/submit", headers=headers).status_code == 200
    assert client.post(f"{path}/return", headers=headers, json={"comment": "Revise"}).status_code == 200
    revised = client.patch(path, headers=headers, json={"narrative": "Revised"})
    assert revised.status_code == 200 and revised.json()["status"] == "DRAFT"
    submitted = client.post(f"{path}/submit", headers=headers)
    assert submitted.status_code == 200 and submitted.json()["status"] == "SUBMITTED"


def test_submission_targets_requested_duplicate_id_and_preserves_history(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    first = create_finding(client, lead, engagement_id, criterion.id).json()
    second = Finding(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        result="NOT_TESTED",
        narrative="Second record",
        status="DRAFT",
        text_source="MANUAL",
        current_version=1,
        created_by=lead.id,
    )
    db_session.add(second)
    db_session.flush()
    db_session.add(FindingVersion(
        finding_id=second.id,
        version=1,
        result=second.result,
        narrative=second.narrative,
        text_source=second.text_source,
        evidence_ids=[],
        changed_by=lead.id,
    ))
    db_session.commit()
    path = f"/api/engagements/{engagement_id}/findings/{second.id}"
    response = client.post(f"{path}/submit", headers=login_headers(client, lead.email))
    assert response.status_code == 200 and response.json()["id"] == second.id
    assert db_session.get(Finding, first["id"]).status == "DRAFT"
    assert len(client.get(f"{path}/versions", headers=login_headers(client, lead.email)).json()) == 1


def test_existing_approved_duplicate_is_preferred_but_other_id_remains_retrievable(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    first = create_finding(client, lead, engagement_id, criterion.id).json()
    approved = db_session.get(Finding, first["id"])
    approved.status = "APPROVED"
    db_session.commit()
    duplicate = Finding(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        result="NOT_TESTED",
        narrative="Legacy duplicate",
        status="DRAFT",
        text_source="MANUAL",
        current_version=1,
        created_by=lead.id,
    )
    db_session.add(duplicate)
    db_session.commit()
    assert client.put(
        f"/api/engagements/{engagement_id}/assignments",
        headers=login_headers(client, lead.email),
        json=[{"criterion_id": criterion.id, "assessor_user_id": lead.id}],
    ).status_code == 200
    my_workpaper = client.get(
        f"/api/engagements/{engagement_id}/my-workpapers", headers=login_headers(client, lead.email)
    ).json()[0]
    duplicate_response = client.get(
        f"/api/engagements/{engagement_id}/findings/{duplicate.id}",
        headers=login_headers(client, lead.email),
    )
    # My Workpapers opens editable work. The approved record remains retrievable.
    assert my_workpaper["status"] == "DRAFT"
    historical = client.get(
        f"/api/engagements/{engagement_id}/findings/{approved.id}",
        headers=login_headers(client, lead.email),
    )
    assert historical.status_code == 200
    assert historical.json()["status"] == "APPROVED"
    assert duplicate_response.status_code == 200 and duplicate_response.json()["id"] == duplicate.id


def test_submitted_duplicate_rows_remain_visible_to_review_retrieval(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    approved = create_finding(client, lead, engagement_id, criterion.id).json()
    db_session.get(Finding, approved["id"]).status = "APPROVED"
    submitted = Finding(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        result="NOT_TESTED",
        narrative="Submitted duplicate",
        status="SUBMITTED",
        text_source="MANUAL",
        current_version=1,
        created_by=lead.id,
        submitted_by=lead.id,
        submitted_at=datetime.now(UTC),
    )
    db_session.add(submitted)
    db_session.commit()
    rows = client.get(
        f"/api/engagements/{engagement_id}/findings",
        headers=login_headers(client, lead.email),
    ).json()
    by_id = {row["id"]: row for row in rows}
    assert by_id[approved["id"]]["status"] == "APPROVED"
    assert by_id[submitted.id]["status"] == "SUBMITTED"


def test_findings_are_engagement_isolated(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    other_lead = make_user(db_session, "findings.isolation.other@example.test")
    other_engagement = make_engagement(client, other_lead)
    other_criterion = make_criterion(db_session, "isolation-other")
    add_scope(db_session, other_engagement, other_criterion.id, other_lead.id)
    create_finding(client, lead, engagement_id, criterion.id)
    create_finding(client, other_lead, other_engagement, other_criterion.id)
    response = client.get(
        f"/api/engagements/{other_engagement}/findings",
        headers=login_headers(client, other_lead.email),
    )
    assert response.status_code == 200
    assert all(row["engagement_id"] == other_engagement for row in response.json())


def test_assessor_cannot_approve_or_return_and_lead_can_approve(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    assessor = make_user(db_session, "findings.review.assessor@example.test", "assessor")
    lead_headers = login_headers(client, lead.email)
    assert client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=lead_headers,
        json={"user_id": assessor.id, "role": "assessor"},
    ).status_code == 201
    assert client.put(
        f"/api/engagements/{engagement_id}/assignments",
        headers=lead_headers,
        json=[{"criterion_id": criterion.id, "assessor_user_id": assessor.id}],
    ).status_code == 200
    assessor_headers = login_headers(client, assessor.email)
    finding = client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=assessor_headers,
        json={"criterion_id": criterion.id, "result": "NOT_TESTED", "narrative": "Submitted"},
    ).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    assert client.post(f"{path}/submit", headers=assessor_headers).status_code == 200
    assert client.post(f"{path}/approve", headers=assessor_headers).status_code == 403
    assert client.post(f"{path}/return", headers=assessor_headers, json={"comment": "Revise"}).status_code == 403
    approved = client.post(f"{path}/approve", headers=lead_headers)
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVED"


def test_lead_return_requires_comment_and_stores_it(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    assessor = make_user(db_session, "findings.return.assessor@example.test", "assessor")
    lead_headers = login_headers(client, lead.email)
    assert client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=lead_headers,
        json={"user_id": assessor.id, "role": "assessor"},
    ).status_code == 201
    assert client.put(
        f"/api/engagements/{engagement_id}/assignments",
        headers=lead_headers,
        json=[{"criterion_id": criterion.id, "assessor_user_id": assessor.id}],
    ).status_code == 200
    assessor_headers = login_headers(client, assessor.email)
    finding = client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=assessor_headers,
        json={"criterion_id": criterion.id, "result": "NOT_TESTED", "narrative": "Submitted"},
    ).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    assert client.post(f"{path}/submit", headers=assessor_headers).status_code == 200
    assert client.post(f"{path}/return", headers=lead_headers, json={"comment": ""}).status_code == 422
    returned = client.post(f"{path}/return", headers=lead_headers, json={"comment": "Please revise"})
    assert returned.status_code == 200
    assert returned.json()["status"] == "RETURNED"
    assert returned.json()["review_comment"] == "Please revise"


def test_assigned_workpaper_status_reports_returned_finding(client, db_session):
    lead, engagement_id, criterion = make_finding_context(client, db_session)
    assessor = make_user(db_session, "findings.returned.visibility@example.test", "assessor")
    lead_headers = login_headers(client, lead.email)
    assessor_headers = login_headers(client, assessor.email)
    assert client.post(
        f"/api/engagements/{engagement_id}/members",
        headers=lead_headers,
        json={"user_id": assessor.id, "role": "assessor"},
    ).status_code == 201
    assert client.put(
        f"/api/engagements/{engagement_id}/assignments",
        headers=lead_headers,
        json=[{"criterion_id": criterion.id, "assessor_user_id": assessor.id}],
    ).status_code == 200
    finding = client.post(
        f"/api/engagements/{engagement_id}/findings",
        headers=assessor_headers,
        json={"criterion_id": criterion.id, "result": "NOT_TESTED", "narrative": "Returned"},
    ).json()
    path = f"/api/engagements/{engagement_id}/findings/{finding['id']}"
    assert client.post(f"{path}/submit", headers=assessor_headers).status_code == 200
    assert client.post(f"{path}/return", headers=lead_headers, json={"comment": "Revise"}).status_code == 200
    db_session.add(Finding(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        result="NOT_TESTED",
        narrative="Approved duplicate",
        status="APPROVED",
        text_source="MANUAL",
        current_version=1,
        created_by=lead.id,
    ))
    db_session.commit()
    rows = client.get(
        f"/api/engagements/{engagement_id}/my-workpapers",
        headers=assessor_headers,
    ).json()
    assert rows[0]["status"] == "RETURNED"
