from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AuditLog, User
from app.services.masking import sanitize_pan_candidates


DROP_KEYS = ("content", "message", "password", "secret", "text", "narrative", "notes", "quote", "comment")
SAFE_SUFFIXES = ("id", "ids", "length", "count", "type", "types")


def _is_sensitive_key(key: object) -> bool:
    parts = str(key).lower().split("_")
    if parts[-1] in SAFE_SUFFIXES:
        return False
    return any(part in DROP_KEYS for part in parts)

def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _safe(item) for key, item in value.items()
        if not _is_sensitive_key(key)}
    if isinstance(value, list):
        return [_safe(item) for item in value]
    if isinstance(value, str):
        return sanitize_pan_candidates(value)[0]
    return value


def log(
    db: Session,
    user: User,
    action: str,
    object_type: str,
    object_id: str | None = None,
    engagement_id: int | None = None,
    request: Request | None = None,
    outcome: str = "SUCCESS",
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
        details=_safe(details),
        actor_role=user.role,
        target_type=object_type,
        target_id=object_id,
        outcome=outcome,
        ip_address=request.client.host if request and request.client else None,
    )
    db.add(entry)
    return entry


def persist_denied(
    user: User,
    action: str,
    object_type: str,
    object_id: str | None = None,
    engagement_id: int | None = None,
    reason_code: str = "denied",
    db: Session | None = None,
) -> None:
    own_session = db is None
    db = db or SessionLocal()
    try:
        actor = user if not own_session else db.get(User, user.id)
        if actor is not None:
            log(
                db,
                actor,
                action,
                object_type,
                object_id,
                engagement_id=engagement_id,
                outcome="DENIED",
                reason_code=reason_code,
            )
            db.commit()
    finally:
        if own_session:
            db.close()
