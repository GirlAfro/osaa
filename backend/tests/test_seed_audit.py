import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.models import AuditLog, Base, Criterion, Engagement, EngagementMember, Evidence, User
from app.seed import seed_data
from app.security import verify_password
from app.services.audit import log


def test_seed_is_idempotent_and_keeps_outsider_outside_engagement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed_password = "TEST_ONLY_SEED_PASSWORD_NOT_REUSABLE"
    monkeypatch.setenv("OSAA_DEMO_PASSWORD", seed_password)
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    with Session(engine) as db, db.begin():
        seed_data(db)
        seed_data(db)

        assert db.scalar(select(func.count()).select_from(User)) == 4
        assert db.scalar(select(func.count()).select_from(Criterion)) == 3
        assert db.scalar(select(func.count()).select_from(Engagement)) == 1
        assert db.scalar(select(func.count()).select_from(EngagementMember)) == 2
        assert db.scalar(select(func.count()).select_from(Evidence)) == 3
        assert db.scalar(select(func.count()).select_from(AuditLog)) == 10

        outsider = db.scalar(select(User).where(User.email == "outsider@osaa.local"))
        assert outsider is not None
        assert verify_password(seed_password, outsider.password_hash)
        assert db.scalar(
            select(EngagementMember).where(EngagementMember.user_id == outsider.id)
        ) is None

    engine.dispose()


def test_audit_log_accepts_missing_object_id() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)

    with Session(engine) as db, db.begin():
        user = User(
            email="auditor@osaa.local",
            full_name="Fictional Auditor",
            password_hash="not-used-in-this-test",
            role="assessor",
        )
        db.add(user)
        db.flush()
        entry = log(db, user, "login", "session", method="password")
        db.flush()

        assert entry.object_id is None
        assert entry.details == {"method": "password"}

    engine.dispose()


def test_seed_main_refuses_production(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.seed import main

    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(RuntimeError, match="Refusing to seed demo users in production"):
        main()
