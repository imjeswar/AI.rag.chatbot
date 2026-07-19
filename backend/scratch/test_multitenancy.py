import unittest
import os
import sys

# Append workspace path to PYTHONPATH
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi.testclient import TestClient
from backend.main import app
from backend.database.session import SessionLocal, Base, engine
from backend.database.models import User, Document, Conversation, Message, KnowledgeBase
from backend.core.security import get_password_hash, create_access_token

class TestMultiTenantSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Create all tables if they don't exist
        Base.metadata.create_all(bind=engine)
        cls.client = TestClient(app)
        
    def setUp(self):
        self.db = SessionLocal()
        
        # Clean up database first to start fresh
        self.db.query(Message).delete()
        self.db.query(Conversation).delete()
        self.db.query(Document).delete()
        self.db.query(KnowledgeBase).delete()
        self.db.query(User).delete()
        self.db.commit()
        
        # Create user A
        self.user_a = User(
            name="User A",
            email="usera@example.com",
            password_hash=get_password_hash("password123")
        )
        self.db.add(self.user_a)
        self.db.commit()
        self.db.refresh(self.user_a)
        
        # Create user B
        self.user_b = User(
            name="User B",
            email="userb@example.com",
            password_hash=get_password_hash("password123")
        )
        self.db.add(self.user_b)
        self.db.commit()
        self.db.refresh(self.user_b)
        
        # Generate tokens
        self.token_a = create_access_token(self.user_a.id)
        self.token_b = create_access_token(self.user_b.id)
        
        # Create default Knowledge Base for users
        self.kb_a = KnowledgeBase(user_id=self.user_a.id, name="Default Knowledge Base A")
        self.kb_b = KnowledgeBase(user_id=self.user_b.id, name="Default Knowledge Base B")
        self.db.add(self.kb_a)
        self.db.add(self.kb_b)
        self.db.commit()
        
    def tearDown(self):
        self.db.query(Message).delete()
        self.db.query(Conversation).delete()
        self.db.query(Document).delete()
        self.db.query(KnowledgeBase).delete()
        self.db.query(User).delete()
        self.db.commit()
        self.db.close()
        
    def test_unauthenticated_requests_rejected(self):
        # 1. GET /api/chat/history without auth
        res = self.client.get("/api/chat/history")
        self.assertEqual(res.status_code, 401)
        
        # 2. GET /api/documents without auth
        res = self.client.get("/api/documents")
        self.assertEqual(res.status_code, 401)
        
    def test_cross_user_document_isolation(self):
        # User B uploads a document
        doc_b = Document(
            user_id=self.user_b.id,
            knowledge_base_id=self.kb_b.id,
            filename="user_b_secrets.pdf",
            type="pdf",
            size=100,
            status="completed",
            storage_path="uploads/user_b_secrets.pdf"
        )
        self.db.add(doc_b)
        self.db.commit()
        self.db.refresh(doc_b)
        
        # User A tries to get documents list. User B's document should NOT be there.
        headers_a = {"Authorization": f"Bearer {self.token_a}"}
        res = self.client.get("/api/documents/", headers=headers_a)
        self.assertEqual(res.status_code, 200)
        docs = res.json()
        doc_ids = [d["id"] for d in docs]
        self.assertNotIn(doc_b.id, doc_ids)
        
        # User A tries to delete User B's document. Should return 404.
        res = self.client.delete(f"/api/documents/{doc_b.id}", headers=headers_a)
        self.assertEqual(res.status_code, 404)
        
    def test_cross_user_conversation_isolation(self):
        # User B creates a conversation
        conv_b = Conversation(
            user_id=self.user_b.id,
            knowledge_base_id=self.kb_b.id,
            title="User B Conversation"
        )
        self.db.add(conv_b)
        self.db.commit()
        self.db.refresh(conv_b)
        
        # User A tries to get conversations history. User B's conv should NOT be there.
        headers_a = {"Authorization": f"Bearer {self.token_a}"}
        res = self.client.get("/api/chat/history", headers=headers_a)
        self.assertEqual(res.status_code, 200)
        convs = res.json()
        conv_ids = [c["id"] for c in convs]
        self.assertNotIn(conv_b.id, conv_ids)
        
        # User A tries to fetch User B's conversation messages. Should return 404.
        res = self.client.get(f"/api/chat/history/{conv_b.id}/messages", headers=headers_a)
        self.assertEqual(res.status_code, 404)
        
        # User A tries to update User B's conversation. Should return 404.
        res = self.client.put(
            f"/api/chat/history/{conv_b.id}",
            headers=headers_a,
            json={"search_scope": "none"}
        )
        self.assertEqual(res.status_code, 404)
        
        # User A tries to delete User B's conversation. Should return 404.
        res = self.client.delete(f"/api/chat/history/{conv_b.id}", headers=headers_a)
        self.assertEqual(res.status_code, 404)

if __name__ == "__main__":
    unittest.main()
