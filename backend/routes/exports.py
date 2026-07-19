import logging
import json
from fastapi import APIRouter, Depends, HTTPException, status, Response
from sqlalchemy.orm import Session
from backend.database.session import get_db
from backend.database.models import User, Message, Document, Conversation
from backend.models.schemas import ExportPayloadRequest, StructuredDocument
from backend.models.enums import ExportFormat, DocumentTemplate
from backend.api.deps import get_current_user
from backend.services.export_service import DocumentExportService
from backend.rag.pipeline.formatter import ResponseFormatter

from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/exports", tags=["Exports"])

@router.post("")
@router.post("/")
def export_document(
    request: ExportPayloadRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Unified future-proof export endpoint.
    Exports AI responses, conversation threads, or workspace documents into PDF, DOCX, HTML, or Markdown.
    """
    doc_to_export: Optional[StructuredDocument] = None

    # 1. Direct StructuredDocument payload
    if request.structured_doc:
        doc_to_export = request.structured_doc

    # 2. Source = "response" (Message ID)
    elif request.source == "response":
        msg = None
        if request.response_id:
            msg = db.query(Message).filter(Message.id == request.response_id).first()
        if not msg and request.conversation_id:
            msg = db.query(Message).filter(Message.conversation_id == request.conversation_id, Message.sender == "assistant").order_by(Message.created_at.desc()).first()
        if not msg:
            msg = db.query(Message).join(Conversation).filter(Conversation.user_id == current_user.id, Message.sender == "assistant").order_by(Message.created_at.desc()).first()
            
        if not msg:
            raise HTTPException(status_code=404, detail="Response message not found.")
        doc_to_export = ResponseFormatter.parse_to_structured_document(
            title=request.title or "AI Response Report",
            content=str(msg.text)
        )


    # 3. Source = "conversation" (Conversation ID)
    elif request.source == "conversation" and request.conversation_id:
        conv = db.query(Conversation).filter(
            Conversation.id == request.conversation_id,
            Conversation.user_id == current_user.id
        ).first()
        if not conv:
            raise HTTPException(status_code=404, detail=f"Conversation {request.conversation_id} not found.")

        messages = db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at.asc()).all()
        conv_title_str = str(conv.title) if conv.title else "Conversation Export"
        full_text = f"# Conversation: {conv_title_str}\n\n"
        for m in messages:
            full_text += f"### {str(m.sender).title()}\n{str(m.text)}\n\n"

        doc_to_export = ResponseFormatter.parse_to_structured_document(
            title=conv_title_str,
            content=full_text
        )

    # 4. Source = "content" raw text
    elif request.content:
        doc_to_export = ResponseFormatter.parse_to_structured_document(
            title=request.title or "AI Document",
            content=request.content
        )

    if not doc_to_export:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid export request. Provide structured_doc, response_id, conversation_id, or raw content."
        )


    # Convert to requested format
    fmt = request.format
    template = request.template or DocumentTemplate.GENERIC

    if fmt == ExportFormat.PDF:
        pdf_bytes = DocumentExportService.export_to_pdf(doc_to_export, template=template)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{request.title}.pdf"'}
        )

    elif fmt == ExportFormat.DOCX:
        docx_bytes = DocumentExportService.export_to_docx(doc_to_export)
        return Response(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="{request.title}.docx"'}
        )

    elif fmt == ExportFormat.HTML:
        html_str = DocumentExportService.export_to_html(doc_to_export)
        return Response(
            content=html_str,
            media_type="text/html",
            headers={"Content-Disposition": f'attachment; filename="{request.title}.html"'}
        )

    else: # MARKDOWN / TXT
        md_str = DocumentExportService.export_to_markdown(doc_to_export)
        return Response(
            content=md_str,
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="{request.title}.md"'}
        )
