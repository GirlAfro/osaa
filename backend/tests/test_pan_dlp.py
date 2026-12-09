from pathlib import Path

import re
import random

import pytest
from sqlalchemy import select

from app.models import AuditLog, Criterion, Engagement, EngagementMember, EvidencePage, EvidencePageWord, User
from app.services.evidence import get_ai_ready_text
from app.services.masking import (
    _luhn_check,
    pan_word_indexes,
    sanitize_pan_candidates,
    scan_pan_candidates,
)
from conftest import TEST_PASSWORD, login_headers
from app.security import hash_password


def test_luhn_masking_and_split_ocr_words() -> None:
    masked, count, _ = sanitize_pan_candidates("4111 1111 1111 1111 4111 1111 1111 1112")
    assert count == 1
    assert masked == "[PAN_REDACTED] 1112"

    words = [
        {"text": "2026-1107", "x": 1, "y": 1, "width": 50, "height": 10},
        {"text": "4111", "x": 60, "y": 1, "width": 30, "height": 10},
        {"text": "1111", "x": 95, "y": 1, "width": 30, "height": 10},
        {"text": "1111", "x": 130, "y": 1, "width": 30, "height": 10},
        {"text": "1111", "x": 165, "y": 1, "width": 30, "height": 10},
    ]
    assert pan_word_indexes(words) == {1, 2, 3, 4}


def test_window_detection_keeps_date_prefix() -> None:
    sanitised, count, _, manual_check_required = scan_pan_candidates(
        "Ref 2026-1107 4111 1111 1111 1111"
    )
    assert sanitised == "Ref 2026-1107 [PAN_REDACTED]"
    assert count == 1
    assert manual_check_required is False


def test_window_detection_masks_union_with_adjacent_number() -> None:
    sanitised, count, _, manual_check_required = scan_pan_candidates(
        "Ref 57535 4111 1111 1111 1111"
    )
    assert sanitised.startswith("Ref ")
    assert sanitised.endswith("[PAN_REDACTED]")
    assert "1111" not in sanitised
    assert count == 1
    assert manual_check_required is False


def test_window_detection_seeded_prefix_property() -> None:
    random.seed(1)
    pans = (
        "4111111111111111",
        "5555555555554444",
        "4012888888881881",
        "378282246310005",
        "6011111111111117",
    )
    for _ in range(2000):
        prefix = str(random.randint(0, 10**random.randint(1, 5) - 1)).zfill(1)
        pan = random.choice(pans)
        formatted = " ".join(pan[index : index + 4] for index in range(0, len(pan), 4))
        sanitised, _, _, _ = scan_pan_candidates(f"Ref {prefix} {formatted}")
        assert sanitised in {f"Ref {prefix} [PAN_REDACTED]", "Ref [PAN_REDACTED]"}


def test_window_detection_masks_ocr_union_with_adjacent_number() -> None:
    words = [
        {"text": value, "x": index * 10, "y": 1, "width": 5, "height": 10}
        for index, value in enumerate(["Ref", "57535", "4111", "1111", "1111", "1111"])
    ]
    assert pan_word_indexes(words) == {1, 2, 3, 4, 5}


def test_window_detection_keeps_ticket_prefix() -> None:
    sanitised, count, _, _ = scan_pan_candidates("Ticket 12345 4111 1111 1111 1111")
    assert sanitised == "Ticket 12345 [PAN_REDACTED]"
    assert count == 1


def test_window_detection_handles_ocr_date_prefix() -> None:
    words = [
        {"text": value, "x": index * 10, "y": 1, "width": 5, "height": 10}
        for index, value in enumerate(["2026-1107", "4111", "1111", "1111", "1111"])
    ]
    assert pan_word_indexes(words) == {1, 2, 3, 4}


def test_window_detection_handles_hyphenated_ocr_words() -> None:
    words = [
        {"text": value, "x": index * 10, "y": 1, "width": 5, "height": 10}
        for index, value in enumerate(["4111-1111", "1111-1111"])
    ]
    assert pan_word_indexes(words) == {0, 1}


def test_window_detection_keeps_ocr_date_prefix() -> None:
    words = [
        {"text": value, "x": index * 10, "y": 1, "width": 5, "height": 10}
        for index, value in enumerate(["Ref", "2026-1107", "4111-1111", "1111-1111"])
    ]
    assert pan_word_indexes(words) == {2, 3}


def test_luhn_failure_requires_manual_check_without_masking() -> None:
    sanitised, count, warnings, manual_check_required = scan_pan_candidates(
        "4111 1111 1111 1112"
    )
    assert sanitised == "4111 1111 1111 1112"
    assert count == 0
    assert manual_check_required is True
    assert warnings[-1] == "One or more 13-19 digit windows failed Luhn validation and require manual review."


def test_window_detection_masks_amex() -> None:
    sanitised, count, _, _ = scan_pan_candidates("3782 822463 10005")
    assert sanitised == "[PAN_REDACTED]"
    assert count == 1


def test_window_detection_masks_two_pans_on_one_line() -> None:
    sanitised, count, _, _ = scan_pan_candidates(
        "4111 1111 1111 1111 5555 5555 5555 4444"
    )
    assert sanitised == "[PAN_REDACTED]"
    assert count == 2


def _create_engagement(client, lead_assessor) -> int:
    response = client.post(
        "/api/engagements",
        headers=login_headers(client, lead_assessor.email),
        json={"lead_user_id": lead_assessor.id, "client_name": "DLP test", "location": "London", "purpose": "Test", "scope": "Test", "start_date": "2026-01-01", "end_date": "2026-01-02"},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _add_assessor_member(db_session, engagement_id: int, demo_users) -> None:
    from app.models import EngagementMember
    db_session.add(EngagementMember(engagement_id=engagement_id, user_id=demo_users["assessor"].id, role="assessor"))
    db_session.commit()


def test_pdf_text_is_sanitised_and_ai_is_blocked_until_approved(client, db_session, demo_users, lead_assessor) -> None:
    engagement_id = _create_engagement(client, lead_assessor)
    response = client.post(
        f"/api/engagements/{engagement_id}/evidence",
        headers=login_headers(client, lead_assessor.email),
        files={"file": ("text-evidence.pdf", (Path(__file__).parents[2] / "test-data" / "text-evidence.pdf").read_bytes(), "application/pdf")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "SANITISATION_PENDING"
    assert "4111" not in response.text
    evidence = db_session.get(__import__("app.models", fromlist=["Evidence"]).Evidence, body["id"])
    try:
        get_ai_ready_text(evidence)
    except ValueError:
        pass
    else:
        raise AssertionError("unapproved evidence reached AI text service")


def test_image_redaction_approval_audit_and_outsider_404(client, db_session, demo_users, lead_assessor, monkeypatch, tmp_path) -> None:
    from app.services import evidence as evidence_service
    monkeypatch.setattr(evidence_service, "_ocr_image", lambda image: ("Card [PAN_REDACTED]", [{"text": "[PAN_REDACTED]", "x": 10, "y": 10, "width": 80, "height": 20}], 90.0))
    engagement_id = _create_engagement(client, lead_assessor)
    _add_assessor_member(db_session, engagement_id, demo_users)
    upload = client.post(f"/api/engagements/{engagement_id}/evidence", headers=login_headers(client, demo_users["assessor"].email), files={"file": ("screenshot.png", (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes(), "image/png")})
    assert upload.status_code == 201
    evidence_id = upload.json()["id"]
    check = client.get(f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation", headers=login_headers(client, lead_assessor.email))
    assert check.json()["redacted_image_link"]
    image = client.get(check.json()["redacted_image_link"], headers=login_headers(client, lead_assessor.email))
    assert image.status_code == 200
    assessor_headers = login_headers(client, demo_users["assessor"].email)
    lead_headers = login_headers(client, lead_assessor.email)
    base = f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation"
    assert client.post(base + "/approve", headers=lead_headers, json={}).status_code == 403
    assert client.post(base + "/reject", headers=lead_headers, json={"comment": "not yours"}).status_code == 403
    approved = client.post(base + "/approve", headers=assessor_headers, json={})
    assert approved.status_code == 200
    assert approved.json()["status"] == "SANITISATION_APPROVED"
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "sanitisation_approve")) is not None
    outsider = User(email="outsider2@example.test", full_name="Outsider", password_hash=hash_password(TEST_PASSWORD), role="assessor")
    db_session.add(outsider); db_session.commit()
    denied = client.get(f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation", headers=login_headers(client, outsider.email))
    assert denied.status_code == 404


def test_approved_redacted_image_is_member_only_and_links_are_exposed(client, db_session, demo_users, lead_assessor, monkeypatch) -> None:
    from app.services import evidence as evidence_service
    monkeypatch.setattr(evidence_service, "_ocr_image", lambda image: ("Card [PAN_REDACTED]", [{"text": "[PAN_REDACTED]", "x": 10, "y": 10, "width": 80, "height": 20}], 90.0))
    engagement_id = _create_engagement(client, lead_assessor)
    _add_assessor_member(db_session, engagement_id, demo_users)
    headers = login_headers(client, demo_users["assessor"].email)
    lead_headers = login_headers(client, lead_assessor.email)
    original = (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes()
    upload = client.post(f"/api/engagements/{engagement_id}/evidence", headers=headers, files={"file": ("screenshot.png", original, "image/png")})
    evidence_id = upload.json()["id"]
    link = upload.json()["redacted_image_link"]
    assert link
    assert client.get(f"/api/engagements/{engagement_id}/evidence", headers=lead_headers).json()[0]["redacted_image_link"] == link
    assert client.get(f"/api/engagements/{engagement_id}/evidence/{evidence_id}", headers=lead_headers).json()["redacted_image_link"] == link
    assert client.post(f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve", headers=lead_headers, json={}).status_code == 403
    assert client.post(f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/reject", headers=lead_headers, json={"comment": "not yours"}).status_code == 403
    approved = client.post(f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/approve", headers=headers, json={})
    assert approved.status_code == 200
    image = client.get(link, headers=lead_headers)
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")
    assert image.content != original
    assessor_image = client.get(link, headers=headers)
    assert assessor_image.status_code == 200
    assert assessor_image.headers["content-type"].startswith("image/png")
    non_member_user = User(email="nonmember@example.test", full_name="Non-member", password_hash=hash_password(TEST_PASSWORD), role="assessor")
    db_session.add(non_member_user)
    db_session.commit()
    non_member = client.get(link, headers=login_headers(client, non_member_user.email))
    assert non_member.status_code == 404


@pytest.mark.parametrize("comment", [" ", "   "])
def test_reject_whitespace_comment_returns_422_without_changing_status(client, db_session, demo_users, lead_assessor, monkeypatch, comment) -> None:
    from app.services import evidence as evidence_service
    monkeypatch.setattr(evidence_service, "_ocr_image", lambda image: ("safe", [{"text": "safe", "x": 1, "y": 1, "width": 10, "height": 10}], 42.0))
    engagement_id = _create_engagement(client, lead_assessor)
    _add_assessor_member(db_session, engagement_id, demo_users)
    headers = login_headers(client, demo_users["assessor"].email)
    lead_headers = login_headers(client, lead_assessor.email)
    upload = client.post(f"/api/engagements/{engagement_id}/evidence", headers=headers, files={"file": ("screenshot.png", (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes(), "image/png")})
    evidence_id = upload.json()["id"]
    reject = client.post(f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation/reject", headers=headers, json={"comment": comment})
    assert reject.status_code == 422
    assert db_session.get(__import__("app.models", fromlist=["Evidence"]).Evidence, evidence_id).status == "SANITISATION_PENDING"


def test_postgresql_upload_persists_no_luhn_valid_pan_in_page_tables(client, db_session, demo_users, lead_assessor, monkeypatch) -> None:
    monkeypatch.setattr(
        __import__("app.services.evidence", fromlist=["_ocr_image"]),
        "_ocr_image",
        lambda image: (
            "Card [PAN_REDACTED]",
            [
                {"text": part, "x": index * 40, "y": 1, "width": 30, "height": 10}
                for index, part in enumerate(("4111", "1111", "1111", "1111"))
            ],
            90.0,
        ),
    )
    engagement_id = _create_engagement(client, lead_assessor)
    response = client.post(
        f"/api/engagements/{engagement_id}/evidence",
        headers=login_headers(client, lead_assessor.email),
        files={"file": ("screenshot.png", (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes(), "image/png")},
    )
    assert response.status_code == 201
    page_texts = list(db_session.scalars(select(EvidencePage.text)))
    word_texts = list(db_session.scalars(select(EvidencePageWord.text)))
    for stored in page_texts + word_texts:
        for candidate in re.findall(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)", stored):
            assert not _luhn_check(re.sub(r"[ -]", "", candidate)), stored


def test_postgresql_approval_persists_status_and_decision_record(client, db_session, demo_users, lead_assessor, monkeypatch) -> None:
    if db_session.get_bind().dialect.name != "postgresql":
        pytest.skip("requires PostgreSQL")
    monkeypatch.setattr(__import__("app.services.evidence", fromlist=["_ocr_image"]), "_ocr_image", lambda image: ("safe", [{"text": "safe", "x": 1, "y": 1, "width": 10, "height": 10}], 90.0))
    engagement_id = _create_engagement(client, lead_assessor)
    _add_assessor_member(db_session, engagement_id, demo_users)
    uploaded = client.post(f"/api/engagements/{engagement_id}/evidence", headers=login_headers(client, demo_users["assessor"].email), files={"file": ("screenshot.png", (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes(), "image/png")})
    evidence_id = uploaded.json()["id"]
    assessor_headers = login_headers(client, demo_users["assessor"].email)
    lead_headers = login_headers(client, lead_assessor.email)
    base = f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation"
    assert client.post(base + "/approve", headers=lead_headers, json={}).status_code == 403
    assert client.post(base + "/reject", headers=lead_headers, json={"comment": "not yours"}).status_code == 403
    approved = client.post(base + "/approve", headers=assessor_headers, json={})
    assert approved.status_code == 200
    row = db_session.execute(select(__import__("app.models", fromlist=["Evidence"]).Evidence).where(__import__("app.models", fromlist=["Evidence"]).Evidence.id == evidence_id)).scalar_one()
    assert row.status == "SANITISATION_APPROVED"
    assert row.sanitisation_decided_by == demo_users["assessor"].id
    assert row.sanitisation_decided_at is not None


def test_manual_check_confirmation_and_reject_comment(client, db_session, demo_users, lead_assessor, monkeypatch) -> None:
    from app.services import evidence as evidence_service
    monkeypatch.setattr(evidence_service, "_ocr_image", lambda image: ("safe", [{"text": "safe", "x": 1, "y": 1, "width": 10, "height": 10}], 42.0))
    engagement_id = _create_engagement(client, lead_assessor)
    _add_assessor_member(db_session, engagement_id, demo_users)
    upload = client.post(f"/api/engagements/{engagement_id}/evidence", headers=login_headers(client, demo_users["assessor"].email), files={"file": ("screenshot.png", (Path(__file__).parents[2] / "test-data" / "screenshot.png").read_bytes(), "image/png")})
    evidence_id = upload.json()["id"]
    base = f"/api/engagements/{engagement_id}/evidence/{evidence_id}/sanitisation"
    assessor_headers = login_headers(client, demo_users["assessor"].email)
    lead_headers = login_headers(client, lead_assessor.email)
    assert client.post(base + "/approve", headers=lead_headers, json={}).status_code == 403
    assert client.post(base + "/reject", headers=lead_headers, json={"comment": "not yours"}).status_code == 403
    assert client.post(base + "/approve", headers=assessor_headers, json={}).status_code == 400
    assert client.post(base + "/reject", headers=assessor_headers, json={}).status_code == 422
    rejected = client.post(base + "/reject", headers=assessor_headers, json={"comment": "Manual review required"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "SANITISATION_REJECTED"
