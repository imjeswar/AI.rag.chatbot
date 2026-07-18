import json
import logging
import time
import re
from typing import List, Dict, Any, Generator
from sqlalchemy.orm import Session

from backend.database.models import Message, Chunk, Conversation, Document
from backend.services.llm_service import get_llm_provider
from backend.rag.embedding.factory import get_embedding_provider
from backend.rag.vectorstore.factory import get_vector_store_provider
from backend.rag.retriever.search import HybridRetriever
from backend.core.config import settings
from backend.rag.prompts.templates import (
    SYSTEM_PROMPT,
    RETRIEVAL_PROMPT_TEMPLATE,
    CITATION_PROMPT,
    FOLLOW_UP_PROMPT,
    INTERVIEW_SYSTEM_PROMPT,
    TECHNICAL_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    FACTUAL_SYSTEM_PROMPT
)

logger = logging.getLogger(__name__)

class RAGChatOrchestrator:
    def __init__(self):
        self.llm = get_llm_provider()
        self.vector_store = get_vector_store_provider()
        self.embedding = get_embedding_provider()
        self.retriever = HybridRetriever(self.vector_store, self.embedding)
        # Simple in-memory response cache
        self.cache = {}

    def _get_history(self, db: Session, conversation_id: int, limit: int = 6) -> List[Dict[str, str]]:
        messages = (
            db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
            .all()
        )
        return [{"sender": msg.sender, "text": msg.text} for msg in messages[-limit:]]

    def _get_user_chunks(self, db: Session, user_id: int, selected_document_ids: List[int] = None) -> List[Chunk]:
        query = db.query(Document).filter(Document.user_id == user_id, Document.status == "completed")
        if selected_document_ids is not None:
            query = query.filter(Document.id.in_(selected_document_ids))
        user_docs = query.all()
        doc_ids = [doc.id for doc in user_docs]
        if not doc_ids:
            return []
        return db.query(Chunk).filter(Chunk.document_id.in_(doc_ids)).all()

    def classify_intent(self, question: str) -> str:
        q_clean = question.lower().strip().rstrip("?.!")
        
        # 1. Rule-based checks for Speed, Latency, and Cost reduction
        greetings = {"hi", "hello", "hey", "howdy", "hola", "greetings", "wassup", "sup", "good morning", "good afternoon", "good evening"}
        small_talk = {"thanks", "thank you", "okay", "ok", "👍", "great", "cool", "perfect", "awesome", "bye", "goodbye"}
        
        if q_clean in greetings:
            return "greeting"
        if q_clean in small_talk:
            return "small_talk"

        interview_keywords = ["interview", "hire", "candidate", "why should we", "introduce yourself", "tell me about yourself", "your experience", "challenges", "what did you learn", "your contribution", "tell me about the project", "explain this project", "explain me the project"]
        summary_keywords = ["summarize", "summary", "takeaway", "key points", "overview", "brief description", "analyze", "analysis", "review", "explain"]
        technical_keywords = ["code", "architecture", "database", "implementation", "tech stack", "framework", "schema", "how is it built", "ssd mobilenet", "embeddings", "vector store", "rag", "resnet", "tesseract"]
        
        # Determine if it requires knowledge base
        knowledge_references = ["document", "pdf", "file", "csv", "transcript", "text", "page", "chapter", "read", "uploaded", "project", "resume", "cv", "portfolio", "job", "role"]
        
        # Keyword-based classifications
        if any(kw in q_clean for kw in interview_keywords):
            return "interview"
        if any(kw in q_clean for kw in summary_keywords):
            return "summary"
        if any(kw in q_clean for kw in technical_keywords):
            return "technical"
            
        # Fallback to checking if it is an general LLM chat or a document question
        has_knowledge_ref = any(ref in q_clean for ref in knowledge_references)
        if not has_knowledge_ref:
            # Let's verify via LLM router only if ambiguous
            classification_prompt = (
                "You are an AI Intent Router. Classify the user question into exactly one of these categories: "
                "'general_chat' or 'knowledge_query'.\n\n"
                "Rules:\n"
                "- 'general_chat': questions about general knowledge, general coding, general math, writing emails, etc., "
                "that DO NOT require reading the user's uploaded document files.\n"
                "- 'knowledge_query': questions specifically referencing uploaded documents, files, candidate resume details, or project data.\n\n"
                f"Question: \"{question}\"\n\n"
                "Return ONLY the category name in lowercase. Do not output any other text."
            )
            try:
                res = self.llm.generate(classification_prompt)
                intent = res.get("answer", "").strip().lower()
                if "knowledge_query" in intent:
                    return "knowledge_query"
                return "general_chat"
            except Exception as e:
                logger.warning(f"Failed to route intent via LLM: {e}. Defaulting to general_chat.")
                return "general_chat"
                
        return "knowledge_query"

    def rewrite_query(self, question: str, history: List[Dict[str, str]]) -> str:
        if not history:
            return question
            
        # Analyze question: only trigger rewrite if it contains conversational pronouns
        pronouns = ["it", "they", "this", "that", "these", "those", "he", "she", "him", "her", "them", "then", "there", "it's"]
        words = question.lower().split()
        needs_rewrite = len(words) < 4 or any(p in words for p in pronouns)
        
        if not needs_rewrite:
            return question
            
        history_str = ""
        for msg in history:
            history_str += f"{msg['sender']}: {msg['text']}\n"
            
        rewrite_prompt = (
            "Given the following conversation history and a follow-up question, rewrite the follow-up question "
            "to be a standalone, self-contained query search term that includes all necessary context from the history. "
            "If the question is already self-contained, return it exactly as is.\n\n"
            "Conversation History:\n"
            f"{history_str}\n"
            f"Follow-up Question: {question}\n\n"
            "Standalone Query (output only the query text):"
        )
        try:
            t_start = time.monotonic()
            res = self.llm.generate(rewrite_prompt)
            rewritten = res.get("answer", "").strip()
            logger.info(f"[Query Rewriter] Rewrote in {time.monotonic() - t_start:.2f}s: '{question}' -> '{rewritten}'")
            if rewritten:
                return rewritten
        except Exception as e:
            logger.warning(f"Failed to rewrite query: {e}")
        return question

    def _validate_hallucinations(self, answer: str, context: str) -> List[str]:
        """Hallucination Guard: Validates that numbers/proper nouns in answer exist in source context."""
        warnings = []
        # Extract digits
        digits = re.findall(r'\b\d+\b', answer)
        context_words = context.lower()
        for d in digits:
            if d not in context_words:
                warnings.append(f"Number '{d}' present in answer was not found in retrieved chunks.")
        
        # Extract capitalized words (proper nouns)
        proper_nouns = re.findall(r'\b[A-Z][a-zA-Z0-9_]+\b', answer)
        for pn in proper_nouns:
            # Ignore standard sentence starters
            if pn.lower() in ["the", "this", "that", "here", "they", "there", "based", "according", "with", "from", "you", "when", "for"]:
                continue
            if pn.lower() not in context_words:
                warnings.append(f"Name/Term '{pn}' present in answer was not found in retrieved chunks.")
                
        return list(set(warnings))

    def answer_question(
        self, 
        db: Session, 
        user_id: int, 
        conversation_id: int, 
        question: str,
        stream: bool = False,
        search_scope: str = "all",
        selected_document_ids: List[int] = None
    ) -> Dict[str, Any]:
        t_total_start = time.monotonic()
        
        # Resolve active documents list if selected
        if search_scope == "selected" and selected_document_ids is None:
            # Load from DB join table
            conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
            if conv:
                selected_document_ids = [doc.id for doc in conv.documents]

        # 0. Check Cache (if enabled)
        cache_key = (user_id, conversation_id, question, search_scope, tuple(selected_document_ids or []))
        if settings.CACHE_ENABLED and cache_key in self.cache:
            logger.info("[Cache] Query resolved from cache hit.")
            return self.cache[cache_key]

        # 1. Fetch memory
        history = self._get_history(db, conversation_id)

        # 2. Classify intent to determine path
        intent = self.classify_intent(question)
        logger.info(f"[Intent Router] Detected intent: {intent}")

        # --- A. Static Greeting Response ---
        if intent == "greeting":
            ans = ("Hello! 👋\n\nI am your enterprise AI Knowledge Assistant. "
                   "How can I help you today? You can:\n"
                   "- Ask questions about your uploaded documents\n"
                   "- Attach standard webpages or YouTube links to extract transcripts\n"
                   "- Generate summaries or compare documents.")
            res = {
                "answer": ans,
                "sources": [],
                "confidence": 1.0,
                "confidence_reason": "✓ Greeting resolved via rule-based routing."
            }
            if stream:
                def gen():
                    yield ans
                res["stream"] = gen()
            return res

        # --- B. Static Small Talk Response ---
        if intent == "small_talk":
            ans = "You're welcome! Let me know if you need help with anything else."
            res = {
                "answer": ans,
                "sources": [],
                "confidence": 1.0,
                "confidence_reason": "✓ Small talk resolved via rule-based routing."
            }
            if stream:
                def gen():
                    yield ans
                res["stream"] = gen()
            return res

        # --- C. General Chat Path (Bypasses Retrieval) ---
        if intent == "general_chat" or search_scope == "none":
            logger.info("[Router] Routing to General Chat (No RAG)")
            t_llm_start = time.monotonic()
            system_msg = "You are a professional assistant. Answer the user's question directly and concisely."
            
            # Streaming / Non-Streaming general chat
            if stream:
                return {
                    "stream": self.llm.generate_stream(question, system_msg, history),
                    "sources": [],
                    "confidence": 1.0,
                    "confidence_reason": "General query resolved via general chat (no document retrieval)."
                }
            else:
                gen_res = self.llm.generate(question, system_msg, history)
                return {
                    "answer": gen_res["answer"],
                    "sources": [],
                    "confidence": 1.0,
                    "confidence_reason": "General query resolved via general chat (no document retrieval)."
                }

        # --- D. Knowledge Query / RAG Path ---
        # 3. Conditional Query Rewriting
        rewritten_query = self.rewrite_query(question, history)

        # 4. Fetch doc chunks from vector db
        t_embed_start = time.monotonic()
        db_chunks = self._get_user_chunks(db, user_id, selected_document_ids)
        t_embed_dur = time.monotonic() - t_embed_start

        # If no chunks, bypass RAG
        if not db_chunks:
            logger.info("[RAG] No active documents to query. Falling back.")
            ans = "I couldn't find any documents. Please upload files or select documents to query."
            res = {
                "answer": ans,
                "sources": [],
                "confidence": 0.5,
                "confidence_reason": "⚠ No documents uploaded or selected."
            }
            if stream:
                def gen():
                    yield ans
                res["stream"] = gen()
            return res

        # 5. Hybrid Retrieval
        t_search_start = time.monotonic()
        retrieved = self.retriever.retrieve(
            query=rewritten_query,
            db_chunks=db_chunks,
            top_k=settings.TOP_K,
            filter_dict={"user_id": user_id}
        )
        t_search_dur = time.monotonic() - t_search_start

        # 6. Similarity Gate / Context Validation
        max_score = max([c.get("score", 0.0) for c in retrieved]) if retrieved else 0.0
        logger.info(f"[RAG Gate] Maximum retrieved similarity score: {max_score:.4f} (Threshold: {settings.SIMILARITY_THRESHOLD})")
        
        if max_score < settings.SIMILARITY_THRESHOLD and intent != "summary":
            logger.info("[RAG Gate] Context similarity below threshold. Bypassing RAG to prevent hallucinations.")
            fallback_msg = "I couldn't find relevant information in the uploaded documents, but based on my general knowledge:\n\n"
            
            if stream:
                # Chain fallback text before generator
                orig_stream = self.llm.generate_stream(question, "You are a professional AI. Answer the question based on general knowledge.", history)
                def gen():
                    yield fallback_msg
                    for token in orig_stream:
                        yield token
                return {
                    "stream": gen(),
                    "sources": [],
                    "confidence": 0.5,
                    "confidence_reason": f"⚠ Low document similarity ({max_score:.2f} < {settings.SIMILARITY_THRESHOLD}). Answered from general knowledge."
                }
            else:
                gen_res = self.llm.generate(question, "You are a professional AI. Answer the question based on general knowledge.", history)
                return {
                    "answer": fallback_msg + gen_res["answer"],
                    "sources": [],
                    "confidence": 0.5,
                    "confidence_reason": f"⚠ Low document similarity ({max_score:.2f} < {settings.SIMILARITY_THRESHOLD}). Answered from general knowledge."
                }

        # 7. Format Context & Sources
        context_str = ""
        sources = []
        total_score = 0.0
        
        for idx, chunk in enumerate(retrieved):
            meta = chunk.get("metadata", {})
            filename = meta.get("filename") or "Document"
            page = meta.get("page_number") or 1
            score = chunk.get("hybrid_score") or chunk.get("score") or 0.8
            total_score += score
            context_str += f"--- Chunk {idx+1} | Source: {filename} | Page: {page} ---\n{chunk.get('text')}\n\n"
            
            sources.append({
                "chunk_id": chunk.get("id"),
                "filename": filename,
                "page": page,
                "text": chunk.get("text")[:200] + "...",
                "score": score
            })

        avg_score = total_score / len(retrieved) if retrieved else 0.0

        # Remove duplicate source entries
        seen_sources = set()
        unique_sources = []
        for s in sources:
            key = (s["filename"], s["page"])
            if key not in seen_sources:
                seen_sources.add(key)
                unique_sources.append(s)

        # 8. Prompt Manager / Prompt Profiles Selection
        if intent == "interview":
            base_prompt = INTERVIEW_SYSTEM_PROMPT
        elif intent == "technical":
            base_prompt = TECHNICAL_SYSTEM_PROMPT
        elif intent == "summary":
            base_prompt = SUMMARY_SYSTEM_PROMPT
        else:
            base_prompt = FACTUAL_SYSTEM_PROMPT

        system_prompt = base_prompt + "\n" + CITATION_PROMPT
        if history:
            system_prompt += "\n" + FOLLOW_UP_PROMPT
            
        retrieval_prompt = RETRIEVAL_PROMPT_TEMPLATE.format(
            question=question,
            context=context_str
        )

        # 9. Formulate Confidence Reason checklist
        reasons = [
            f"✓ Retrieved {len(retrieved)} matching chunks",
            f"✓ Max similarity score: {max_score:.2f}",
            f"✓ Average similarity score: {avg_score:.2f}"
        ]
        confidence = min(0.95, avg_score + 0.1)

        # 10. Call LLM & Validation
        t_llm_start = time.monotonic()
        if stream:
            # We construct a stream but note that hallucination checks are warnings in metadata
            llm_stream = self.llm.generate_stream(retrieval_prompt, system_prompt, history)
            
            # Print performance metrics
            t_total = time.monotonic() - t_total_start
            logger.info(f"[Telemetry] RAG Pipeline: Total Time={t_total:.2f}s | Embed={t_embed_dur:.2f}s | Search={t_search_dur:.2f}s")
            
            res = {
                "stream": llm_stream,
                "sources": unique_sources,
                "confidence": confidence,
                "confidence_reason": "\n".join(reasons)
            }
            return res
        else:
            llm_res = self.llm.generate(retrieval_prompt, system_prompt, history)
            answer = llm_res["answer"]
            
            # Hallucination Guard Check
            hallucination_warnings = self._validate_hallucinations(answer, context_str)
            if hallucination_warnings:
                reasons.append("⚠ WARNING: Generated claims could not be fully grounded in source context.")
                for w in hallucination_warnings[:2]:
                    reasons.append(f"  - {w}")
                confidence = max(0.40, confidence - 0.2)
            else:
                reasons.append("✓ Generated answer validated against retrieved facts.")

            t_total = time.monotonic() - t_total_start
            logger.info(f"[Telemetry] RAG Pipeline: Total Time={t_total:.2f}s | Embed={t_embed_dur:.2f}s | Search={t_search_dur:.2f}s | LLM={time.monotonic() - t_llm_start:.2f}s")

            res = {
                "answer": answer,
                "sources": unique_sources,
                "confidence": confidence,
                "confidence_reason": "\n".join(reasons)
            }
            
            # Cache the response
            if settings.CACHE_ENABLED:
                self.cache[cache_key] = res
                
            return res
