from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, require_system_role
from app.models import User
from app.schemas import UserCreate, UserLookupOut, UserOneTimeOut, UserOut, UserPatch
from app.security import hash_password
from app.services.audit import log
from app.services.passwords import generate_one_time_password, set_password

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserOut | UserLookupOut])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    include_inactive: bool = False,
    role: str | None = None,
) -> list[User | UserLookupOut]:
    if include_inactive and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient system role")

    query = select(User).order_by(User.email)
    if role is not None:
        query = query.where(User.role == role, User.is_active.is_(True))
    elif not include_inactive:
        query = query.where(User.is_active.is_(True))
    users = list(db.scalars(query).all())
    return [UserLookupOut.model_validate(user) for user in users] if role else users


@router.post("", response_model=UserOneTimeOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_system_role("admin")),
) -> dict[str, object]:
    existing_user = db.scalar(select(User).where(User.email == payload.email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this e-mail already exists",
        )

    one_time_password = generate_one_time_password()
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(one_time_password),
        role=payload.role,
        must_change_password=True,
    )
    db.add(user)
    db.flush()
    log(db, admin, "create", "user", str(user.id), email=user.email, role=user.role)
    db.commit()
    db.refresh(user)
    return {**UserOut.model_validate(user).model_dump(), "must_change_password": user.must_change_password, "one_time_password": one_time_password}


@router.post("/{user_id}/unlock", response_model=UserOut)
def unlock_user(user_id: int, db: Session = Depends(get_db), admin: User = Depends(require_system_role("admin"))) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    user.locked_until = None
    user.failed_login_attempts = 0
    user.failed_login_count = 0
    log(db, admin, "account_unlocked", "user", str(user.id))
    db.commit()
    db.refresh(user)
    return user


@router.post("/{user_id}/reset-password", response_model=UserOneTimeOut)
def reset_password(user_id: int, db: Session = Depends(get_db), admin: User = Depends(require_system_role("admin"))) -> dict[str, object]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    one_time_password = generate_one_time_password()
    try:
        set_password(db, user, one_time_password, must_change=True)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    user.token_version += 1
    log(db, admin, "password_reset_by_admin", "user", str(user.id))
    db.commit()
    db.refresh(user)
    return {**UserOut.model_validate(user).model_dump(), "must_change_password": user.must_change_password, "one_time_password": one_time_password}


@router.get("/{user_id}", response_model=UserOut)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_system_role("admin")),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


@router.patch("/{user_id}", response_model=UserOut)
def patch_user(
    user_id: int,
    payload: UserPatch,
    db: Session = Depends(get_db),
    admin: User = Depends(require_system_role("admin")),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return user
    if changes.get("is_active") is False and user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An administrator cannot deactivate themself",
        )
    if (
        changes.get("is_active") is False
        and user.role == "admin"
        and user.is_active
        and db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True))
        )
        <= 1
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot deactivate the last active administrator",
        )
    if (
        changes.get("role") is not None
        and changes["role"] != user.role
        and user.role == "admin"
        and user.is_active
        and db.scalar(
            select(func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True))
        )
        <= 1
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot demote the last active administrator",
        )

    previous_active = user.is_active
    previous_role = user.role
    for field, value in changes.items():
        setattr(user, field, value)
    if user.role != previous_role:
        log(
            db,
            admin,
            "role_change",
            "user",
            str(user.id),
            previous_role=previous_role,
            role=user.role,
        )
    if user.is_active != previous_active:
        log(
            db,
            admin,
            "reactivate" if user.is_active else "deactivate",
            "user",
            str(user.id),
        )
    db.commit()
    db.refresh(user)
    return user
