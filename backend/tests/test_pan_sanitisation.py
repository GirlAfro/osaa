from datetime import date

from sqlalchemy import select

from app.models import AuditLog, Engagement, EngagementMember, User
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers


def test_supported_pan_formats_are_redacted_and_counted(
    client,
    db_session,
    demo_users,
) -> None:
    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.add(
        EngagementMember(
            engagement_id=engagement.id,
            user_id=demo_users["assessor"].id,
            role="assessor",
        )
    )
    db_session.commit()

    headers = login_headers(client, demo_users["assessor"].email)
    response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={
            "text": "Primary card: 4111-1111-1111-1111 and backup 5555555555554444. Keep this note intact.",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate_count"] == 2
    assert payload["sanitised_text"].count("[PAN_REDACTED]") == 2
    assert "4111-1111-1111-1111" not in payload["sanitised_text"]
    assert "5555555555554444" not in payload["sanitised_text"]
    assert "note intact" in payload["sanitised_text"].lower()
    assert payload["detector_version"]
    assert any("13" in item or "15" in item or "16" in item or "19" in item for item in payload["warnings"])


def test_multiple_occurrences_and_non_sensitive_text_are_preserved(
    client,
    db_session,
    demo_users,
) -> None:
    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.add(
        EngagementMember(
            engagement_id=engagement.id,
            user_id=demo_users["assessor"].id,
            role="assessor",
        )
    )
    db_session.commit()

    headers = login_headers(client, demo_users["assessor"].email)
    response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={
            "text": "First 4111 1111 1111 1111; second 4111 1111 1111 1111; normal text only.",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate_count"] == 2
    assert payload["sanitised_text"].count("[PAN_REDACTED]") == 2
    assert "normal text only" in payload["sanitised_text"].lower()


def test_invalid_or_uncertain_candidates_are_redacted_with_warning(
    client,
    db_session,
    demo_users,
) -> None:
    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.add(
        EngagementMember(
            engagement_id=engagement.id,
            user_id=demo_users["assessor"].id,
            role="assessor",
        )
    )
    db_session.commit()

    headers = login_headers(client, demo_users["assessor"].email)
    response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={"text": "Card number: 4111-1111-1111-1112"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["candidate_count"] == 1
    assert "[PAN_REDACTED]" in payload["sanitised_text"]
    assert "4111-1111-1111-1112" not in payload["sanitised_text"]
    assert any("uncertain" in warning.lower() for warning in payload["warnings"])


def test_empty_and_oversized_input_are_rejected(client, db_session, demo_users) -> None:
    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.add(
        EngagementMember(
            engagement_id=engagement.id,
            user_id=demo_users["assessor"].id,
            role="assessor",
        )
    )
    db_session.commit()

    headers = login_headers(client, demo_users["assessor"].email)

    empty_response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={"text": "   "},
    )
    assert empty_response.status_code == 422

    oversized_response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={"text": "x" * 20001},
    )
    assert oversized_response.status_code == 422


def test_unauthenticated_request_is_rejected(client, db_session, demo_users) -> None:
    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.commit()

    response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        json={"text": "4111-1111-1111-1111"},
    )

    assert response.status_code == 401


def test_cross_engagement_access_is_rejected(client, db_session, demo_users) -> None:
    outsider = User(
        email="outsider@example.test",
        full_name="Outsider",
        password_hash=hash_password(TEST_PASSWORD),
        role="assessor",
    )
    db_session.add(outsider)
    db_session.commit()

    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.commit()

    headers = login_headers(client, outsider.email)
    response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={"text": "4111-1111-1111-1111"},
    )

    assert response.status_code == 404


def test_raw_values_are_absent_from_response_and_audit_details(
    client,
    db_session,
    demo_users,
) -> None:
    engagement = Engagement(
        client_name="Synthetic client",
        location="London",
        purpose="Demo analytics",
        scope="Testing",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 3),
        ai_consent=False,
        status="active",
        created_by=demo_users["assessor"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.add(
        EngagementMember(
            engagement_id=engagement.id,
            user_id=demo_users["assessor"].id,
            role="assessor",
        )
    )
    db_session.commit()

    headers = login_headers(client, demo_users["assessor"].email)
    raw_value = "4111-1111-1111-1111"
    response = client.post(
        f"/api/engagements/{engagement.id}/sanitise",
        headers=headers,
        json={"text": f"Evidence: {raw_value}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert raw_value not in response.text
    assert raw_value not in str(body)

    log_entry = db_session.scalar(select(AuditLog).where(AuditLog.action == "pan_redact"))
    assert log_entry is not None
    assert raw_value not in str(log_entry.details)
