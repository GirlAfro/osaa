from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership, require_system_role
from app.models import AuditLog, User

router = APIRouter(tags=["audit"])
DROP_WORDS = ("content", "message", "password", "secret", "text", "narrative", "notes", "quote", "comment")


def safe_details(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: safe_details(item) for key, item in value.items() if not any(word in key.lower() for word in DROP_WORDS)}
    if isinstance(value, list):
        return [safe_details(item) for item in value]
    return value


def audit_out(entry: AuditLog) -> dict[str, object]:
    return {"id": entry.id, "created_at": entry.timestamp, "action": entry.action, "user_id": entry.user_id, "user_name": entry.user.full_name, "details": safe_details(entry.details)}


@router.get("/api/engagements/{engagement_id}/audit")
def engagement_audit(engagement_id: int, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), action: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict[str, object]]:
    membership = get_membership(db, engagement_id, user)
    if membership.role != "lead":
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Lead role required")
    query = select(AuditLog).where(AuditLog.engagement_id == engagement_id).order_by(AuditLog.timestamp.desc())
    if action: query = query.where(AuditLog.action == action)
    rows = [item for item in db.scalars(query).all() if item.details.get("engagement_id") == engagement_id]
    return [audit_out(item) for item in rows[offset:offset + limit]]


@router.get("/api/audit")
def system_audit(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), action: str | None = None, db: Session = Depends(get_db), admin: User = Depends(require_system_role("admin"))) -> list[dict[str, object]]:
    query = select(AuditLog).where(AuditLog.engagement_id.is_(None)).order_by(AuditLog.timestamp.desc())
    if action: query = query.where(AuditLog.action == action)
    rows = [item for item in db.scalars(query).all() if not item.details.get("engagement_id")]
    return [audit_out(item) for item in rows[offset:offset + limit]]
