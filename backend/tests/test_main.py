from fastapi.testclient import TestClient

from app.main import app
from app.config import settings
from conftest import login_headers


def test_health_returns_ok() -> None:
    response = TestClient(app).get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_authenticated_response_exposes_refreshed_token_header(client, demo_users) -> None:
    origin = settings.cors_origins.split(",")[0].strip()
    response = client.get(
        "/api/auth/me",
        headers={**login_headers(client, demo_users["assessor"].email), "Origin": origin},
    )

    assert response.status_code == 200
    assert "x-refreshed-token" in response.headers.get("access-control-expose-headers", "").lower()
