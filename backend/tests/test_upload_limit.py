import io
import json
import shutil
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy import select

from app.config import settings
from app.models import AuditLog, Evidence
from app.services import evidence as evidence_service
from conftest import login_headers
from test_evidence import TEST_DATA, create_engagement, upload


@pytest.fixture(autouse=True)
def isolated_upload_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", str(upload_dir))
    yield upload_dir
    if upload_dir.exists():
        shutil.rmtree(upload_dir)
    assert not upload_dir.exists()


def small_limit(monkeypatch: pytest.MonkeyPatch) -> int:
    limit = 4096
    monkeypatch.setattr(settings, "max_upload_mb", limit / (1024 * 1024))
    return limit


def padded_pdf(size: int) -> bytes:
    source = (TEST_DATA / "text-evidence.pdf").read_bytes()
    assert len(source) <= size
    return source + b"x" * (size - len(source))


def test_pdf_with_more_than_20_pages_is_accepted(client, lead_assessor) -> None:
    reader = PdfReader(str(TEST_DATA / "text-evidence.pdf"))
    writer = PdfWriter()
    for _ in range(21):
        writer.add_page(reader.pages[0])
    output = io.BytesIO()
    writer.write(output)

    engagement_id = create_engagement(client, lead_assessor)
    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "more-than-20-pages.pdf",
        "application/pdf",
        output.getvalue(),
    )

    # FR-22: PDF page count is not an upload rejection condition.
    assert response.status_code == 201
    assert len(response.json()["pages"]) == 21


def test_file_exactly_at_configured_limit_is_accepted(client, lead_assessor, monkeypatch) -> None:
    limit = small_limit(monkeypatch)
    monkeypatch.setattr(evidence_service, "_extract_pages", lambda *args: None)
    engagement_id = create_engagement(client, lead_assessor)

    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "exact-limit.pdf",
        "application/pdf",
        padded_pdf(limit),
    )

    # FR-22: a file at the configured byte limit is accepted.
    assert response.status_code == 201
    assert response.json()["size_bytes"] == limit


def test_file_one_byte_over_configured_limit_returns_413(client, lead_assessor, monkeypatch) -> None:
    limit = small_limit(monkeypatch)
    engagement_id = create_engagement(client, lead_assessor)

    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "over-limit.pdf",
        "application/pdf",
        padded_pdf(limit + 1),
    )

    # FR-22: an upload exceeding the configured byte limit is rejected.
    assert response.status_code == 413
    assert "File exceeds" in response.json()["detail"]


def test_rejected_oversized_file_leaves_no_record_or_stored_file(
    client, db_session, lead_assessor, monkeypatch, isolated_upload_directory
) -> None:
    limit = small_limit(monkeypatch)
    engagement_id = create_engagement(client, lead_assessor)

    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "over-limit.pdf",
        "application/pdf",
        padded_pdf(limit + 1),
    )

    # FR-22: rejected uploads do not create evidence or storage artifacts.
    assert response.status_code == 413
    assert db_session.scalars(select(Evidence)).all() == []
    assert not isolated_upload_directory.exists()


@pytest.mark.parametrize(
    ("filename", "content_type", "content"),
    [
        ("empty.png", "image/png", b""),
        ("text.txt", "text/plain", b"not an allowed evidence type"),
    ],
)
def test_empty_file_and_disallowed_type_are_still_rejected(
    client, db_session, lead_assessor, isolated_upload_directory,
    filename, content_type, content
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

    # FR-22: existing empty-file and content-type validation remains active.
    assert response.status_code == 415
    assert db_session.scalars(select(Evidence)).all() == []
    assert not isolated_upload_directory.exists()


def test_rejected_file_content_is_not_written_to_audit_or_response(
    client, db_session, lead_assessor, monkeypatch
) -> None:
    limit = small_limit(monkeypatch)
    secret_content = b"private evidence content that must not be logged"
    engagement_id = create_engagement(client, lead_assessor)

    response = upload(
        client,
        engagement_id,
        login_headers(client, lead_assessor.email),
        "over-limit.pdf",
        "application/pdf",
        padded_pdf(limit) + secret_content,
    )

    # FR-22: rejected uploads must not expose file content in logs or errors.
    assert response.status_code == 413
    assert secret_content.decode() not in response.text
    audit_output = json.dumps([entry.details for entry in db_session.scalars(select(AuditLog)).all()])
    assert secret_content.decode() not in audit_output
