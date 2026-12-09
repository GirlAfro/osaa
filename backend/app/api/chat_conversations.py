from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user, get_membership
from app.models import AIChatMessage, AIConversation, User
from app.schemas import ChatMessageOut, ConversationOut
from app.services.audit import log

router = APIRouter(prefix="/api/engagements", tags=["ai-chat"])


def owned(db: Session, engagement_id: int, conversation_id: int, user: User) -> AIConversation:
    get_membership(db, engagement_id, user)
    item = db.scalar(select(AIConversation).where(
        AIConversation.id == conversation_id,
        AIConversation.engagement_id == engagement_id,
        AIConversation.user_id == user.id,
    ))
    if item is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return item


@router.get("/{engagement_id}/chat/conversations", response_model=list[ConversationOut])
def list_conversations(engagement_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[AIConversation]:
    get_membership(db, engagement_id, user)
    return list(db.scalars(select(AIConversation).where(
        AIConversation.engagement_id == engagement_id, AIConversation.user_id == user.id
    ).order_by(AIConversation.updated_at.desc(), AIConversation.id.desc())).all())


@router.get("/{engagement_id}/chat/conversations/{conversation_id}/messages", response_model=list[ChatMessageOut])
def conversation_messages(engagement_id: int, conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[AIChatMessage]:
    item = owned(db, engagement_id, conversation_id, user)
    return list(db.scalars(select(AIChatMessage).where(
        AIChatMessage.conversation_id == item.id
    ).order_by(AIChatMessage.created_at, AIChatMessage.id)).all())


@router.delete("/{engagement_id}/chat/conversations/{conversation_id}", status_code=204)
def delete_conversation(engagement_id: int, conversation_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> Response:
    item = owned(db, engagement_id, conversation_id, user)
    log(db, user, "conversation_deleted", "ai_conversation", str(item.id), engagement_id=engagement_id,
        conversation_id=item.id)
    db.delete(item)
    db.commit()
    return Response(status_code=204)
