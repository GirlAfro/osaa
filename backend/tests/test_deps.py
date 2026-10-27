from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.deps import get_membership, require_lead
from app.models import Engagement, EngagementMember, User


def test_membership_hides_missing_and_nonmember_engagements(
    db_session: Session,
    demo_users: dict[str, User],
) -> None:
    outsider = User(
        email="outsider@example.test",
        full_name="Test Outsider",
        password_hash="unused-test-hash",
        role="assessor",
    )
    db_session.add(outsider)
    engagement = Engagement(
        client_name="Fictional Client",
        location="Fictional Location",
        purpose="Test assessment",
        scope="Fictional scope",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=1),
        ai_consent=False,
        created_by=demo_users["admin"].id,
    )
    db_session.add(engagement)
    db_session.commit()

    for engagement_id, user in ((99999, demo_users["admin"]), (engagement.id, outsider)):
        with pytest.raises(HTTPException) as error:
            get_membership(db_session, engagement_id, user)
        assert error.value.status_code == 404


def test_require_lead_distinguishes_member_from_lead(
    db_session: Session,
    demo_users: dict[str, User],
) -> None:
    engagement = Engagement(
        client_name="Fictional Client",
        location="Fictional Location",
        purpose="Test assessment",
        scope="Fictional scope",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=1),
        ai_consent=False,
        created_by=demo_users["admin"].id,
    )
    db_session.add(engagement)
    db_session.flush()
    db_session.add_all(
        [
            EngagementMember(
                engagement_id=engagement.id,
                user_id=demo_users["admin"].id,
                role="lead",
            ),
            EngagementMember(
                engagement_id=engagement.id,
                user_id=demo_users["assessor"].id,
                role="assessor",
            ),
        ]
    )
    db_session.commit()

    assert require_lead(db_session, engagement.id, demo_users["admin"]).role == "lead"
    with pytest.raises(HTTPException) as error:
        require_lead(db_session, engagement.id, demo_users["assessor"])
    assert error.value.status_code == 403