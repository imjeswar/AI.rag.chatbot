from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class RequestContext:
    workspace_id: str = "default-workspace"
    user_id: Optional[int] = None
    conversation_id: Optional[int] = None
    search_scope: str = "all"
    selected_documents: List[int] = field(default_factory=list)
    attachment_document_ids: List[int] = field(default_factory=list)
