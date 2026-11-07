from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Evidence, EvidencePage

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
    root.chmod(0o700)
    return root


def save_upload(upload: UploadFile, content_type: str | None, engagement_id: int, uploader_id: int, criterion_id: int | None, db: Session) -> Evidence:
    maximum = settings.max_upload_mb * 1024 * 1024
    root = upload_root()
    temporary = root / f".{uuid.uuid4().hex}.part"
    digest = hashlib.sha256()
    size = 0
    prefix = b""
    try:
        with temporary.open("wb") as output:
            while chunk := upload.file.read(1024 * 1024):
                size += len(chunk)
                if size > maximum:
                    raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File exceeds the configured size limit")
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
        if detected_type == "application/pdf":
            try:
                reader = PdfReader(str(final_path))
                for page_number, page in enumerate(reader.pages, start=1):
                    text = (page.extract_text() or "").strip()
                    db.add(EvidencePage(evidence_id=evidence.id, page_number=page_number, text=text, method="pdf_text" if text else "NEEDS_OCR"))
                evidence.status = "EXTRACTED"
            except Exception:
                evidence.status = "FAILED"
        return evidence
    except Exception:
        if temporary.exists():
            temporary.unlink()
        raise
