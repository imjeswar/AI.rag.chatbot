from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
import json
from datetime import datetime

from backend.database.session import get_db
from backend.database.models import User, Conversation, Message, Feedback, KnowledgeBase, Document
from backend.models.schemas import ChatRequest, ChatResponse, FeedbackRequest, ConversationResponse, MessageResponse
from backend.api.deps import get_current_user
from backend.rag.chat.orchestrator import RAGChatOrchestrator

router = APIRouter(prefix="/chat", tags=["Chat"])
orchestrator = RAGChatOrchestrator()

class UpdateConversationRequest(BaseModel):
    search_scope: Optional[str] = None
    selected_document_ids: Optional[List[int]] = None

@router.post("/", response_model=ChatResponse)
def chat_sync(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # 1. Resolve or create conversation
    if request.conversation_id:
        conversation = db.query(Conversation).filter(
            Conversation.id == request.conversation_id,
            Conversation.user_id == current_user.id
        ).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    else:
        # Resolve user's default knowledge base
        kb = db.query(KnowledgeBase).filter(KnowledgeBase.user_id == current_user.id).first()
        if not kb:
            kb = KnowledgeBase(user_id=current_user.id, name="Default Knowledge Base")
            db.add(kb)
            db.commit()
            db.refresh(kb)
            
        title = request.question[:40] + ("..." if len(request.question) > 40 else "")
        conversation = Conversation(user_id=current_user.id, title=title, knowledge_base_id=kb.id)
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    # Update search settings if sent in request
    if request.search_scope:
        conversation.search_scope = request.search_scope
    if request.selected_document_ids is not None:
        docs = db.query(Document).filter(Document.id.in_(request.selected_document_ids)).all()
        conversation.documents = docs
    db.commit()

    # 2. Save user message to SQL DB
    user_msg = Message(
        conversation_id=conversation.id,
        sender="user",
        text=request.question,
        sources=request.attachments
    )
    db.add(user_msg)
    db.commit()

    # 3. Call Orchestrator
    try:
        res = orchestrator.answer_question(
            db=db,
            user_id=current_user.id,
            conversation_id=conversation.id,
            question=request.question,
            stream=False,
            search_scope=conversation.search_scope,
            selected_document_ids=request.selected_document_ids
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error in RAG generation: {e}"
        )

    # 4. Save assistant response to DB
    assistant_msg = Message(
        conversation_id=conversation.id,
        sender="assistant",
        text=res["answer"],
        sources=json.dumps(res["sources"]),
        confidence=res["confidence"],
        confidence_reason=res.get("confidence_reason")
    )
    db.add(assistant_msg)
    db.commit()

    return ChatResponse(
        answer=res["answer"],
        sources=res["sources"],
        confidence=res["confidence"],
        confidence_reason=res.get("confidence_reason"),
        conversation_id=conversation.id
    )


@router.post("/stream")
def chat_stream(
    request: ChatRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # 1. Resolve or create conversation
    if request.conversation_id:
        conversation = db.query(Conversation).filter(
            Conversation.id == request.conversation_id,
            Conversation.user_id == current_user.id
        ).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    else:
        # Resolve user's default knowledge base
        kb = db.query(KnowledgeBase).filter(KnowledgeBase.user_id == current_user.id).first()
        if not kb:
            kb = KnowledgeBase(user_id=current_user.id, name="Default Knowledge Base")
            db.add(kb)
            db.commit()
            db.refresh(kb)
            
        title = request.question[:40] + ("..." if len(request.question) > 40 else "")
        conversation = Conversation(user_id=current_user.id, title=title, knowledge_base_id=kb.id)
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    # Update search settings if sent in request
    if request.search_scope:
        conversation.search_scope = request.search_scope
    if request.selected_document_ids is not None:
        docs = db.query(Document).filter(Document.id.in_(request.selected_document_ids)).all()
        conversation.documents = docs
    db.commit()

    # 2. Save user message
    user_msg = Message(
        conversation_id=conversation.id,
        sender="user",
        text=request.question,
        sources=request.attachments
    )
    db.add(user_msg)
    db.commit()

    # 3. Get Orchestrator outputs (stream + metadata)
    res = orchestrator.answer_question(
        db=db,
        user_id=current_user.id,
        conversation_id=conversation.id,
        question=request.question,
        stream=True,
        search_scope=conversation.search_scope,
        selected_document_ids=request.selected_document_ids
    )

    sources = res["sources"]
    confidence = res["confidence"]
    confidence_reason = res.get("confidence_reason")
    stream_generator = res["stream"]

    def event_generator():
        # First send metadata (sources, conversation_id, confidence, confidence_reason)
        metadata = {
            "conversation_id": conversation.id,
            "sources": sources,
            "confidence": confidence,
            "confidence_reason": confidence_reason
        }
        yield f"data: {json.dumps(metadata)}\n\n"

        # Stream actual textual chunks
        full_text_list = []
        for text_chunk in stream_generator:
            full_text_list.append(text_chunk)
            yield f"data: {json.dumps({'text': text_chunk})}\n\n"

        # Save assistant message at the end
        db_read = SessionLocal()  # Use fresh thread-local session for background write
        try:
            assistant_msg = Message(
                conversation_id=conversation.id,
                sender="assistant",
                text="".join(full_text_list),
                sources=json.dumps(sources),
                confidence=confidence,
                confidence_reason=confidence_reason
            )
            db_read.add(assistant_msg)
            db_read.commit()
        except Exception as e:
            db_read.rollback()
        finally:
            db_read.close()

    # Create thread-local Session factory to support SSE writing
    from backend.database.session import SessionLocal

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.put("/history/{conversation_id}")
def update_conversation(
    conversation_id: int,
    request: UpdateConversationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id
    ).first()
    
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
        
    if request.search_scope is not None:
        conv.search_scope = request.search_scope
        
    if request.selected_document_ids is not None:
        docs = db.query(Document).filter(Document.id.in_(request.selected_document_ids)).all()
        conv.documents = docs
        
    db.commit()
    return {"message": "Conversation updated successfully"}


@router.get("/history", response_model=List[ConversationResponse])
def get_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    history = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.created_at.desc())
        .all()
    )
    return history


@router.get("/history/{conversation_id}/messages", response_model=List[MessageResponse])
def get_messages(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id
    ).first()
    
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
        
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .all()
    )
    return messages


@router.delete("/history/{conversation_id}")
def delete_history(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id
    ).first()
    
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
        
    db.delete(conv)
    db.commit()
    return {"message": "Conversation history deleted successfully"}


@router.post("/feedback")
def submit_feedback(
    feedback_in: FeedbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify message belongs to current user's conversations
    message = db.query(Message).join(Conversation).filter(
        Message.id == feedback_in.message_id,
        Conversation.user_id == current_user.id
    ).first()
    
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    # Save feedback
    db_feedback = Feedback(
        message_id=feedback_in.message_id,
        rating=feedback_in.rating,
        feedback=feedback_in.feedback
    )
    db.add(db_feedback)
    db.commit()
    return {"message": "Feedback submitted successfully"}
