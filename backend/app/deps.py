from collections.abc import Callable

from fastapi import Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AIConsent, EngagementMember, EngagementScope, User
from app.security import create_access_token, decode_access_token_details
from app.services.audit import persist_denied

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def get_authenticated_user(
    response: Response,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    decoded = decode_access_token_details(token)
    if decoded is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id, token_version = decoded
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    response.headers["X-Refreshed-Token"] = create_access_token(user.id, token_version)
    return user


def get_current_user(
    user: User = Depends(get_authenticated_user),
) -> User:
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "password_change_required", "message": "Change your password before continuing"},
        )
    return user


def require_system_role(*roles: str) -> Callable[..., User]:
    def role_dependency(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if user.role not in roles:
            persist_denied(user, "access_denied", "system_audit", reason_code="insufficient_system_role", db=db)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient system role",
            )
        return user

    return role_dependency


def get_membership(db: Session, engagement_id: int, user: User) -> EngagementMember:
    membership = db.scalar(
        select(EngagementMember).where(
            EngagementMember.engagement_id == engagement_id,
            EngagementMember.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement not found",
        )
    return membership


def require_lead(db: Session, engagement_id: int, user: User) -> EngagementMember:
    membership = get_membership(db, engagement_id, user)
    if membership.role != "lead":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Lead role required",
        )
    return membership


def require_in_scope(db: Session, engagement_id: int, criterion_id: int, user: User | None = None) -> EngagementScope:
    scope = db.scalar(
        select(EngagementScope).where(
            EngagementScope.engagement_id == engagement_id,
            EngagementScope.criterion_id == criterion_id,
        )
    )
    if scope is None:
        if user is not None:
            persist_denied(user, "access_denied", "criterion", str(criterion_id), engagement_id, "outside_scope", db=db)
        raise HTTPException(status_code=422, detail="Criterion is outside the engagement scope")
    return scope


def latest_ai_consent(db: Session, engagement_id: int) -> AIConsent | None:
    return db.scalar(
        select(AIConsent)
        .where(AIConsent.engagement_id == engagement_id)
        .order_by(desc(AIConsent.id))
        .limit(1)
    )


def require_ai_consent(db: Session, engagement_id: int, user: User | None = None) -> AIConsent:
    consent = latest_ai_consent(db, engagement_id)
    if consent is None or consent.withdrawn:
        if user is not None:
            persist_denied(user, "chat_blocked", "ai_chat", engagement_id=engagement_id, reason_code="consent_missing", db=db)
        raise HTTPException(status_code=409, detail="AI consent not recorded")
    return consent
