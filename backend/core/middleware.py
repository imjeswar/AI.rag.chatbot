import logging
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from sqlalchemy.orm import sessionmaker
from backend.database.session import engine
from backend.database.models import Workspace
from backend.core.context import RequestContext

logger = logging.getLogger(__name__)
SessionLocalTmp = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class WorkspaceMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Extract workspace ID from header (fallback to default-workspace)
        ws_id = request.headers.get("X-Workspace-Id", "default-workspace").strip()
        if not ws_id:
            ws_id = "default-workspace"

        # Ensure workspace exists in database asynchronously without blocking request stream
        try:
            db = SessionLocalTmp()
            try:
                ws = db.query(Workspace).filter(Workspace.id == ws_id).first()
                if not ws:
                    ws = Workspace(
                        id=ws_id,
                        name=f"Workspace ({ws_id})" if ws_id != "default-workspace" else "Default Workspace",
                        default_llm="gpt-4o-mini",
                        default_embedding="text-embedding-3-small",
                        theme="dark"
                    )
                    db.add(ws)
                    db.commit()
            finally:
                db.close()
        except Exception as e:
            logger.warning(f"[WorkspaceMiddleware] Verification error for '{ws_id}': {e}")

        # Construct and attach RequestContext to request.state.context
        request.state.context = RequestContext(
            workspace_id=ws_id,
            user_id=1,  # Default single-browser user context
            search_scope="all"
        )

        response = await call_next(request)
        return response
