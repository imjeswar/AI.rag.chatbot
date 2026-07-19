import re
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

class ContextCompressor:
    """
    Context Compressor reduces retrieved document noise by filtering out irrelevant
    sentences from retrieved chunks based on keyword matching, semantic overlap, and key entity density.
    """

    @staticmethod
    def _extract_sentences(text: str) -> List[str]:
        """Splits text into sentences using standard regex punctuation delimiters."""
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    @classmethod
    def compress_chunk(
        cls,
        query: str,
        chunk_text: str,
        max_sentences: int = 4
    ) -> str:
        sentences = cls._extract_sentences(chunk_text)
        if len(sentences) <= max_sentences:
            return chunk_text

        query_terms = set(re.findall(r'\b\w{3,}\b', query.lower()))
        if not query_terms:
            return " ".join(sentences[:max_sentences])

        scored_sentences = []
        for idx, sentence in enumerate(sentences):
            s_words = set(re.findall(r'\b\w{3,}\b', sentence.lower()))
            overlap = len(query_terms.intersection(s_words))

            # Bonus for entities / numbers
            has_digits = bool(re.search(r'\b\d+\b', sentence))
            score = overlap + (0.5 if has_digits else 0.0)

            # Lead sentence bias
            if idx == 0:
                score += 0.5

            scored_sentences.append((score, idx, sentence))

        # Sort by score descending
        scored_sentences.sort(key=lambda x: x[0], reverse=True)

        # Pick top max_sentences and restore original order
        top_sentences = sorted(scored_sentences[:max_sentences], key=lambda x: x[1])
        compressed_text = " ".join([s[2] for s in top_sentences])
        return compressed_text

    @classmethod
    def compress_chunks(
        cls,
        query: str,
        retrieved_chunks: List[Dict[str, Any]],
        max_sentences_per_chunk: int = 4
    ) -> List[Dict[str, Any]]:
        compressed_chunks = []
        for chunk in retrieved_chunks:
            original_text = chunk.get("text", "")
            compressed_text = cls.compress_chunk(query, original_text, max_sentences=max_sentences_per_chunk)
            
            chunk_copy = dict(chunk)
            chunk_copy["original_text"] = original_text
            chunk_copy["text"] = compressed_text
            compressed_chunks.append(chunk_copy)

        logger.info(f"[ContextCompressor] Compressed {len(retrieved_chunks)} chunks for query: '{query}'")
        return compressed_chunks
