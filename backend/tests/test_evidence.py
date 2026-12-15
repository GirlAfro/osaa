import hashlib
import json
import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy.orm import Session
from app.config import settings
from app.models import EngagementMember, Evidence, User
from app.services import evidence as evidence_service
from app.security import hash_password
from conftest import TEST_PASSWORD, login_headers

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


def test_sanitisation_approval_metadata_survives_later_request(client, db_session, lead_assessor) -> None:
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
    approval = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve",
        headers=headers,
        json={},
    )
    later_request = client.get(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}", headers=headers
    )

    assert approval.status_code == 200
    assert later_request.status_code == 200
    body = later_request.json()
    assert body["status"] == "SANITISATION_APPROVED"
    with Session(bind=db_session.get_bind()) as fresh_session:
        evidence = fresh_session.get(Evidence, evidence_id)
        assert evidence is not None
        assert evidence.sanitisation_decided_by == lead_assessor.id
        assert evidence.sanitisation_decided_at is not None
        assert evidence.sanitisation_comment is None


def test_sanitisation_rejection_comment_survives_later_request(client, db_session, lead_assessor) -> None:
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
    rejection = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/reject",
        headers=headers,
        json={"comment": "Review required"},
    )
    later_request = client.get(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}", headers=headers
    )

    assert rejection.status_code == 200
    assert later_request.status_code == 200
    body = later_request.json()
    assert body["status"] == "SANITISATION_REJECTED"
    with Session(bind=db_session.get_bind()) as fresh_session:
        evidence = fresh_session.get(Evidence, evidence_id)
        assert evidence is not None
        assert evidence.sanitisation_decided_by == lead_assessor.id
        assert evidence.sanitisation_decided_at is not None
        assert evidence.sanitisation_comment == "Review required"


def test_pending_evidence_has_null_decision_metadata(client, lead_assessor) -> None:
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
    assert body["status"] == "SANITISATION_PENDING"
    assert body["sanitisation_decided_by"] is None
    assert body["sanitisation_decided_at"] is None
    assert body["sanitisation_comment"] is None


def test_assessor_can_approve_own_upload(client, db_session, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    assessor = demo_users["assessor"]
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=assessor.id, role="assessor"))
    db_session.commit()
    headers = login_headers(client, assessor.email)
    evidence_id = upload(
        client,
        engagement_id,
        headers,
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    ).json()["id"]

    response = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve",
        headers=headers,
        json={},
    )

    assert response.status_code == 200
    assert response.json()["status"] == "SANITISATION_APPROVED"


def test_another_assessor_cannot_approve_upload(client, db_session, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    uploader = demo_users["assessor"]
    other = User(
        email="second.assessor@example.test",
        full_name="Second Assessor",
        password_hash=hash_password(TEST_PASSWORD),
        role="assessor",
    )
    db_session.add_all(
        [
            EngagementMember(engagement_id=engagement_id, user_id=uploader.id, role="assessor"),
            other,
        ]
    )
    db_session.commit()
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=other.id, role="assessor"))
    db_session.commit()
    evidence_id = upload(
        client,
        engagement_id,
        login_headers(client, uploader.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    ).json()["id"]

    response = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve",
        headers=login_headers(client, other.email),
        json={},
    )

    assert response.status_code == 403


def test_another_assessor_cannot_reject_upload(client, db_session, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    uploader = demo_users["assessor"]
    other = User(
        email="third.assessor@example.test",
        full_name="Third Assessor",
        password_hash=hash_password(TEST_PASSWORD),
        role="assessor",
    )
    db_session.add_all(
        [
            EngagementMember(engagement_id=engagement_id, user_id=uploader.id, role="assessor"),
            other,
        ]
    )
    db_session.commit()
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=other.id, role="assessor"))
    db_session.commit()
    evidence_id = upload(
        client,
        engagement_id,
        login_headers(client, uploader.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    ).json()["id"]

    response = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/reject",
        headers=login_headers(client, other.email),
        json={"comment": "Review required"},
    )

    assert response.status_code == 403


def test_different_lead_cannot_override_uploader_ownership(client, db_session, demo_users, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    uploader = demo_users["assessor"]
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=uploader.id, role="assessor"))
    db_session.commit()
    evidence_id = upload(
        client,
        engagement_id,
        login_headers(client, uploader.email),
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    ).json()["id"]

    response = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve",
        headers=login_headers(client, lead_assessor.email),
        json={},
    )

    assert response.status_code == 403


def test_original_deletion_preserves_decision_metadata(client, db_session, lead_assessor) -> None:
    engagement_id = create_engagement(client, lead_assessor)
    headers = login_headers(client, lead_assessor.email)
    evidence_id = upload(
        client,
        engagement_id,
        headers,
        "screenshot.png",
        "image/png",
        (TEST_DATA / "screenshot.png").read_bytes(),
    ).json()["id"]
    approval = client.post(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve",
        headers=headers,
        json={},
    )
    deletion = client.delete(
        f"/api/engagements/{engagement_id}/evidence/{evidence_id}/original",
        headers=headers,
    )

    assert approval.status_code == 200
    assert deletion.status_code == 204
    with Session(bind=db_session.get_bind()) as fresh_session:
        evidence = fresh_session.get(Evidence, evidence_id)
        assert evidence is not None
        assert evidence.status == "SANITISATION_APPROVED"
        assert evidence.sanitisation_decided_by == lead_assessor.id
        assert evidence.sanitisation_decided_at is not None
        assert evidence.sanitisation_comment is None
        assert evidence.storage_path is None


def test_supported_evidence_statuses_fit_mapped_column_capacity() -> None:
    statuses = ("UPLOADED", "SANITISATION_PENDING", "SANITISATION_APPROVED", "SANITISATION_REJECTED", "FAILED")

    assert all(len(status) <= Evidence.__table__.c.status.type.length for status in statuses)
