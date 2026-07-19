import json
import logging
from typing import List, Optional
from backend.models.schemas import Attachment

logger = logging.getLogger(__name__)

class AttachmentService:
    @staticmethod
    def serialize_attachments(attachments: Optional[List[Attachment]]) -> Optional[str]:
        """
        Serializes a list of Attachment Pydantic models to a JSON string for database persistence.
        """
        if not attachments:
            return None
        try:
            return json.dumps([att.model_dump() for att in attachments])
        except Exception as e:
            logger.error(f"[AttachmentService] Failed to serialize attachments: {e}")
            return None

    @staticmethod
    def deserialize_attachments(sources_json: Optional[str]) -> List[Attachment]:
        """
        Deserializes a JSON string stored in DB sources into a list of typed Attachment models.
        Handles backwards compatibility with legacy citation lists or string payloads.
        """
        if not sources_json:
            return []
        try:
            raw_data = json.loads(sources_json)
            if not isinstance(raw_data, list):
                return []
            
            attachments = []
            for item in raw_data:
                if isinstance(item, dict):
                    # Check if it has Attachment schema attributes or legacy citation attributes
                    filename = item.get("filename") or "Document"
                    file_type = item.get("type") or (filename.split(".")[-1] if "." in filename else "txt")
                    size = item.get("size") or 0
                    att_id = item.get("id") or item.get("document_id") or 0
                    
                    attachment = Attachment(
                        id=att_id,
                        filename=filename,
                        type=file_type,
                        size=size,
                        document_id=item.get("document_id"),
                        knowledge_base_id=item.get("knowledge_base_id"),
                        workspace_id=item.get("workspace_id"),
                        mime_type=item.get("mime_type"),
                        icon=item.get("icon"),
                        status=item.get("status") or "completed"
                    )
                    attachments.append(attachment)
            return attachments
        except Exception as e:
            logger.warning(f"[AttachmentService] Failed to deserialize attachments: {e}")
            return []
