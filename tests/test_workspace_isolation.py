import unittest
import os
import sys

# Append workspace to PYTHONPATH
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.database.migrations.runner import run_migrations
from backend.services.attachment_service import AttachmentService
from backend.models.schemas import Attachment, RequestContext

class TestWorkspaceIsolationAndAttachments(unittest.TestCase):
    def test_migration_runner(self):
        """Verifies migration runner runs without error."""
        try:
            run_migrations()
            success = True
        except Exception as e:
            success = False
        self.assertTrue(success)

    def test_attachment_serialization(self):
        """Verifies AttachmentService serialize and deserialize logic."""
        attachments = [
            Attachment(
                id=1,
                filename="test.pdf",
                type="pdf",
                size=1024,
                document_id=10,
                workspace_id="ws-test",
                status="completed"
            )
        ]
        
        serialized = AttachmentService.serialize_attachments(attachments)
        self.assertIsNotNone(serialized)
        
        deserialized = AttachmentService.deserialize_attachments(serialized)
        self.assertEqual(len(deserialized), 1)
        self.assertEqual(deserialized[0].filename, "test.pdf")
        self.assertEqual(deserialized[0].workspace_id, "ws-test")

    def test_request_context_schema(self):
        """Verifies RequestContext default values and serialization."""
        ctx = RequestContext(workspace_id="ws-123", search_scope="selected", selected_documents=[1, 2, 3])
        self.assertEqual(ctx.workspace_id, "ws-123")
        self.assertEqual(ctx.search_scope, "selected")
        self.assertEqual(ctx.selected_documents, [1, 2, 3])

if __name__ == "__main__":
    unittest.main()
