from pathlib import Path

from sqlalchemy import select

from app.models import AuditLog, Criterion, EngagementMember, User
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def create_engagement(client, lead_assessor) -> int:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json={
            "lead_user_id": lead_assessor.id,
            "client_name": "Scope test",
            "location": "London",
            "purpose": "Scope",
            "scope": "Synthetic",
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def add_criteria(db_session, count: int = 2) -> list[Criterion]:
    criteria = [
        Criterion(
            requirement_id=f"6.{index}",
            title=f"Criterion {index}",
            assessment_question=f"Question {index}",
        )
        for index in range(1, count + 1)
    ]
    db_session.add_all(criteria)
    db_session.commit()
    return criteria


def test_lead_can_replace_and_read_scope_and_audit_event_exists(client, db_session, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    first, second = add_criteria(db_session)
    headers = login_headers(client, lead_assessor.email)

    updated = client.put(
        f"/api/engagements/{engagement_id}/scope",
        headers=headers,
        json={"criterion_ids": [first.id, second.id]},
    )
    read = client.get(f"/api/engagements/{engagement_id}/scope", headers=headers)

    assert updated.status_code == 200
    assert [item["id"] for item in updated.json()] == [first.id, second.id]
    assert read.status_code == 200
    assert [item["id"] for item in read.json()] == [first.id, second.id]
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "scope_updated")) is not None


def test_criteria_list_returns_requirement_text(client, db_session, demo_users):
    criterion = Criterion(
        requirement_id="6.3",
        title="Test criterion",
        requirement_text="Requirement text for testing",
        assessment_question="Testing procedure",
    )
    db_session.add(criterion)
    db_session.commit()

    response = client.get(
        "/api/criteria",
        headers=login_headers(client, demo_users["admin"].email),
    )

    assert response.status_code == 200
    assert response.json()[0]["requirement_text"] == "Requirement text for testing"


def test_scope_replacement_handles_overlapping_existing_criteria(client, db_session, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    first, second, third = add_criteria(db_session, 3)
    headers = login_headers(client, lead_assessor.email)

    initial = client.put(
        f"/api/engagements/{engagement_id}/scope",
        headers=headers,
        json={"criterion_ids": [first.id, second.id]},
    )
    expanded = client.put(
        f"/api/engagements/{engagement_id}/scope",
        headers=headers,
        json={"criterion_ids": [first.id, second.id, third.id]},
    )
    expanded_scope = client.get(f"/api/engagements/{engagement_id}/scope", headers=headers)
    reduced = client.put(
        f"/api/engagements/{engagement_id}/scope",
        headers=headers,
        json={"criterion_ids": [third.id]},
    )
    reduced_scope = client.get(f"/api/engagements/{engagement_id}/scope", headers=headers)

    assert initial.status_code == 200
    assert expanded.status_code == 200
    assert [item["id"] for item in expanded_scope.json()] == [first.id, second.id, third.id]
    assert reduced.status_code == 200
    assert [item["id"] for item in reduced_scope.json()] == [third.id]


def test_scope_access_and_unknown_criterion_rules(client, db_session, demo_users, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    criterion = add_criteria(db_session, 1)[0]
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=demo_users["assessor"].id, role="assessor"))
    outsider = User(
        email="scope.outsider@example.test",
        full_name="Scope Outsider",
        password_hash=hash_password(TEST_PASSWORD),
        role="assessor",
    )
    db_session.add(outsider)
    db_session.commit()

    assessor_headers = login_headers(client, demo_users["assessor"].email)
    admin_headers = login_headers(client, demo_users["admin"].email)
    lead_headers = login_headers(client, lead_assessor.email)
    assert client.put(f"/api/engagements/{engagement_id}/scope", headers=assessor_headers, json={"criterion_ids": [criterion.id]}).status_code == 403
    assert client.get(f"/api/engagements/{engagement_id}/scope", headers=login_headers(client, outsider.email)).status_code == 404
    assert client.get(f"/api/engagements/{engagement_id}/scope", headers=admin_headers).status_code == 404
    assert client.put(f"/api/engagements/{engagement_id}/scope", headers=lead_headers, json={"criterion_ids": [99999]}).status_code == 422


def test_upload_with_out_of_scope_criterion_returns_422(client, db_session, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    criterion = add_criteria(db_session, 1)[0]
    response = client.post(
        f"/api/engagements/{engagement_id}/evidence",
        headers=login_headers(client, lead_assessor.email),
        data={"criterion_id": str(criterion.id)},
        files={"file": ("evidence.png", (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes(), "image/png")},
    )
    assert response.status_code == 422
