import logging
from typing import List, Dict, Any
from rank_bm25 import BM25Okapi
from backend.core.interfaces import VectorStoreProvider, EmbeddingProvider

logger = logging.getLogger(__name__)

def tokenize(text: str) -> List[str]:
    # Simple whitespace tokenization
    return text.lower().split()

def reciprocal_rank_fusion(
    vector_results: List[Dict[str, Any]], 
    bm25_results: List[Dict[str, Any]], 
    k: int = 60
) -> List[Dict[str, Any]]:
    """Merges two ranked lists of chunks using Reciprocal Rank Fusion."""
    rrf_scores = {}
    
    # Helper to calculate rank-based scores
    def add_ranks(results_list):
        for rank, chunk in enumerate(results_list):
            chunk_id = str(chunk.get("id") or chunk.get("metadata", {}).get("chunk_id"))
            if not chunk_id:
                continue
            if chunk_id not in rrf_scores:
                rrf_scores[chunk_id] = {
                    "chunk": chunk,
                    "score": 0.0
                }
            # RRF score formula
            rrf_scores[chunk_id]["score"] += 1.0 / (k + rank + 1)

    add_ranks(vector_results)
    add_ranks(bm25_results)

    # Sort chunks by fusion score descending
    sorted_results = sorted(rrf_scores.values(), key=lambda x: x["score"], reverse=True)
    
    # Inject final score and return chunks
    merged_chunks = []
    for item in sorted_results:
        chunk = item["chunk"]
        chunk["rrf_score"] = item["score"]
        merged_chunks.append(chunk)
        
    return merged_chunks

def hybrid_scoring(
    query: str, 
    chunks: List[Dict[str, Any]], 
    vector_weight: float = 0.65, 
    bm25_weight: float = 0.35
) -> List[Dict[str, Any]]:
    """CPU-efficient term-matching overlap + vector score fusion."""
    query_terms = set(tokenize(query))
    if not query_terms:
        return chunks
        
    for chunk in chunks:
        chunk_text = chunk.get("text", "").lower()
        chunk_word_set = set(tokenize(chunk_text))
        
        # Count matched terms
        match_count = sum(1 for term in query_terms if term in chunk_word_set)
        overlap_score = match_count / len(query_terms) if query_terms else 0.0
        
        # Retrieve base vector score or fall back to rank metric
        rrf_score = chunk.get("rrf_score", 0.0)
        vector_score = chunk.get("score", 0.0) if "score" in chunk else rrf_score
        
        chunk["hybrid_score"] = (vector_score * vector_weight) + (overlap_score * bm25_weight)
        
    return sorted(chunks, key=lambda x: x.get("hybrid_score", 0.0), reverse=True)


class HybridRetriever:
    def __init__(self, vector_store: VectorStoreProvider, embedding_provider: EmbeddingProvider):
        self.vector_store = vector_store
        self.embedding_provider = embedding_provider

    def retrieve(
        self, 
        query: str, 
        db_chunks: List[Any],  # SQLAlchemy Chunk models to feed BM25
        top_k: int = 5, 
        filter_dict: Dict[str, Any] = None
    ) -> List[Dict[str, Any]]:
        """Performs hybrid Vector + BM25 search and applies hybrid scoring."""
        if not db_chunks:
            return []

        from backend.core.config import settings
        rerank_top_k = settings.RERANK_TOP_K
        vector_weight = settings.VECTOR_WEIGHT
        bm25_weight = settings.BM25_WEIGHT

        # 1. Vector Search
        try:
            query_vector = self.embedding_provider.embed_query(query)
            raw_vector_results = self.vector_store.similarity_search(
                query_vector=query_vector,
                top_k=rerank_top_k,
                filter_dict=filter_dict
            )
            allowed_doc_ids = set(chunk.document_id for chunk in db_chunks)
            vector_results = []
            for v_chunk in raw_vector_results:
                v_doc_id = v_chunk.get("metadata", {}).get("document_id")
                if v_doc_id is None or int(v_doc_id) in allowed_doc_ids:
                    vector_results.append(v_chunk)
        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            vector_results = []

        # 2. BM25 Keyword Search
        bm25_results = []
        try:
            corpus = [tokenize(chunk.text) for chunk in db_chunks]
            bm25 = BM25Okapi(corpus)
            
            query_tokens = tokenize(query)
            doc_scores = bm25.get_scores(query_tokens)
            
            scored_chunks = []
            for idx, score in enumerate(doc_scores):
                if score > 0.0:
                    db_chunk = db_chunks[idx]
                    scored_chunks.append({
                        "id": str(db_chunk.id),
                        "text": db_chunk.text,
                        "metadata": {
                            "document_id": db_chunk.document_id,
                            "page_number": db_chunk.page,
                            "chunk_index": idx,
                            "filename": db_chunk.document.filename if db_chunk.document else "document"
                        },
                        "score": float(score)
                    })
            
            scored_chunks = sorted(scored_chunks, key=lambda x: x["score"], reverse=True)
            bm25_results = scored_chunks[:rerank_top_k]
        except Exception as e:
            logger.error(f"BM25 keyword search failed: {e}")

        # 3. Reciprocal Rank Fusion (RRF)
        merged_results = reciprocal_rank_fusion(vector_results, bm25_results)
        
        # 4. Hybrid Scoring
        scored_results = hybrid_scoring(query, merged_results, vector_weight, bm25_weight)
        
        return scored_results[:top_k]
