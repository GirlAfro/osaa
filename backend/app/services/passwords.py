from datetime import UTC, datetime
import secrets
import string

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import PasswordHistory, User
from app.security import hash_password, verify_password


def validate_password(password: str) -> None:
    if len(password) < settings.password_min_length or not any(char.isalpha() for char in password) or not any(char.isdigit() for char in password):
        raise ValueError(f"Password must be at least {settings.password_min_length} characters and contain a letter and a digit")


def generate_one_time_password() -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(16))
        if any(char.isalpha() for char in password) and any(char.isdigit() for char in password):
            return password


def password_reused(db: Session, user: User, password: str) -> bool:
    if verify_password(password, user.password_hash):
        return True
    history_limit = max(settings.password_history_count - 1, 0)
    history = db.scalars(select(PasswordHistory).where(PasswordHistory.user_id == user.id).order_by(PasswordHistory.id.desc()).limit(history_limit)).all()
    return any(verify_password(password, item.password_hash) for item in history)


def record_previous_password(db: Session, user: User) -> None:
    db.add(PasswordHistory(user_id=user.id, password_hash=user.password_hash))
    db.flush()
    history = db.scalars(select(PasswordHistory).where(PasswordHistory.user_id == user.id).order_by(PasswordHistory.id.desc())).all()
    history_limit = max(settings.password_history_count - 1, 0)
    for item in history[history_limit:]:
        db.delete(item)


def set_password(db: Session, user: User, password: str, *, must_change: bool) -> None:
    validate_password(password)
    if password_reused(db, user, password):
        raise ValueError("Password must not match one of the last 4 passwords")
    record_previous_password(db, user)
    user.password_hash = hash_password(password)
    user.password_changed_at = datetime.now(UTC)
    user.must_change_password = must_change
