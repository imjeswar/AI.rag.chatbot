from pydantic import BaseModel, EmailStr, Field
from typing import List, Optional, Dict, Any, Union
from datetime import datetime
from backend.models.enums import IntentType, ResponseLayout, ExportFormat, DocumentTemplate
from backend.core.context import RequestContext


class UserRegister(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=6)

class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class Attachment(BaseModel):
    id: Optional[int] = None
    filename: str
    type: str
    size: int
    document_id: Optional[int] = None
    knowledge_base_id: Optional[int] = None
    workspace_id: Optional[str] = None
    mime_type: Optional[str] = None
    icon: Optional[str] = None
    status: Optional[str] = None

class WorkspaceCreate(BaseModel):
    id: Optional[str] = None
    name: str
    default_llm: Optional[str] = "gpt-4o-mini"
    default_embedding: Optional[str] = "text-embedding-3-small"
    theme: Optional[str] = "dark"

class WorkspaceUpdate(BaseModel):
    name: Optional[str] = None
    default_llm: Optional[str] = None
    default_embedding: Optional[str] = None
    theme: Optional[str] = None

class WorkspaceResponse(BaseModel):
    id: str
    name: str
    default_llm: Optional[str] = None
    default_embedding: Optional[str] = None
    theme: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True

class DocumentResponse(BaseModel):
    id: int
    workspace_id: Optional[str] = "default-workspace"
    filename: str
    type: str
    source_type: str = "pdf"
    size: int
    status: str
    uploaded_at: datetime
    class Config:
        from_attributes = True

class ChatRequest(BaseModel):
    question: str
    conversation_id: Optional[int] = None
    attachments: Optional[Union[List[Attachment], str]] = None
    search_scope: Optional[str] = "all"  # all, selected, none
    selected_document_ids: Optional[List[int]] = None
    workspace_id: Optional[str] = "default-workspace"

class SourceCitation(BaseModel):
    chunk_id: Optional[str] = None
    filename: str
    page: int
    text: str
    score: float

class StructuredDocumentSection(BaseModel):
    heading: str
    body: str
    bullets: Optional[List[str]] = Field(default_factory=list)

class StructuredDocumentTable(BaseModel):
    headers: List[str]
    rows: List[List[str]]

class StructuredDocument(BaseModel):
    title: str
    subtitle: Optional[str] = None
    sections: List[StructuredDocumentSection] = Field(default_factory=list)
    tables: List[StructuredDocumentTable] = Field(default_factory=list)
    code_blocks: List[Dict[str, str]] = Field(default_factory=list)  # {"language": "python", "code": "..."}
    citations: List[SourceCitation] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

class AIResponse(BaseModel):
    answer: str
    citations: List[SourceCitation] = Field(default_factory=list)
    followups: List[str] = Field(default_factory=list)
    confidence: float = 1.0
    confidence_reason: Optional[str] = None
    export_ready: bool = True
    intent_type: IntentType = IntentType.GENERAL
    layout: ResponseLayout = ResponseLayout.PARAGRAPH
    document: Optional[StructuredDocument] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    usage: Dict[str, Any] = Field(default_factory=dict)

class ChatResponse(BaseModel):
    answer: str
    sources: List[SourceCitation]
    confidence: float
    confidence_reason: Optional[str] = None
    conversation_id: int
    followups: Optional[List[str]] = Field(default_factory=list)
    intent: Optional[str] = "general"

class ExportPayloadRequest(BaseModel):
    source: str = "response"  # response, conversation, document, workspace
    response_id: Optional[int] = None
    conversation_id: Optional[int] = None
    document_id: Optional[int] = None
    content: Optional[str] = None
    title: Optional[str] = "AI Knowledge Document"
    format: ExportFormat = ExportFormat.PDF
    theme: Optional[str] = "professional"
    template: DocumentTemplate = DocumentTemplate.GENERIC
    structured_doc: Optional[StructuredDocument] = None


class FeedbackRequest(BaseModel):
    message_id: int
    rating: int = Field(..., ge=1, le=5)
    feedback: Optional[str] = None

class SearchRequest(BaseModel):
    query: str
    top_k: Optional[int] = 5

class SearchResponseChunk(BaseModel):
    id: str
    text: str
    metadata: Dict[str, Any]
    score: float

class SearchResponse(BaseModel):
    chunks: List[SearchResponseChunk]

class ConversationResponse(BaseModel):
    id: int
    workspace_id: Optional[str] = "default-workspace"
    title: str
    search_scope: str = "all"
    selected_document_ids: List[int] = []
    created_at: datetime
    class Config:
        from_attributes = True

class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender: str
    text: str
    sources: Optional[str] = None
    confidence: Optional[float] = None
    confidence_reason: Optional[str] = None
    created_at: datetime
    class Config:
        from_attributes = True

class AnalyticsResponse(BaseModel):
    document_count: int
    chunk_count: int
    conversation_count: int
    average_rating: float
