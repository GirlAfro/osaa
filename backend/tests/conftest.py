from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models import User
from app.security import hash_password

TEST_PASSWORD = "TEST_ONLY_AUTH_PASSWORD_NOT_REUSABLE"


@pytest.fixture
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    database_url = __import__("os").environ.get("TEST_DATABASE_URL", "sqlite:///%s" % (tmp_path / "test.db"))
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    Base.metadata.drop_all(engine)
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
