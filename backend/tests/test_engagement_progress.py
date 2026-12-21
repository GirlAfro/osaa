from datetime import datetime, timezone

from app.models import Criterion, EngagementMember, EngagementScope
from conftest import login_headers
from test_findings import make_engagement, make_user


def criterion(db_session, code="6.1"):
    item = Criterion(requirement_id=code, title="Progress criterion", assessment_question="Question")
    db_session.add(item); db_session.commit()
    return item


def consent_payload():
    return {"consent_date": datetime.now(timezone.utc).isoformat(), "given_by_name": "Lead", "given_by_role": "Lead assessor", "scope_of_ai_use": "Testing"}


def test_empty_engagement_progress_starts_at_consent(client, db_session, lead_assessor):
    engagement_id = make_engagement(client, lead_assessor)
    response = client.get(f"/api/engagements/{engagement_id}/progress", headers=login_headers(client, lead_assessor.email))
    assert response.status_code == 200
    assert response.json()["current_step"] == "consent"
    assert [step["key"] for step in response.json()["steps"]] == ["created", "consent", "scope", "team", "evidence", "workpapers", "review", "report"]


def test_empty_engagement_has_no_assessment_activity(client, db_session, lead_assessor):
    # FR-05: creation alone leaves the engagement planned.
    engagement_id = make_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
    response = client.get(f"/api/engagements/{engagement_id}/progress", headers=headers)
    assert response.status_code == 200
    states = {step["key"]: step["state"] for step in response.json()["steps"]}
    assert states["scope"] == states["evidence"] == "upcoming"


def test_first_scoped_criterion_signals_activity_before_consent(client, db_session, lead_assessor):
    # FR-05: the current workflow step alone cannot determine the list badge.
    engagement_id = make_engagement(client, lead_assessor)
    item = criterion(db_session)
    db_session.add(EngagementScope(
        engagement_id=engagement_id, criterion_id=item.id, added_by=lead_assessor.id
    ))
    db_session.commit()
    headers = login_headers(client, lead_assessor.email)
    response = client.get(f"/api/engagements/{engagement_id}/progress", headers=headers)
    assert response.status_code == 200
    states = {step["key"]: step["state"] for step in response.json()["steps"]}
    assert states["consent"] == "current"
    assert states["scope"] == "done"
    assert states["evidence"] == "upcoming"


def test_progress_after_consent_scope_and_assignment(client, db_session, lead_assessor):
    engagement_id = make_engagement(client, lead_assessor)
    assessor = make_user(db_session, "progress.assessor@example.test", "assessor")
    item = criterion(db_session)
    db_session.add(EngagementScope(engagement_id=engagement_id, criterion_id=item.id, added_by=lead_assessor.id)); db_session.commit()
    lead_headers = login_headers(client, lead_assessor.email)
    assert client.post(f"/api/engagements/{engagement_id}/ai-consent", headers=lead_headers, json=consent_payload()).status_code == 201
    assert client.post(f"/api/engagements/{engagement_id}/members", headers=lead_headers, json={"user_id": assessor.id, "role": "assessor"}).status_code == 201
    assert client.put(f"/api/engagements/{engagement_id}/assignments", headers=lead_headers, json=[{"criterion_id": item.id, "assessor_user_id": assessor.id}]).status_code == 200
    progress = client.get(f"/api/engagements/{engagement_id}/progress", headers=login_headers(client, assessor.email))
    assert progress.status_code == 200
    states = {step["key"]: step["state"] for step in progress.json()["steps"]}
    assert states["created"] == states["consent"] == states["scope"] == states["team"] == "done"
    assert progress.json()["current_step"] == "evidence"


def test_non_member_cannot_read_progress(client, lead_assessor, demo_users):
    engagement_id = make_engagement(client, lead_assessor)
    response = client.get(f"/api/engagements/{engagement_id}/progress", headers=login_headers(client, demo_users["assessor"].email))
    assert response.status_code == 403


def test_overview_consent_history_returns_latest_decision_first(client, lead_assessor):
    # FR-06, FR-27: the overview uses the newest decision, including withdrawal.
    engagement_id = make_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
    path = f"/api/engagements/{engagement_id}/ai-consent"
    assert client.get(path, headers=headers).json() == []
    for withdrawn in (False, True, False):
        payload = {**consent_payload(), "withdrawn": withdrawn}
        saved = client.post(path, headers=headers, json=payload)
        assert saved.status_code == 201
        latest = client.get(path, headers=headers).json()[0]
        assert latest["id"] == saved.json()["id"]
        assert latest["withdrawn"] == withdrawn


def test_overview_scope_activity_before_workpaper_submission(client, db_session, lead_assessor):
    # FR-05: scope changes must be visible even before the first assignment.
    engagement_id = make_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
    path = f"/api/engagements/{engagement_id}/scope"
    assert client.get(path, headers=headers).json() == []
    first = criterion(db_session, "1.1.1")
    second = criterion(db_session, "1.1.2")
    ids = [first.id, second.id]
    saved = client.put(path, headers=headers, json={"criterion_ids": ids})
    assert saved.status_code == 200
    assert [row["id"] for row in client.get(path, headers=headers).json()] == ids
