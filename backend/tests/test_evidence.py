import hashlib
import json
import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from app.config import settings
from app.services import evidence as evidence_service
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


def create_engagement(client, lead_assessor) -> int:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json={
            "lead_user_id": lead_assessor.id,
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


def test_member_upload_succeeds_and_hash_is_stored(client, db_session, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["sha256"] == hashlib.sha256((TEST_DATA / "screenshot.png").read_bytes()).hexdigest()
    assert body["size_bytes"] > 0
    assert body["content_type"] == "image/png"
    assert body["status"] == "SANITISATION_PENDING"


def test_member_can_list_and_get_evidence(client, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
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
    assert list_response.json()[0]["redacted_image_link"]
    assert detail_response.json()["redacted_image_link"] == list_response.json()[0]["redacted_image_link"]


def test_outsider_and_unauthenticated_users_are_rejected(client, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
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
    client, demo_users, lead_assessor, filename: str, content_type: str, content: bytes
) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        filename,
        content_type,
        content,
    )

    assert response.status_code == 415


def test_oversized_file_is_rejected(client, demo_users, lead_assessor, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "screenshot.png",
        "image/png",
        b"x",
    )

    assert response.status_code == 413


def test_text_pdf_pages_are_extracted(client, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "text-evidence.pdf",
        "application/pdf",
        (TEST_DATA / "text-evidence.pdf").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SANITISATION_PENDING"
    assert [page["page_number"] for page in body["pages"]] == [1, 2]
    assert all(page["method"] == "pdf_text" for page in body["pages"])


def test_blank_pdf_page_needs_ocr_without_failing(client, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "blank-scan.pdf",
        "application/pdf",
        (TEST_DATA / "blank-scan.pdf").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SANITISATION_PENDING"
    assert body["pages"][0]["evidence_id"] == body["id"]
    assert body["pages"][0]["page_number"] == 1
    assert body["pages"][0]["method"] == "ocr"


def test_png_is_ocrd_with_pan_and_bounding_boxes(client, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    assert response.status_code == 201
    body = response.json()
    assert "4111" not in json.dumps(body)
    assert "[PAN_REDACTED]" in body["pages"][0]["text"]
    assert body["pages"][0]["ocr_confidence"] is not None
    assert body["pages"][0]["method"] == "ocr"
    assert body["pages"][0]["boxes"]
    assert {"text", "x", "y", "width", "height"} <= body["pages"][0]["boxes"][0].keys()


def test_pdf_page_limit_is_enforced(client, demo_users, lead_assessor) -> None:
    reader = PdfReader(str(TEST_DATA / "blank-scan.pdf"))
    writer = PdfWriter()
    for _ in range(21):
        writer.add_page(reader.pages[0])
    output = __import__("io").BytesIO()
    writer.write(output)

    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "too-many-pages.pdf",
        "application/pdf",
        output.getvalue(),
    )

    assert response.status_code == 413
    assert "20 pages" in response.json()["detail"]


def test_image_pixel_limit_is_enforced(client, demo_users, lead_assessor, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_image_pixels", 10)
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    assert response.status_code == 413
    assert "pixel" in response.json()["detail"]


def test_ocr_failure_sets_failed_status(client, demo_users, lead_assessor, monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("synthetic OCR failure")

    monkeypatch.setattr(evidence_service, "_extract_pages", fail)
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    assert response.status_code == 201
    assert response.json()["status"] == "FAILED"
    assert response.json()["failure_reason"] == "OCR processing failed"


def test_low_ocr_confidence_requires_manual_check(client, demo_users, lead_assessor, monkeypatch) -> None:
    monkeypatch.setattr(
        evidence_service,
        "_ocr_image",
        lambda image: ("safe text", [{"text": "safe", "x": 1, "y": 2, "width": 3, "height": 4}], 42.0),
    )
    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    )

    assert response.status_code == 201
    assert response.json()["pages"][0]["ocr_confidence"] == 42.0
    assert response.json()["manual_check_required"] is True
