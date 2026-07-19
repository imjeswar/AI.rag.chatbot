from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, BackgroundTasks, Header
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel
import os
import re
import requests
import time
import logging
from bs4 import BeautifulSoup
from youtube_transcript_api import YouTubeTranscriptApi

from backend.database.session import get_db
from backend.database.models import User, Document, DocumentMetadata, KnowledgeBase, Workspace
from backend.models.schemas import DocumentResponse
from backend.api.deps import get_current_user
from backend.storage.factory import get_storage_provider
from backend.services.doc_service import process_and_index_document, delete_document_from_system

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents"])

class URLUploadRequest(BaseModel):
    url: str

def extract_youtube_video_id(url: str) -> str | None:
    patterns = [
        r'(?:https?:\/\/)?(?:www\.)?youtube\.com\/watch\?v=([^&\s]+)',
        r'(?:https?:\/\/)?(?:www\.)?youtu\.be\/([^\?\s]+)',
        r'(?:https?:\/\/)?(?:www\.)?youtube\.com\/embed\/([^&\s]+)',
        r'(?:https?:\/\/)?(?:www\.)?youtube\.com\/v\/([^&\s]+)'
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None

def get_youtube_transcript(video_id: str) -> str:
    try:
        transcript = YouTubeTranscriptApi.get_transcript(video_id)
        full_text = " ".join([t['text'] for t in transcript])
        from backend.rag.loaders.parsers import clean_text
        return clean_text(full_text)
    except Exception as e:
        raise ValueError(f"Failed to fetch YouTube transcript: {e}")

def get_webpage_text(url: str) -> str:
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, "html.parser")
        for block in soup(["script", "style", "nav", "footer", "header", "aside"]):
            block.decompose()
            
        text = soup.get_text()
        lines = (line.strip() for line in text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        
        from backend.rag.loaders.parsers import clean_text
        return clean_text(" ".join(chunk for chunk in chunks if chunk))
    except Exception as e:
        raise ValueError(f"Failed to fetch webpage text: {e}")

def _ensure_workspace_exists(db: Session, workspace_id: str):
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


@router.post("/upload", response_model=DocumentResponse)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    relative_path: Optional[str] = None,
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    _ensure_workspace_exists(db, ws_id)

    filename = file.filename
    if not filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid filename")

    _, file_ext = os.path.splitext(filename)
    file_type = file_ext.lower().replace(".", "")
    allowed_types = ["pdf", "docx", "doc", "pptx", "ppt", "csv", "txt", "png", "jpg", "jpeg", "gif", "webp"]

    if file_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{file_type}'. Supported types: {allowed_types}"
        )

    # Determine database filename and storage filename
    db_filename = relative_path if relative_path else filename
    safe_storage_filename = db_filename.replace("..", "").replace("/", "_").replace("\\", "_")

    # 1. Read file bytes
    try:
        file_bytes = await file.read()
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read file bytes: {e}"
        )

    # 2. Save physical file via StorageProvider
    try:
        storage = get_storage_provider()
        storage_path = storage.save_file(file_bytes, f"{current_user.id}/{safe_storage_filename}")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save file: {e}"
        )

    # Resolve or create default Knowledge Base
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.user_id == current_user.id).first()
    if not kb:
        kb = KnowledgeBase(user_id=current_user.id, name="Default Knowledge Base")
        db.add(kb)
        db.commit()
        db.refresh(kb)

    # 3. Create Document DB record
    db_doc = Document(
        user_id=current_user.id,
        workspace_id=ws_id,
        knowledge_base_id=kb.id,
        filename=db_filename,
        type=file_type,
        source_type=file_type,
        size=len(file_bytes),
        status="queued",
        storage_path=storage_path
    )
    db.add(db_doc)
    db.commit()
    db.refresh(db_doc)

    # 4. Trigger processing in the background
    background_tasks.add_task(
        process_and_index_document,
        document_id=db_doc.id,
        user_id=current_user.id
    )

    return db_doc


@router.post("/url", response_model=DocumentResponse)
async def upload_url(
    request: URLUploadRequest,
    background_tasks: BackgroundTasks,
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    _ensure_workspace_exists(db, ws_id)
    url = str(request.url).strip()
    
    # Resolve or create default Knowledge Base
    kb = db.query(KnowledgeBase).filter(KnowledgeBase.user_id == current_user.id).first()
    if not kb:
        kb = KnowledgeBase(user_id=current_user.id, name="Default Knowledge Base")
        db.add(kb)
        db.commit()
        db.refresh(kb)
        
    try:
        video_id = extract_youtube_video_id(url)
        if video_id:
            content_text = get_youtube_transcript(video_id)
            db_filename = f"YouTube: {video_id}"
            storage_filename = f"youtube_{video_id}_{int(time.time())}.txt"
            source_type = "youtube"
            
            metadata_dict = {
                "title": f"YouTube Video {video_id}",
                "author": "YouTube",
                "url": url,
                "duration": "N/A",
                "thumbnail": f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg"
            }
        else:
            content_text = get_webpage_text(url)
            from urllib.parse import urlparse
            parsed_url = urlparse(url)
            domain = parsed_url.netloc.replace(":", "_").replace(".", "_")
            db_filename = f"Web: {parsed_url.netloc}{parsed_url.path[:20]}"
            storage_filename = f"web_{domain}_{int(time.time())}.txt"
            source_type = "website"
            
            metadata_dict = {
                "title": f"Webpage from {parsed_url.netloc}",
                "author": parsed_url.netloc,
                "url": url
            }
            
        if not content_text.strip():
            raise HTTPException(status_code=400, detail="No readable text content found at the URL.")
            
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to extract content from URL: {str(e)}"
        )

    # Save physical file
    try:
        storage = get_storage_provider()
        file_bytes = content_text.encode("utf-8")
        storage_path = storage.save_file(file_bytes, f"{current_user.id}/{storage_filename}")
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save URL content file: {e}"
        )

    # Create Document record
    db_doc = Document(
        user_id=current_user.id,
        workspace_id=ws_id,
        knowledge_base_id=kb.id,
        filename=db_filename,
        type="txt",
        source_type=source_type,
        size=len(file_bytes),
        status="queued",
        storage_path=storage_path
    )
    db.add(db_doc)
    db.commit()
    db.refresh(db_doc)

    # Create DocumentMetadata record
    db_meta = DocumentMetadata(
        document_id=db_doc.id,
        title=metadata_dict.get("title"),
        author=metadata_dict.get("author"),
        url=metadata_dict.get("url"),
        duration=metadata_dict.get("duration"),
        thumbnail=metadata_dict.get("thumbnail")
    )
    db.add(db_meta)
    db.commit()

    # Trigger indexing in background
    background_tasks.add_task(
        process_and_index_document,
        document_id=db_doc.id,
        user_id=current_user.id
    )

    return db_doc


@router.get("", response_model=List[DocumentResponse])
@router.get("/", response_model=List[DocumentResponse])
def get_documents(
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    docs = db.query(Document).filter(
        Document.user_id == current_user.id,
        Document.workspace_id == ws_id
    ).all()
    return docs


@router.delete("/{document_id}")
def delete_document(
    document_id: int,
    x_workspace_id: Optional[str] = Header(default="default-workspace", alias="X-Workspace-Id"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    ws_id = x_workspace_id or "default-workspace"
    success = delete_document_from_system(db, document_id, current_user.id, workspace_id=ws_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document with ID {document_id} not found in workspace '{ws_id}' or permission denied."
        )
    return {"message": "Document successfully deleted"}
