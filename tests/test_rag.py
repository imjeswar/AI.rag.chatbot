import unittest
import os
import sys

# Append workspace to PYTHONPATH
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.rag.chunking.splitter import split_text_to_chunks
from backend.rag.retriever.search import reciprocal_rank_fusion
from backend.core.security import get_password_hash, verify_password

class TestRAGPipeline(unittest.TestCase):
    def test_chunk_splitting(self):
        """Verifies text is chunked correctly using sliding tokens approximation."""
        text = "word " * 1000
        # 1000 words ~ 1333 tokens
        chunks = split_text_to_chunks(text, chunk_size_tokens=100, overlap_tokens=20)
        
        self.assertTrue(len(chunks) > 1)
        # Ensure each chunk contains contents
        for chunk in chunks:
            self.assertTrue(len(chunk) > 0)

    def test_reciprocal_rank_fusion(self):
        """Verifies merging and ranking using RRF logic."""
        # Chunk 2 appears at rank 1 for vector, rank 0 for BM25
        vector_results = [
            {"id": "chunk_1", "score": 0.9},
            {"id": "chunk_2", "score": 0.85},
            {"id": "chunk_3", "score": 0.7}
        ]
        bm25_results = [
            {"id": "chunk_2", "score": 12.5},
            {"id": "chunk_4", "score": 8.0}
        ]
        
        merged = reciprocal_rank_fusion(vector_results, bm25_results)
        
        self.assertTrue(len(merged) > 0)
        # chunk_2 should be ranked #1 due to presence in both search pathways
        self.assertEqual(merged[0]["id"], "chunk_2")

    def test_password_security(self):
        """Verifies bcrypt password hashing and validation."""
        password = "enterprise_secure_password_123"
        hashed = get_password_hash(password)
        
        self.assertNotEqual(password, hashed)
        self.assertTrue(verify_password(password, hashed))
        self.assertFalse(verify_password("wrong_password", hashed))

if __name__ == "__main__":
    unittest.main()
