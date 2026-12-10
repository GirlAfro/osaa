import csv
import io
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_system_role
from app.models import AuditLog, User
from app.services.audit import _is_sensitive_key

router = APIRouter(tags=["audit"])
DROP_WORDS = ("content", "message", "password", "secret", "text", "narrative", "notes", "quote", "comment")


def safe_details(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: safe_details(item) for key, item in value.items() if not _is_sensitive_key(key)}
    if isinstance(value, list):
        return [safe_details(item) for item in value]
    return value


def rows_for(db: Session, user_id: int | None, action: str | None, engagement_id: int | None, outcome: str | None, date_from: datetime | None, date_to: datetime | None) -> list[AuditLog]:
    query = select(AuditLog).order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
    if user_id is not None: query = query.where(AuditLog.user_id == user_id)
    if action: query = query.where(AuditLog.action == action)
    if engagement_id is not None: query = query.where(AuditLog.engagement_id == engagement_id)
    if outcome: query = query.where(AuditLog.outcome == outcome)
    if date_from: query = query.where(AuditLog.timestamp >= date_from)
    if date_to: query = query.where(AuditLog.timestamp <= date_to)
    return list(db.scalars(query).all())


def audit_out(entry: AuditLog) -> dict[str, object]:
    return {"id": entry.id, "created_at": entry.timestamp, "user_id": entry.user_id, "user_name": entry.user.full_name,
            "role": entry.actor_role or entry.user.role, "action": entry.action, "target_type": entry.target_type or entry.object_type,
            "target_id": entry.target_id or entry.object_id, "engagement_id": entry.engagement_id,
            "engagement_name": entry.engagement.client_name if entry.engagement else None, "outcome": entry.outcome or "SUCCESS",
            "ip_address": entry.ip_address, "details": safe_details(entry.details or {})}


@router.get("/api/audit")
def system_audit(page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100), limit: int | None = Query(None, ge=1, le=200), offset: int | None = Query(None, ge=0), user_id: int | None = None, action: str | None = None, engagement_id: int | None = None, outcome: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None, db: Session = Depends(get_db), admin: User = Depends(require_system_role("admin"))) ->dict[str, object]:
    rows = rows_for(db, user_id, action, engagement_id, outcome, date_from, date_to)
    if limit is not None or offset is not None:
        start, size = offset or 0, limit or page_size
    else:
        start, size = (page - 1) * page_size, page_size
    return {"items": [audit_out(item) for item in rows[start:start + size]], "page": page,
            "page_size": size, "total": len(rows)}


@router.get("/api/audit/export.csv")
def export_audit(page_size: int = Query(5000, ge=1, le=5000), user_id: int | None = None, action: str | None = None, engagement_id: int | None = None, outcome: str | None = None, date_from: datetime | None = None, date_to: datetime | None = None, db: Session = Depends(get_db), admin: User = Depends(require_system_role("admin"))) -> Response:
    output = io.StringIO(); writer = csv.writer(output); writer.writerow(["time", "user", "role", "action", "target_type", "target_id", "engagement", "outcome", "ip_address", "summary"])
    for row in rows_for(db, user_id, action, engagement_id, outcome, date_from, date_to)[:page_size]:
        item = audit_out(row); writer.writerow([item["created_at"], item["user_name"], item["role"], item["action"], item["target_type"], item["target_id"], item["engagement_name"], item["outcome"], item["ip_address"], item["details"]])
    return Response(content=output.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=system-audit.csv"})
