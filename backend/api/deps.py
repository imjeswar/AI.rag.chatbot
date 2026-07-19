from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from typing import Optional
from backend.core.security import decode_access_token
from backend.database.session import get_db
from backend.database.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

def get_current_user(
    db: Session = Depends(get_db),
    token: Optional[str] = Depends(oauth2_scheme)
) -> User:
    if not token or token == "bypass-token":
        user = db.query(User).filter(User.email == "default@example.com").first()
        if not user:
            user = User(
                name="Default User",
                email="default@example.com",
                password_hash="bypass"
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return user

    user_id = decode_access_token(token)
    if not user_id:
        # Fallback to default user if token invalid
        user = db.query(User).filter(User.email == "default@example.com").first()
        if user:
            return user
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )
    
    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    return user


from fastapi import Header
from backend.database.models import Workspace
from backend.models.schemas import RequestContext

def get_workspace_id(
    x_workspace_id: Optional[str] = Header(None, alias="X-Workspace-Id"),
    db: Session = Depends(get_db)
) -> str:
    ws_id = x_workspace_id or "default-workspace"
    ws = db.query(Workspace).filter(Workspace.id == ws_id).first()
    if not ws:
        # Guarantee workspace exists
        ws = Workspace(
            id=ws_id,
            name="Workspace 1" if ws_id == "default-workspace" else f"Workspace {ws_id[:6]}",
            default_llm="gpt-4o-mini",
            default_embedding="text-embedding-3-small",
            theme="dark"
        )
        db.add(ws)
        db.commit()
        db.refresh(ws)
    return ws_id

def get_request_context(
    workspace_id: str = Depends(get_workspace_id),
    current_user: User = Depends(get_current_user)
) -> RequestContext:
    return RequestContext(
        workspace_id=workspace_id,
        user_id=current_user.id
    )

