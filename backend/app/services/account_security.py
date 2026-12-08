from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import User
from app.services.audit import log


def login_age(user: User, now: datetime) -> datetime:
    value = user.last_login_at or user.created_at
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def disable_inactive_user(db: Session, user: User, now: datetime) -> bool:
    if user.is_active and login_age(user, now) < now - timedelta(days=settings.inactive_disable_days):
        user.is_active = False
        log(db, user, "user_disabled_inactive", "user", str(user.id))
        return True
    return False


def disable_inactive_users(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    count = 0
    for user in db.scalars(select(User).where(User.is_active.is_(True))).all():
        count += int(disable_inactive_user(db, user, now))
    db.commit()
    return count
