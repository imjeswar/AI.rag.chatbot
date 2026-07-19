import uuid
import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.database.models import Workspace, Document, Conversation
from backend.models.schemas import WorkspaceCreate, WorkspaceUpdate, WorkspaceResponse
from backend.rag.vectorstore.factory import get_vector_store_provider
from backend.storage.factory import get_storage_provider

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.get("", response_model=List[WorkspaceResponse])
@router.get("/", response_model=List[WorkspaceResponse])
def list_workspaces(db: Session = Depends(get_db)):
    workspaces = db.query(Workspace).order_by(Workspace.created_at.asc()).all()
    if not workspaces:
        # Guarantee default workspace exists
        default_ws = Workspace(
            id="default-workspace",
            name="Default Workspace",
            default_llm="gpt-4o-mini",
            default_embedding="text-embedding-3-small",
            theme="dark"
        )
        db.add(default_ws)
        db.commit()
        db.refresh(default_ws)
        workspaces = [default_ws]
    return workspaces


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace(ws_in: WorkspaceCreate, db: Session = Depends(get_db)):
    ws_id = ws_in.id or f"ws-{uuid.uuid4().hex[:8]}"
    existing = db.query(Workspace).filter(Workspace.id == ws_id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Workspace with ID '{ws_id}' already exists."
        )

    workspace = Workspace(
        id=ws_id,
        name=ws_in.name,
        default_llm=ws_in.default_llm or "gpt-4o-mini",
        default_embedding=ws_in.default_embedding or "text-embedding-3-small",
        theme=ws_in.theme or "dark"
    )
    db.add(workspace)
    db.commit()
    db.refresh(workspace)
    logger.info(f"[Workspace API] Created workspace '{workspace.name}' (ID: {workspace.id})")
    return workspace


@router.put("/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace(workspace_id: str, ws_in: WorkspaceUpdate, db: Session = Depends(get_db)):
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if not workspace:
        raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")

    if ws_in.name is not None:
        workspace.name = ws_in.name
    if ws_in.default_llm is not None:
        workspace.default_llm = ws_in.default_llm
    if ws_in.default_embedding is not None:
        workspace.default_embedding = ws_in.default_embedding
    if ws_in.theme is not None:
        workspace.theme = ws_in.theme

    db.commit()
    db.refresh(workspace)
    logger.info(f"[Workspace API] Updated workspace '{workspace_id}'")
    return workspace


@router.delete("/{workspace_id}")
def delete_workspace(workspace_id: str, db: Session = Depends(get_db)):
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if not workspace:
        raise HTTPException(status_code=404, detail=f"Workspace '{workspace_id}' not found.")

    # 1. Clean physical files for documents in this workspace
    storage = get_storage_provider()
    docs = db.query(Document).filter(Document.workspace_id == workspace_id).all()
    for doc in docs:
        try:
            storage.delete_file(doc.storage_path)
        except Exception as e:
            logger.warning(f"Failed to delete physical file for doc {doc.id}: {e}")

    # 2. Clean Chroma vector chunks for workspace
    try:
        vector_store = get_vector_store_provider()
        if hasattr(vector_store, "delete_workspace_chunks"):
            vector_store.delete_workspace_chunks(workspace_id)
    except Exception as e:
        logger.error(f"Failed to delete Chroma chunks for workspace {workspace_id}: {e}")

    # 3. Relational cascading cleanup handles Document, Conversation, Message, Chunk DB records
    db.delete(workspace)
    db.commit()
    logger.info(f"[Workspace API] Successfully deleted workspace '{workspace_id}' and all associated data.")
    return {"message": f"Workspace '{workspace_id}' and all associated context wiped successfully."}
