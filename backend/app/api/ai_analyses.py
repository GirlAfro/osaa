from datetime import UTC, datetime
import hashlib

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_db
from app.deps import get_current_user, get_membership, require_ai_consent, require_in_scope
from app.models import AIAnalysis, Criterion, Evidence, User
from app.schemas import AIAnalysisCreate, AIAnalysisOut
from app.services.ai import PROMPT_VERSION, QUEUED, run_analysis
from app.services.audit import log
from app.services.evidence import get_ai_ready_text

router = APIRouter(prefix="/api/engagements", tags=["ai-analyses"])


@router.post("/{engagement_id}/ai-analyses", response_model=AIAnalysisOut, status_code=202)
def create_analysis(
    engagement_id: int,
    payload: AIAnalysisCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AIAnalysis:
    get_membership(db, engagement_id, user)
    require_ai_consent(db, engagement_id, user)
    require_in_scope(db, engagement_id, payload.criterion_id, user)
    selected_ids = list(dict.fromkeys(payload.evidence_ids))
    criterion = db.get(Criterion, payload.criterion_id)
    evidence_rows = list(
        db.scalars(
            select(Evidence)
            .options(selectinload(Evidence.pages))
            .where(Evidence.id.in_(selected_ids), Evidence.engagement_id == engagement_id)
        ).all()
    )
    if len(evidence_rows) != len(selected_ids):
        raise HTTPException(status_code=409, detail="Selected evidence is not eligible for AI processing")
    if any(item.status != "SANITISATION_APPROVED" for item in evidence_rows):
        raise HTTPException(status_code=409, detail="Selected evidence is not eligible for AI processing")
    try:
        evidence_text = {item.id: get_ai_ready_text(item) for item in evidence_rows}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Selected evidence is not eligible for AI processing") from exc
    input_hashes = {
        str(evidence_id): hashlib.sha256(evidence_text[evidence_id].encode("utf-8")).hexdigest()
        for evidence_id in selected_ids
    }
    provider = (settings.ai_provider or "mock").strip().lower() or "mock"
    analysis = AIAnalysis(
        engagement_id=engagement_id,
        criterion_id=criterion.id,
        evidence_ids=selected_ids,
        input_hashes=input_hashes,
        provider=provider,
        model=settings.ai_model or "mock",
        prompt_version=PROMPT_VERSION,
        requested_by=user.id,
        requested_at=datetime.now(UTC),
        status=QUEUED,
    )
    db.add(analysis)
    db.flush()
    log(db, user, "ai_analysis_requested", "ai_analysis", str(analysis.id), engagement_id=engagement_id, criterion_id=criterion.id, evidence_ids=selected_ids)
    db.commit()
    db.refresh(analysis)
    background_tasks.add_task(run_analysis, analysis.id)
    return analysis


@router.get("/{engagement_id}/ai-analyses", response_model=list[AIAnalysisOut])
def list_analyses(
    engagement_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[AIAnalysis]:
    get_membership(db, engagement_id, user)
    return list(
        db.scalars(
            select(AIAnalysis)
            .where(AIAnalysis.engagement_id == engagement_id)
            .order_by(AIAnalysis.id.desc())
        ).all()
    )


@router.get("/{engagement_id}/ai-analyses/{analysis_id}", response_model=AIAnalysisOut)
def get_analysis(
    engagement_id: int,
    analysis_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AIAnalysis:
    get_membership(db, engagement_id, user)
    analysis = db.scalar(
        select(AIAnalysis).where(
            AIAnalysis.id == analysis_id,
            AIAnalysis.engagement_id == engagement_id,
        )
    )
    if analysis is None:
        raise HTTPException(status_code=404, detail="AI analysis not found")
    return analysis
