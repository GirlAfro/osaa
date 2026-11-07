import hashlib
import shutil
from pathlib import Path

import pytest
from app.config import settings
from conftest import login_headers

TEST_DATA = Path(__file__).parents[2] / "test-data"


@pytest.fixture(autouse=True)
def isolated_upload_directory(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    yield upload_dir
    if upload_dir.exists():
        shutil.rmtree(upload_dir)
    assert not upload_dir.exists()


def create_engagement(client, demo_users) -> int:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, demo_users["admin"].email),
        json={
            "client_name": "Evidence test engagement",
            "location": "London",
            "purpose": "Evidence testing",
            "scope": "Synthetic scope",
            "start_date": "2026-01-01",
            "end_date": "2026-01-02",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def upload(client, engagement_id: int, headers: dict[str, str], filename: str, content_type: str, content: bytes):
    return client.post(
        f"/api/engagements/{engagement_id}/evidence",
        headers=headers,
        files={"file": (filename, content, content_type)},
    )


def test_member_upload_succeeds_and_hash_is_stored(client, db_session, demo_users) -> None:
    engagement_id = create_engagement(client, demo_users)
    response = upload(
        client,
        engagement_id,
        login_headers(client, demo_users["admin"].email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["sha256"] == hashlib.sha256((TEST_DATA / "screenshot.png").read_bytes()).hexdigest()
    assert body["size_bytes"] > 0
    assert body["content_type"] == "image/png"
    assert body["status"] == "UPLOADED"


def test_member_can_list_and_get_evidence(client, demo_users) -> None:
    engagement_id = create_engagement(client, demo_users)
    headers = login_headers(client, demo_users["admin"].email)
    upload_response = upload(
        client,
        engagement_id,
        headers,
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    evidence_id = upload_response.json()["id"]
    list_response = client.get(f"/api/engagements/{engagement_id}/evidence", headers=headers)
    detail_response = client.get(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}", headers=headers
    )

    assert list_response.status_code == 200
    assert detail_response.status_code == 200
    assert detail_response.json()["id"] == evidence_id


def test_outsider_and_unauthenticated_users_are_rejected(client, demo_users) -> None:
    engagement_id = create_engagement(client, demo_users)
    content = (TEST_DATA / "screenshot.png").read_bytes()

    unauthenticated = upload(client, engagement_id, {}, "screenshot.png", "image/png", content)
    outsider = upload(
        client,
        engagement_id,
        login_headers(client, demo_users["assessor"].email),
        "screenshot.png",
        "image/png",
        content,
    )

    assert unauthenticated.status_code == 401
    assert outsider.status_code == 404


@pytest.mark.parametrize(
    ("filename", "content_type", "content"),
    [
        ("fake.pdf", "application/pdf", b"not a PDF"),
        ("wrong.png", "text/plain", b"not an image"),
    ],
)
def test_signature_or_declared_type_is_required(
    client, demo_users, filename: str, content_type: str, content: bytes
) -> None:
    engagement_id = create_engagement(client, demo_users)
    response = upload(
        client,
        engagement_id,
        login_headers(client, demo_users["admin"].email),
        filename,
        content_type,
        content,
    )

    assert response.status_code == 415


def test_oversized_file_is_rejected(client, demo_users, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    engagement_id = create_engagement(client, demo_users)
    response = upload(
        client,
        engagement_id,
        login_headers(client, demo_users["admin"].email),
        "screenshot.png",
        "image/png",
        b"x",
    )

    assert response.status_code == 413


def test_text_pdf_pages_are_extracted(client, demo_users) -> None:
    engagement_id = create_engagement(client, demo_users)
    response = upload(
        client,
        engagement_id,
        login_headers(client, demo_users["admin"].email),
        "text-evidence.pdf",
        "application/pdf",
        (TEST_DATA / "text-evidence.pdf").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "EXTRACTED"
    assert [page["page_number"] for page in body["pages"]] == [1, 2]
    assert all(page["method"] == "pdf_text" for page in body["pages"])


def test_blank_pdf_page_needs_ocr_without_failing(client, demo_users) -> None:
    engagement_id = create_engagement(client, demo_users)
    response = upload(
        client,
        engagement_id,
        login_headers(client, demo_users["admin"].email),
        "blank-scan.pdf",
        "application/pdf",
        (TEST_DATA / "blank-scan.pdf").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "EXTRACTED"
    assert body["pages"] == [{"id": body["pages"][0]["id"], "evidence_id": body["id"], "page_number": 1, "text": "", "method": "NEEDS_OCR"}]
