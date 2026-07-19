from fastapi import APIRouter, Depends, HTTPException, status, Header
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
import json
from datetime import datetime

from backend.database.session import get_db, SessionLocal
from backend.database.models import User, Conversation, Message, Feedback, KnowledgeBase, Document, Workspace
from backend.models.schemas import (
    ChatRequest, ChatResponse, FeedbackRequest, ConversationResponse, MessageResponse, RequestContext
)
from backend.api.deps import get_current_user
from backend.rag.chat.orchestrator import RAGChatOrchestrator
from backend.services.attachment_service import AttachmentService

router = APIRouter(prefix="/chat", tags=["Chat"])
orchestrator = RAGChatOrchestrator()

class UpdateConversationRequest(BaseModel):
    search_scope: Optional[str] = None
    selected_document_ids: Optional[List[int]] = None

def _ensure_workspace(db: Session, workspace_id: str):
    ws = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if not ws:
        ws = Workspace(
            id=workspace_id,
            name=f"Workspace ({workspace_id})",
            default_llm="gpt-4o-mini",
            default_embedding="text-embedding-3-small",
            theme="dark"
        )
        db.add(ws)
        db.commit()
        db.refresh(ws)
    return ws


@router.post("", response_model=ChatResponse)
@router.post("/", response_model=ChatResponse)
def chat_sync(
    request: ChatRequest,
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = request.workspace_id or x_workspace_id or "default-workspace"
    _ensure_workspace(db, ws_id)

    # 1. Resolve or create conversation
    if request.conversation_id:
        conversation = db.query(Conversation).filter(
            Conversation.id == request.conversation_id,
            Conversation.user_id == current_user.id,
            Conversation.workspace_id == ws_id
        ).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found in active workspace")
    else:
        kb = db.query(KnowledgeBase).filter(KnowledgeBase.user_id == current_user.id).first()
        if not kb:
            kb = KnowledgeBase(user_id=current_user.id, name="Default Knowledge Base")
            db.add(kb)
            db.commit()
            db.refresh(kb)
            
        title = request.question[:40] + ("..." if len(request.question) > 40 else "")
        conversation = Conversation(
            user_id=current_user.id,
            workspace_id=ws_id,
            title=title,
            knowledge_base_id=kb.id
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    if request.search_scope:
        conversation.search_scope = request.search_scope

    filtered_doc_ids = None
    if request.selected_document_ids is not None:
        docs = db.query(Document).filter(
            Document.id.in_(request.selected_document_ids),
            Document.user_id == current_user.id,
            Document.workspace_id == ws_id
        ).all()
        conversation.documents = docs
        filtered_doc_ids = [d.id for d in docs]
    db.commit()

    # 2. Serialize user attachments using AttachmentService
    sources_payload = None
    if isinstance(request.attachments, list):
        sources_payload = AttachmentService.serialize_attachments(request.attachments)
    elif isinstance(request.attachments, str):
        sources_payload = request.attachments

    # Save user message
    user_msg = Message(
        conversation_id=conversation.id,
        sender="user",
        text=request.question,
        sources=sources_payload
    )
    db.add(user_msg)
    db.commit()

    # 3. Create RequestContext and call Orchestrator
    context = RequestContext(
        workspace_id=ws_id,
        user_id=current_user.id,
        conversation_id=conversation.id,
        search_scope=conversation.search_scope,
        selected_documents=filtered_doc_ids
    )

    try:
        res = orchestrator.answer_question(
            db=db,
            context=context,
            question=request.question,
            stream=False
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
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = request.workspace_id or x_workspace_id or "default-workspace"
    _ensure_workspace(db, ws_id)

    # 1. Resolve or create conversation
    if request.conversation_id:
        conversation = db.query(Conversation).filter(
            Conversation.id == request.conversation_id,
            Conversation.user_id == current_user.id,
            Conversation.workspace_id == ws_id
        ).first()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found in active workspace")
    else:
        kb = db.query(KnowledgeBase).filter(KnowledgeBase.user_id == current_user.id).first()
        if not kb:
            kb = KnowledgeBase(user_id=current_user.id, name="Default Knowledge Base")
            db.add(kb)
            db.commit()
            db.refresh(kb)
            
        title = request.question[:40] + ("..." if len(request.question) > 40 else "")
        conversation = Conversation(
            user_id=current_user.id,
            workspace_id=ws_id,
            title=title,
            knowledge_base_id=kb.id
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)

    if request.search_scope:
        conversation.search_scope = request.search_scope

    filtered_doc_ids = None
    if request.selected_document_ids is not None:
        docs = db.query(Document).filter(
            Document.id.in_(request.selected_document_ids),
            Document.user_id == current_user.id,
            Document.workspace_id == ws_id
        ).all()
        conversation.documents = docs
        filtered_doc_ids = [d.id for d in docs]
    db.commit()

    # 2. Serialize user attachments
    sources_payload = None
    if isinstance(request.attachments, list):
        sources_payload = AttachmentService.serialize_attachments(request.attachments)
    elif isinstance(request.attachments, str):
        sources_payload = request.attachments

    user_msg = Message(
        conversation_id=conversation.id,
        sender="user",
        text=request.question,
        sources=sources_payload
    )
    db.add(user_msg)
    db.commit()

    # 3. Create RequestContext and call Orchestrator
    context = RequestContext(
        workspace_id=ws_id,
        user_id=current_user.id,
        conversation_id=conversation.id,
        search_scope=conversation.search_scope,
        selected_documents=filtered_doc_ids
    )

    res = orchestrator.answer_question(
        db=db,
        context=context,
        question=request.question,
        stream=True
    )

    sources = res["sources"]
    confidence = res["confidence"]
    confidence_reason = res.get("confidence_reason")
    stream_generator = res["stream"]

    def event_generator():
        metadata = {
            "conversation_id": conversation.id,
            "sources": sources,
            "confidence": confidence,
            "confidence_reason": confidence_reason
        }
        yield f"data: {json.dumps(metadata)}\n\n"

        full_text_list = []
        for text_chunk in stream_generator:
            full_text_list.append(text_chunk)
            yield f"data: {json.dumps({'text': text_chunk})}\n\n"

        db_read = SessionLocal()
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
        except Exception:
            db_read.rollback()
        finally:
            db_read.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.put("/history/{conversation_id}")
@router.put("/history/{conversation_id}/")
def update_conversation(

    conversation_id: int,
    request: UpdateConversationRequest,
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
        Conversation.workspace_id == ws_id
    ).first()
    
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found in active workspace")
        
    if request.search_scope is not None:
        conv.search_scope = request.search_scope
        
    if request.selected_document_ids is not None:
        docs = db.query(Document).filter(
            Document.id.in_(request.selected_document_ids),
            Document.user_id == current_user.id,
            Document.workspace_id == ws_id
        ).all()
        conv.documents = docs
        
    db.commit()
    return {"message": "Conversation updated successfully"}


@router.get("/history", response_model=List[ConversationResponse])
def get_history(
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    history = (
        db.query(Conversation)
        .filter(
            Conversation.user_id == current_user.id,
            Conversation.workspace_id == ws_id
        )
        .order_by(Conversation.created_at.desc())
        .all()
    )
    return history


@router.get("/history/{conversation_id}/messages", response_model=List[MessageResponse])
def get_messages(
    conversation_id: int,
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
        Conversation.workspace_id == ws_id
    ).first()
    
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found in active workspace")
        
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
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
        Conversation.workspace_id == ws_id
    ).first()
    
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found in active workspace")
        
    db.delete(conv)
    db.commit()
    return {"message": "Conversation history deleted successfully"}


@router.post("/feedback")
def submit_feedback(
    feedback_in: FeedbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    message = db.query(Message).join(Conversation).filter(
        Message.id == feedback_in.message_id,
        Conversation.user_id == current_user.id
    ).first()
    
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")

    db_feedback = Feedback(
        message_id=feedback_in.message_id,
        rating=feedback_in.rating,
        feedback=feedback_in.feedback
    )
    db.add(db_feedback)
    db.commit()
    return {"message": "Feedback submitted successfully"}
