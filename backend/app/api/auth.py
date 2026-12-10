from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.config import settings
from app.deps import get_authenticated_user, get_current_user
from app.models import User
from app.schemas import ChangePasswordRequest, Token, UserOut
from app.security import create_access_token, verify_password
from app.services.account_security import disable_inactive_user
from app.services.audit import log
from app.services.passwords import set_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def as_utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


@router.post("/login", response_model=Token)
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
) -> Token:
    email = form_data.username.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    now = datetime.now(UTC)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user.is_active and disable_inactive_user(db, user, now):
        db.commit()
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    locked_until = as_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        log(db, user, "login_failed", "user", str(user.id), request=request, outcome="DENIED", reason_code="locked")
        db.commit()
        raise HTTPException(status_code=401, detail="Account is locked. Try again later.")
    if locked_until is not None and locked_until <= now:
        user.locked_until = None
        user.failed_login_attempts = 0
        user.failed_login_count = 0
    if not verify_password(form_data.password, user.password_hash):
        user.failed_login_attempts = max(user.failed_login_attempts, user.failed_login_count) + 1
        user.failed_login_count = user.failed_login_attempts
        log(db, user, "login_failed", "user", str(user.id), request=request, outcome="DENIED")
        if user.failed_login_attempts >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
            log(db, user, "account_locked", "user", str(user.id), request=request, failed_attempts=user.failed_login_attempts)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user.failed_login_attempts = 0
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    password_changed_at = as_utc(user.password_changed_at)
    if password_changed_at is not None and password_changed_at < now - timedelta(days=settings.password_max_age_days):
        user.must_change_password = True
    token = create_access_token(user.id, user.token_version, now=now)
    log(db, user, "login_success", "user", str(user.id), request=request)
    db.commit()
    return Token(access_token=token, must_change_password=user.must_change_password)


@router.post("/logout")
def logout(
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user.token_version += 1
    log(db, user, "logout", "user", str(user.id))
    db.commit()
    return {"message": "Logged out"}


@router.post("/change-password", response_model=Token)
def change_password(payload: ChangePasswordRequest, user: User = Depends(get_authenticated_user), db: Session = Depends(get_db)) -> Token:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    try:
        set_password(db, user, payload.new_password, must_change=False)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    user.token_version += 1
    token = create_access_token(user.id, user.token_version)
    log(db, user, "password_changed", "user", str(user.id))
    db.commit()
    return Token(access_token=token, must_change_password=False)


@router.get("/me", response_model=UserOut)
def read_current_user(user: User = Depends(get_current_user)) -> User:
    return user
