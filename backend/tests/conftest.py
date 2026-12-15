from collections.abc import Generator
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import User
from app.security import hash_password

TEST_PASSWORD = "TEST_ONLY_AUTH_PASSWORD_NOT_REUSABLE"
APPROVED_TEST_DATABASE = "osaa"
APPROVED_TEST_HOST = "localhost"
APPROVED_TEST_PORT = 5432


def get_test_database_url() -> str:
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        raise RuntimeError("TEST_DATABASE_URL must be set for database tests")
    try:
        test_url = make_url(database_url)
        application_url = make_url(settings.database_url)
    except (ArgumentError, ValueError):
        raise RuntimeError("TEST_DATABASE_URL is malformed") from None
    if test_url.get_backend_name() != "postgresql" or test_url.get_driver_name() != "psycopg":
        raise RuntimeError("TEST_DATABASE_URL must use the PostgreSQL psycopg driver")
    if test_url.database != APPROVED_TEST_DATABASE:
        raise RuntimeError("TEST_DATABASE_URL has an unapproved database name")
    if test_url.host != APPROVED_TEST_HOST:
        raise RuntimeError("TEST_DATABASE_URL has an unapproved database host")
    if test_url.port != APPROVED_TEST_PORT:
        raise RuntimeError("TEST_DATABASE_URL has an unapproved database port")
    if test_url.query:
        raise RuntimeError("TEST_DATABASE_URL must not contain connection parameters")
    if _same_database_target(test_url, application_url):
        raise RuntimeError("TEST_DATABASE_URL must target a database distinct from the application database")
    return database_url


def _same_database_target(first: URL, second: URL) -> bool:
    return (
        first.get_backend_name(),
        first.host,
        first.port,
        first.database,
    ) == (
        second.get_backend_name(),
        second.host,
        second.port,
        second.database,
    )


def _verify_connected_database(connection: Connection) -> None:
    try:
        database_name, server_port = connection.execute(
            text("SELECT current_database(), inet_server_port()")
        ).one()
    except Exception:
        raise RuntimeError("Test database identity verification failed") from None
    if database_name != APPROVED_TEST_DATABASE or server_port != APPROVED_TEST_PORT:
        raise RuntimeError("Connected database identity is not the approved test database")


def _create_test_engine() -> Engine:
    return create_engine(get_test_database_url())


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    engine = _create_test_engine()
    schema_created = False
    try:
        with engine.begin() as connection:
            _verify_connected_database(connection)
            Base.metadata.create_all(connection)
            schema_created = True
        with Session(engine) as session:
            yield session
    finally:
        try:
            if schema_created:
                with engine.begin() as connection:
                    _verify_connected_database(connection)
                    Base.metadata.drop_all(connection)
        finally:
            engine.dispose()


@pytest.fixture
def client(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(settings, "jwt_secret", "backend-test-signing-key-at-least-32-bytes")

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    app.dependency_overrides.update(previous_overrides)


@pytest.fixture
def demo_users(db_session: Session) -> dict[str, User]:
    users = {
        "admin": User(
            email="admin@example.test",
            full_name="Test Admin",
            password_hash=hash_password(TEST_PASSWORD),
            role="admin",
        ),
        "assessor": User(
            email="assessor@example.test",
            full_name="Test Assessor",
            password_hash=hash_password(TEST_PASSWORD),
            role="assessor",
        ),
    }
    db_session.add_all(users.values())
    db_session.commit()
    return users


@pytest.fixture
def lead_assessor(db_session: Session) -> User:
    user = User(
        email="lead.assessor@example.test",
        full_name="Lead Assessor",
        password_hash=hash_password(TEST_PASSWORD),
        role="lead_assessor",
    )
    db_session.add(user)
    db_session.commit()
    return user


def login_headers(client: TestClient, email: str, password: str = TEST_PASSWORD) -> dict[str, str]:
    response = client.post(
        "/api/auth/login",
        data={"username": email, "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
