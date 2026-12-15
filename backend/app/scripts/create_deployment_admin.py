import getpass
import os

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.models import User
from app.schemas import UserCreate
from app.security import hash_password
from app.services.audit import log
from app.services.passwords import validate_password


EXPECTED_DATABASE = "osaa_demo"
EXPECTED_HOST = "db"
EXPECTED_PORT = 5432
EXPECTED_USERNAME = "osaa_demo_user"


def validate_deployment_target(database_url: str | None, app_env: str | None) -> None:
    if app_env != "production":
        raise RuntimeError("Administrator initialization requires production mode")
    if not database_url:
        raise RuntimeError("Administrator initialization requires DATABASE_URL")
    try:
        url = make_url(database_url)
    except (ValueError, TypeError):
        raise RuntimeError("Administrator initialization requires a valid database URL") from None
    if (
        url.get_backend_name() != "postgresql"
        or url.get_driver_name() != "psycopg"
        or url.host != EXPECTED_HOST
        or url.port != EXPECTED_PORT
        or url.database != EXPECTED_DATABASE
        or url.username != EXPECTED_USERNAME
        or url.query
    ):
        raise RuntimeError("Administrator initialization is restricted to the deployment demo database")


def verify_database_identity(db: Session) -> None:
    database_name, database_user = db.execute(
        text("SELECT current_database(), current_user")
    ).one()
    if database_name != EXPECTED_DATABASE or database_user != EXPECTED_USERNAME:
        raise RuntimeError("Connected database identity is not the deployment demo database")


def create_initial_admin(db: Session, email: str, full_name: str, password: str) -> User:
    try:
        payload = UserCreate(email=email, full_name=full_name, role="admin")
        validate_password(password)
        if db.scalar(select(User).where(User.role == "admin").limit(1)) is not None:
            raise RuntimeError("An administrator already exists")
        if db.scalar(select(User).where(User.email == payload.email)) is not None:
            raise RuntimeError("A user with this e-mail already exists")
        user = User(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(password),
            role="admin",
            is_active=True,
            must_change_password=False,
        )
        db.add(user)
        db.flush()
        log(db, user, "initial_admin_created", "user", str(user.id))
        db.commit()
        return user
    except Exception:
        db.rollback()
        raise


def prompt_for_admin() -> tuple[str, str, str]:
    email = input("Administrator e-mail: ").strip().lower()
    full_name = input("Administrator full name: ").strip()
    password = getpass.getpass("Initial administrator password: ")
    confirmation = getpass.getpass("Confirm initial administrator password: ")
    if password != confirmation:
        raise ValueError("Password confirmation does not match")
    return email, full_name, password


def main() -> None:
    validate_deployment_target(os.environ.get("DATABASE_URL"), os.environ.get("APP_ENV"))
    from app.database import SessionLocal
    from app.config import settings

    validate_deployment_target(settings.database_url, os.environ.get("APP_ENV"))
    with SessionLocal() as db:
        verify_database_identity(db)
        email, full_name, password = prompt_for_admin()
        create_initial_admin(db, email, full_name, password)
    print("Initial deployment administrator created.")


if __name__ == "__main__":
    main()
