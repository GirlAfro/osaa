from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def log(
    db: Session,
    user: User,
    action: str,
    object_type: str,
    object_id: str | None = None,
    engagement_id: int | None = None,
    **details: Any,
) -> AuditLog:
    if engagement_id is not None:
        details.setdefault("engagement_id", engagement_id)
    entry = AuditLog(
        user_id=user.id,
        engagement_id=engagement_id,
        action=action,
        object_type=object_type,
        object_id=object_id,
        details=details,
    )
    db.add(entry)
    return entry
