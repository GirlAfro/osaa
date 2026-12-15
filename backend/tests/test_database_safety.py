import pytest

from app.config import settings
import conftest
from conftest import get_test_database_url


APPROVED_URL = "postgresql+psycopg://localhost:5432/osaa"


def test_test_settings_do_not_load_application_env() -> None:
    assert settings.model_config["env_file"] is None


def test_test_settings_use_synthetic_database_and_mock_provider() -> None:
    assert settings.database_url == "sqlite://"
    assert settings.jwt_secret == "test-only-signing-key-not-for-production"
    assert settings.ai_provider == "mock"
    assert settings.ai_api_key == ""


def test_test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL must be set"):
        get_test_database_url()


def test_test_database_url_rejects_empty_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", "")

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL must be set"):
        get_test_database_url()


def test_test_database_url_must_not_match_application_database(monkeypatch: pytest.MonkeyPatch) -> None:
    application_url = "postgresql+psycopg://localhost:5432/osaa"
    monkeypatch.setattr(settings, "database_url", application_url)
    monkeypatch.setenv("TEST_DATABASE_URL", APPROVED_URL)

    with pytest.raises(RuntimeError, match="distinct from the application database"):
        get_test_database_url()


def test_approved_test_database_destination_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://app-host:5432/app-db")
    monkeypatch.setenv("TEST_DATABASE_URL", APPROVED_URL)

    assert get_test_database_url() == APPROVED_URL


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("postgresql+psycopg://localhost:5432/other-db", "database name"),
        ("postgresql+psycopg://other-host:5432/osaa", "database host"),
        ("postgresql+psycopg://localhost:5433/osaa", "database port"),
    ],
)
def test_unapproved_test_database_destination_is_rejected(
    monkeypatch: pytest.MonkeyPatch, url: str, message: str
) -> None:
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://app-host:5432/app-db")
    monkeypatch.setenv("TEST_DATABASE_URL", url)

    with pytest.raises(RuntimeError, match=message):
        get_test_database_url()


def test_malformed_test_database_url_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql+psycopg://localhost:not-a-port/osaa")

    with pytest.raises(RuntimeError, match="malformed"):
        get_test_database_url()


def test_test_database_url_requires_postgresql_psycopg(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", "sqlite:///temporary-test.db")

    with pytest.raises(RuntimeError, match="PostgreSQL psycopg driver"):
        get_test_database_url()


def test_destination_override_query_parameters_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_DATABASE_URL", f"{APPROVED_URL}?sslmode=disable")

    with pytest.raises(RuntimeError, match="connection parameters"):
        get_test_database_url()


def test_malformed_error_does_not_include_configuration_text(monkeypatch: pytest.MonkeyPatch) -> None:
    marker = "synthetic-secret-marker"
    monkeypatch.setenv("TEST_DATABASE_URL", f"postgresql+psycopg://localhost:not-a-port/{marker}")

    with pytest.raises(RuntimeError) as error:
        get_test_database_url()

    assert marker not in str(error.value)


def test_invalid_configuration_prevents_engine_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)

    def fail_if_engine_is_created(*args, **kwargs):
        raise AssertionError("engine creation must not occur")

    monkeypatch.setattr(conftest, "create_engine", fail_if_engine_is_created)

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL must be set"):
        conftest._create_test_engine()
