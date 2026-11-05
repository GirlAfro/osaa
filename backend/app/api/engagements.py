from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership
from app.models import AuditLog, Engagement, User
from app.schemas import SanitiseTextRequest, SanitiseTextResponse
from app.services.audit import log
from app.services.masking import DETECTOR_VERSION, sanitize_pan_candidates

router = APIRouter(prefix="/api/engagements", tags=["engagements"])


@router.post("/{engagement_id}/sanitise", response_model=SanitiseTextResponse)
def sanitise_text(
    engagement_id: int,
    payload: SanitiseTextRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, object]:
    engagement = db.get(Engagement, engagement_id)
    if engagement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement not found",
        )

    get_membership(db, engagement_id, user)

    sanitised_text, candidate_count, warnings = sanitize_pan_candidates(payload.text)
    success = "success"
    if candidate_count == 0:
        warnings.append("No PAN candidate matches were detected; this result is a low-confidence heuristic only.")
        success = "no_candidate"

    log(
        db,
        user,
        "pan_redact",
        "engagement",
        str(engagement_id),
        engagement_id=engagement_id,
        candidate_count=candidate_count,
        detector_version=DETECTOR_VERSION,
        status=success,
    )
    db.commit()

    return {
        "sanitised_text": sanitised_text,
        "candidate_count": candidate_count,
        "warnings": warnings,
        "detector_version": DETECTOR_VERSION,
    }
