from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image
from pypdf import PdfReader
import pypdfium2 as pdfium
import pytesseract
from pytesseract import Output
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Evidence, EvidencePage, EvidencePageWord, PanDetection
from app.services.masking import (
    pan_word_indexes_with_diagnostics,
    scan_pan_candidates_with_diagnostics,
)


def get_ai_ready_text(evidence: Evidence) -> str:
    if evidence.status != "SANITISATION_APPROVED":
        raise ValueError("Evidence sanitisation must be approved before AI access")
    return "\n".join(page.text for page in evidence.pages)

ALLOWED_TYPES = {
    "application/pdf": (b"%PDF-", ".pdf"),
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    "image/jpeg": (b"\xff\xd8\xff", ".jpg"),
}
def detect_type(content_type: str | None, signature: bytes) -> tuple[str, str] | None:
    for media_type, (magic, suffix) in ALLOWED_TYPES.items():
        if content_type == media_type and signature.startswith(magic):
            return media_type, suffix
    return None


def upload_root() -> Path:
    root = Path(settings.upload_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    return root


def redacted_image_file(evidence: Evidence) -> Path | None:
    if not evidence.redacted_image_path:
        return None
    root = upload_root()
    redacted = Path(evidence.redacted_image_path).resolve()
    original = Path(evidence.storage_path).resolve() if evidence.storage_path else None
    if not redacted.is_relative_to(root) or redacted == original or not redacted.is_file():
        return None
    return redacted


def _raise_too_large(detail: str) -> None:
    raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=detail)


def _check_image_size(image: Image.Image) -> None:
    width, height = image.size
    if width > settings.max_image_pixels or height > settings.max_image_pixels:
        _raise_too_large("Image dimensions must not exceed 4000x4000 pixels")
    if width * height > settings.max_image_pixels * settings.max_image_pixels:
        _raise_too_large("Image pixel count exceeds the configured Pillow limit")


def _ocr_image(image: Image.Image) -> tuple[str, list[dict[str, int | str]], float]:
    _check_image_size(image)
    data = pytesseract.image_to_data(image, lang="eng", output_type=Output.DICT)
    words: list[dict[str, int | str]] = []
    text_parts: list[str] = []
    confidences: list[float] = []
    for index, value in enumerate(data.get("text", [])):
        text = value.strip()
        if not text:
            continue
        text_parts.append(text)
        try:
            confidence = float(data.get("conf", [])[index])
        except (IndexError, TypeError, ValueError):
            confidence = -1.0
        if confidence >= 0:
            confidences.append(confidence)
        words.append(
            {
                "text": text,
                "x": int(data["left"][index]),
                "y": int(data["top"][index]),
                "width": int(data["width"][index]),
                "height": int(data["height"][index]),
            }
        )
    raw_text = " ".join(text_parts)
    sanitised_text, _, _, text_luhn_failures = scan_pan_candidates_with_diagnostics(raw_text)
    word_indexes, word_luhn_failures = pan_word_indexes_with_diagnostics(words)
    for index in word_indexes:
        words[index]["text"] = "[PAN_REDACTED]"
    mean_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    return sanitised_text, words, mean_confidence, max(word_luhn_failures, text_luhn_failures)


def _store_ocr(
    page: EvidencePage,
    text: str,
    words: list[dict[str, int | str]],
    confidence: float,
    luhn_failed_count: int = 0,
) -> None:
    page.text = text
    page.method = "ocr"
    page.ocr_confidence = confidence
    page.boxes.extend(EvidencePageWord(**word) for word in words)
    page.detections.append(
        PanDetection(
            count=text.count("[PAN_REDACTED]"),
            method="ocr",
            ocr_confidence=confidence,
        )
    )
    if luhn_failed_count:
        page.detections.append(
            PanDetection(count=luhn_failed_count, method="luhn_failed", ocr_confidence=confidence)
        )


def _store_text(page: EvidencePage, text: str) -> int:
    sanitised, count, _, luhn_failed_count = scan_pan_candidates_with_diagnostics(text)
    page.text = sanitised
    page.detections.append(
        PanDetection(count=count, method="pdf_text", ocr_confidence=None)
    )
    if luhn_failed_count:
        page.detections.append(PanDetection(count=luhn_failed_count, method="luhn_failed", ocr_confidence=None))
    return luhn_failed_count


def _unpack_ocr_result(result: tuple[object, ...]) -> tuple[str, list[dict[str, int | str]], float, int]:
    text, words, confidence = result[:3]
    luhn_failed_count = int(result[3]) if len(result) > 3 else 0
    return str(text), list(words), float(confidence), luhn_failed_count


def _redact_image(source: Path, words: list[dict[str, int | str]], destination: Path) -> None:
    with Image.open(source) as image:
        redacted = image.convert("RGB")
        from PIL import ImageDraw

        draw = ImageDraw.Draw(redacted)
        for word in words:
            if word["text"] == "[PAN_REDACTED]":
                x, y = int(word["x"]), int(word["y"])
                draw.rectangle((x, y, x + int(word["width"]), y + int(word["height"])), fill="black")
        redacted.save(destination, format="PNG")


def _ocr_pdf_page(path: Path, page_number: int) -> tuple[str, list[dict[str, int | str]], float]:
    document = pdfium.PdfDocument(str(path))
    try:
        page = document[page_number - 1]
        width, height = page.get_size()
        scale = min(2.0, settings.max_image_pixels / max(width, height))
        if width * scale > settings.max_image_pixels or height * scale > settings.max_image_pixels:
            _raise_too_large("Rendered PDF page dimensions must not exceed 4000x4000 pixels")
        image = page.render(scale=scale).to_pil()
        return _ocr_image(image)
    finally:
        document.close()


def _extract_pages(evidence: Evidence, path: Path, detected_type: str, db: Session) -> None:
    if detected_type in {"image/png", "image/jpeg"}:
        Image.MAX_IMAGE_PIXELS = settings.max_image_pixels * settings.max_image_pixels
        try:
            with Image.open(path) as image:
                text, words, confidence, luhn_failed_count = _unpack_ocr_result(_ocr_image(image))
        except Image.DecompressionBombError as exc:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Image pixel count exceeds the configured Pillow limit",
            ) from exc
        page = EvidencePage(evidence_id=evidence.id, page_number=1, text="", method="ocr")
        evidence.pages.append(page)
        _store_ocr(page, text, words, confidence, luhn_failed_count)
        redacted_path = upload_root() / f"{uuid.uuid4().hex}.redacted.png"
        _redact_image(path, words, redacted_path)
        evidence.redacted_image_path = str(redacted_path)
        evidence.manual_check_required = (
            confidence < settings.ocr_confidence_threshold or luhn_failed_count > 0
        )
        evidence.status = "SANITISATION_PENDING"
        return

    reader = PdfReader(str(path))
    if len(reader.pages) > settings.max_pdf_ocr_pages:
        _raise_too_large(f"PDFs must not contain more than {settings.max_pdf_ocr_pages} pages")
    ocr_confidences: list[float] = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        page_record = EvidencePage(
            evidence_id=evidence.id,
            page_number=page_number,
            text="",
            method="pdf_text" if text else "NEEDS_OCR",
        )
        evidence.pages.append(page_record)
        db.flush()
        if not text:
            ocr_text, words, confidence, luhn_failed_count = _unpack_ocr_result(
                _ocr_pdf_page(path, page_number)
            )
            _store_ocr(page_record, ocr_text, words, confidence, luhn_failed_count)
            ocr_confidences.append(confidence)
            if luhn_failed_count:
                evidence.manual_check_required = True
        else:
            if _store_text(page_record, text):
                evidence.manual_check_required = True
    evidence.manual_check_required = evidence.manual_check_required or any(
        confidence < settings.ocr_confidence_threshold for confidence in ocr_confidences
    )
    evidence.status = "SANITISATION_PENDING"


def save_upload(
    upload: UploadFile,
    content_type: str | None,
    engagement_id: int,
    uploader_id: int,
    criterion_id: int | None,
    db: Session,
) -> Evidence:
    maximum = settings.max_upload_mb * 1024 * 1024
    root = upload_root()
    temporary = root / f".{uuid.uuid4().hex}.part"
    digest = hashlib.sha256()
    size = 0
    prefix = b""
    final_path: Path | None = None
    try:
        with temporary.open("wb") as output:
            while chunk := upload.file.read(1024 * 1024):
                size += len(chunk)
                if size > maximum:
                    _raise_too_large("File exceeds the configured size limit")
                if len(prefix) < 16:
                    prefix += chunk[: 16 - len(prefix)]
                digest.update(chunk)
                output.write(chunk)
        detected = detect_type(content_type, prefix)
        if detected is None:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="File type or signature is not supported")
        detected_type, suffix = detected
        final_path = root / f"{uuid.uuid4().hex}{suffix}"
        temporary.replace(final_path)
        evidence = Evidence(
            engagement_id=engagement_id,
            criterion_id=criterion_id,
            type="document",
            title=upload.filename or "Uploaded evidence",
            collected_by=uploader_id,
            collected_at=datetime.now(UTC),
            storage_path=str(final_path),
            sha256=digest.hexdigest(),
            size_bytes=size,
            content_type=detected_type,
            notes=None,
            status="UPLOADED",
        )
        db.add(evidence)
        db.flush()
        try:
            _extract_pages(evidence, final_path, detected_type, db)
        except HTTPException:
            raise
        except Exception as exc:
            evidence.status = "FAILED"
            evidence.failure_reason = "OCR processing failed"
        return evidence
    except Exception:
        if temporary.exists():
            temporary.unlink()
        if final_path is not None and final_path.exists():
            final_path.unlink()
        raise
