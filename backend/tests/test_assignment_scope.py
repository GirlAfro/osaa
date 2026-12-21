"""FR-07, FR-08 and FR-26: assignment inputs come from persisted engagement scope."""

import pytest

from app.models import Finding, FindingVersion
from conftest import login_headers
from test_scope import add_criteria, create_engagement
from test_workpapers import create_finding


@pytest.fixture
def team(client, db_session, lead_assessor):
    engagement_id = create_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
    criteria = add_criteria(db_session, 4)
    for row, number in zip(criteria, ["1.1.1", "1.1.2", "1.2.1", "1.2.10"]):
        row.requirement_id = number
    db_session.commit()
    return engagement_id, headers, [row.id for row in criteria]


def save(client, team, ids):
    engagement_id, headers, _ = team
    response = client.put(
        f"/api/engagements/{engagement_id}/scope", headers=headers, json={"criterion_ids": ids}
    )
    assert response.status_code == 200
    return [row["id"] for row in response.json()]


def read(client, team):
    engagement_id, headers, _ = team
    response = client.get(f"/api/engagements/{engagement_id}/scope", headers=headers)
    assert response.status_code == 200
    return [row["id"] for row in response.json()]


def assign(client, team, ids, user_id):
    engagement_id, headers, _ = team
    return client.put(
        f"/api/engagements/{engagement_id}/assignments",
        headers=headers,
        json=[{"criterion_id": key, "assessor_user_id": user_id} for key in ids],
    )


def test_three_selected_criteria_survive_fresh_scope_read(client, team):
    ids = team[2][:3]
    save(client, team, ids)
    assert read(client, team) == ids


def test_saved_scope_includes_new_criterion_immediately(client, team):
    ids = team[2]
    save(client, team, ids[:2])
    assert save(client, team, ids[:3]) == ids[:3]


def test_removed_criterion_absent_from_assignment_choices(client, team):
    ids = team[2]
    save(client, team, ids)
    save(client, team, ids[1:])
    assert read(client, team) == ids[1:]


def test_empty_scope_does_not_expand_to_catalogue(client, team):
    save(client, team, team[2])
    save(client, team, [])
    assert read(client, team) == []


def test_other_engagement_scope_cannot_authorise_assignment(client, team, lead_assessor):
    other = create_engagement(client, lead_assessor)
    ids = team[2][:1]
    save(client, (other, team[1], ids), ids)
    assert assign(client, team, ids, lead_assessor.id).status_code == 422
    assert read(client, team) == []


def test_invalid_replacement_preserves_valid_assignment(client, team, lead_assessor):
    engagement_id, headers, ids = team
    save(client, team, ids[:1])
    assert assign(client, team, ids[:1], lead_assessor.id).status_code == 200
    assert assign(client, team, ids[:2], lead_assessor.id).status_code == 422
    response = client.get(f"/api/engagements/{engagement_id}/assignments", headers=headers)
    assert response.status_code == 200
    assert [row["criterion_id"] for row in response.json()] == ids[:1]


def test_removed_criterion_cannot_be_reassigned(client, team, lead_assessor):
    ids = team[2][:1]
    save(client, team, ids)
    assert assign(client, team, ids, lead_assessor.id).status_code == 200
    save(client, team, [])
    assert assign(client, team, ids, lead_assessor.id).status_code == 422


@pytest.mark.parametrize("view", ["assignments", "my-workpapers"])
def test_active_rows_follow_saved_scope_only(client, team, lead_assessor, view):
    engagement_id, headers, ids = team
    path = f"/api/engagements/{engagement_id}/{view}"
    save(client, team, ids[:3])
    assert assign(client, team, ids[:3], lead_assessor.id).status_code == 200
    other = create_engagement(client, lead_assessor)
    save(client, (other, headers, ids), ids)
    for selected in (ids[:3], ids[1:3], [], ids[:3]):
        save(client, team, selected)
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        assert [row["criterion_id"] for row in response.json()] == selected


def test_scope_removal_preserves_workpaper_and_version(client, db_session, team, lead_assessor):
    engagement_id, _, ids = team
    save(client, team, ids[:1])
    response = create_finding(client, lead_assessor, engagement_id, ids[0])
    assert response.status_code == 201
    finding_id = response.json()["id"]
    versions = db_session.query(FindingVersion).filter_by(finding_id=finding_id)
    assert versions.count() == 1
    save(client, team, [])
    db_session.expire_all()
    assert db_session.get(Finding, finding_id) is not None
    assert versions.count() == 1
