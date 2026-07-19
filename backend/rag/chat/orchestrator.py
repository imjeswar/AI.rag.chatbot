import json
import logging
import time
import re
from typing import List, Dict, Any, Generator, Optional, Tuple
from sqlalchemy.orm import Session

from backend.database.models import Message, Chunk, Conversation, Document
from backend.models.schemas import RequestContext, AIResponse, SourceCitation
from backend.models.enums import IntentType, ResponseLayout
from backend.services.llm_service import get_llm_provider
from backend.rag.embedding.factory import get_embedding_provider
from backend.rag.vectorstore.factory import get_vector_store_provider
from backend.rag.retriever.search import HybridRetriever
from backend.rag.retriever.context_compressor import ContextCompressor
from backend.rag.pipeline.validator import ResponseValidator
from backend.rag.pipeline.formatter import ResponseFormatter
from backend.core.config import settings
from backend.rag.prompts.templates import (
    SYSTEM_PROMPT,
    RETRIEVAL_PROMPT_TEMPLATE,
    CITATION_PROMPT,
    FOLLOW_UP_PROMPT,
    INTERVIEW_SYSTEM_PROMPT,
    TECHNICAL_SYSTEM_PROMPT,
    SUMMARY_SYSTEM_PROMPT,
    FACTUAL_SYSTEM_PROMPT,
    BRIEF_SYSTEM_PROMPT,
    DETAILED_SYSTEM_PROMPT,
    CODE_SYSTEM_PROMPT,
    COMPARISON_SYSTEM_PROMPT,
    REPORT_SYSTEM_PROMPT,
    PDF_SYSTEM_PROMPT
)


logger = logging.getLogger(__name__)

class RAGChatOrchestrator:
    def __init__(self):
        self.llm = get_llm_provider()
        self.vector_store = get_vector_store_provider()
        self.embedding = get_embedding_provider()
        self.retriever = HybridRetriever(self.vector_store, self.embedding)
        self.cache = {}

    def _get_history(self, db: Session, conversation_id: Optional[int], limit: int = 6) -> List[Dict[str, str]]:
        if not conversation_id:
            return []
        messages = (
            db.query(Message)
            .filter(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
            .all()
        )
        if len(messages) <= limit:
            return [{"sender": str(msg.sender), "text": str(msg.text)} for msg in messages]

        # Memory Manager: Compress older messages into a summary context block
        older_msgs = messages[:-limit]
        recent_msgs = messages[-limit:]

        older_summary_text = " ".join([f"{m.sender}: {str(m.text)[:100]}" for m in older_msgs[:6]])
        summary_entry = {
            "sender": "system",
            "text": f"[Conversation Summary of earlier turns]: {older_summary_text[:300]}..."
        }

        result = [summary_entry]
        result.extend([{"sender": str(msg.sender), "text": str(msg.text)} for msg in recent_msgs])
        return result


    def _get_workspace_chunks(self, db: Session, context: RequestContext) -> List[Chunk]:
        query = db.query(Document).filter(
            Document.workspace_id == context.workspace_id,
            Document.status == "completed"
        )
        if context.user_id:
            query = query.filter(Document.user_id == context.user_id)

        if context.search_scope == "selected" and context.selected_documents:
            query = query.filter(Document.id.in_(context.selected_documents))

        docs = query.all()
        doc_ids = [doc.id for doc in docs]
        if not doc_ids:
            return []
        return db.query(Chunk).filter(Chunk.document_id.in_(doc_ids)).all()

    def classify_intent(self, question: str) -> IntentType:
        q_clean = question.lower().strip().rstrip("?.!")
        
        greetings = {"hi", "hello", "hey", "howdy", "hola", "greetings", "wassup", "sup", "good morning", "good afternoon", "good evening"}
        small_talk = {"thanks", "thank you", "okay", "ok", "👍", "great", "cool", "perfect", "awesome", "bye", "goodbye"}
        
        if any(q_clean == g or q_clean.startswith(g + " ") for g in greetings):
            return IntentType.GREETING
        if any(q_clean == st or q_clean.startswith(st + " ") for st in small_talk):
            return IntentType.SMALL_TALK


        pdf_keywords = ["pdf", "generate as a pdf", "generate as pdf", "generate pdf", "export as pdf", "export pdf", "download pdf", "make pdf", "create pdf", "save as pdf"]
        brief_keywords = ["brief", "short", "50 words", "100 words", "one paragraph", "quick summary"]
        report_keywords = ["report", "executive report", "project report", "formal document"]
        comparison_keywords = ["compare", "comparison", "versus", "vs", "difference between", "pros and cons"]
        code_keywords = ["code", "function", "algorithm", "script", "python", "typescript", "implementation", "class", "method"]
        detailed_keywords = ["detailed", "complete guide", "teach me", "research", "deep explanation", "comprehensive"]
        interview_keywords = ["interview", "hire", "candidate", "why should we", "introduce yourself", "tell me about yourself", "your experience", "explain this project"]
        summary_keywords = ["summarize", "summary", "takeaway", "key points", "overview"]
        technical_keywords = ["architecture", "database", "tech stack", "framework", "schema", "vector store", "rag"]

        if any(kw in q_clean for kw in pdf_keywords):
            return IntentType.PDF
        if any(kw in q_clean for kw in brief_keywords):
            return IntentType.SUMMARY
        if any(kw in q_clean for kw in report_keywords):
            return IntentType.REPORT
        if any(kw in q_clean for kw in comparison_keywords):
            return IntentType.COMPARISON
        if any(kw in q_clean for kw in code_keywords):
            return IntentType.CODE
        if any(kw in q_clean for kw in detailed_keywords):
            return IntentType.REPORT
        if any(kw in q_clean for kw in interview_keywords):
            return IntentType.INTERVIEW
        if any(kw in q_clean for kw in summary_keywords):
            return IntentType.SUMMARY
        if any(kw in q_clean for kw in technical_keywords):
            return IntentType.CODE


        return IntentType.GENERAL

    def rewrite_query(self, question: str, history: List[Dict[str, str]]) -> str:
        if not history:
            return question
            
        pronouns = ["it", "they", "this", "that", "these", "those", "he", "she", "him", "her", "them", "then", "there"]
        words = question.lower().split()
        needs_rewrite = len(words) < 4 or any(p in words for p in pronouns)
        
        if not needs_rewrite:
            return question
            
        history_str = ""
        for msg in history:
            history_str += f"{msg['sender']}: {msg['text']}\n"
            
        rewrite_prompt = (
            "Given the following conversation history and a follow-up question, rewrite the follow-up question "
            "to be a standalone query search term that includes all necessary context from history.\n\n"
            "History:\n"
            f"{history_str}\n"
            f"Follow-up Question: {question}\n\n"
            "Standalone Query:"
        )
        try:
            res = self.llm.generate(rewrite_prompt)
            rewritten = res.get("answer", "").strip()
            if rewritten:
                return rewritten
        except Exception as e:
            logger.warning(f"Failed to rewrite query: {e}")
        return question

    def answer_question(
        self, 
        db: Session, 
        context: RequestContext,
        question: str,
        stream: bool = False
    ) -> Dict[str, Any]:
        t_total_start = time.monotonic()

        # 1. Memory Manager
        history = self._get_history(db, context.conversation_id)

        # 2. Intent Classifier using typed Enum
        intent = self.classify_intent(question)
        logger.info(f"[Intent Router] Typed Intent: {intent.value} (Workspace: {context.workspace_id})")

        # Handle Greetings / Small Talk directly
        if intent == IntentType.GREETING:
            ans = "Hello! 👋 I am your enterprise AI Knowledge Assistant. How can I assist you with your workspace documents today?"
            res = {"answer": ans, "sources": [], "confidence": 1.0, "confidence_reason": "✓ Greeting resolved via rule routing."}
            if stream:
                res["stream"] = (t for t in [ans])
            return res

        if intent == IntentType.SMALL_TALK:
            ans = "You're very welcome! Let me know if you have any questions about your documents."
            res = {"answer": ans, "sources": [], "confidence": 1.0, "confidence_reason": "✓ Small talk resolved via rule routing."}
            if stream:
                res["stream"] = (t for t in [ans])
            return res

        # 3. Query Rewrite & Retrieval
        rewritten_query = self.rewrite_query(question, history)
        db_chunks = self._get_workspace_chunks(db, context)

        if not db_chunks or context.search_scope == "none":
            ans = "I couldn't find any uploaded documents in this workspace to answer your query." if db_chunks is None else ""
            if context.search_scope == "none":
                ans = ""
            if stream:
                return {
                    "stream": self.llm.generate_stream(question, "You are a helpful AI assistant.", history),
                    "sources": [],
                    "confidence": 1.0,
                    "confidence_reason": "General chat query resolved without document search."
                }
            else:
                gen_res = self.llm.generate(question, "You are a helpful AI assistant.", history)
                cleaned_ans, _ = ResponseValidator.validate_and_repair(gen_res["answer"])
                return {
                    "answer": cleaned_ans,
                    "sources": [],
                    "confidence": 1.0,
                    "confidence_reason": "General chat query resolved without document search."
                }

        # 4. Hybrid Retrieval
        filter_kwargs = {"workspace_id": context.workspace_id}
        if context.user_id:
            filter_kwargs["user_id"] = context.user_id

        retrieved = self.retriever.retrieve(
            query=rewritten_query,
            db_chunks=db_chunks,
            top_k=settings.TOP_K,
            filter_dict=filter_kwargs
        )

        # 5. Context Compressor Phase
        compressed_chunks = ContextCompressor.compress_chunks(rewritten_query, retrieved, max_sentences_per_chunk=4)

        # 6. Build Context & Sources
        context_str = ""
        sources = []
        for idx, chunk in enumerate(compressed_chunks):
            meta = chunk.get("metadata", {})
            filename = meta.get("filename") or "Document"
            page = meta.get("page_number") or 1
            score = chunk.get("hybrid_score") or chunk.get("score") or 0.8
            context_str += f"--- Chunk {idx+1} | Source: {filename} | Page: {page} ---\n{chunk.get('text')}\n\n"
            
            sources.append(SourceCitation(
                chunk_id=str(chunk.get("id", "")),
                filename=filename,
                page=page,
                text=chunk.get("text", "")[:150] + "...",
                score=score
            ))

        # Deduplicate sources
        seen = set()
        unique_sources = []
        for s in sources:
            key = (s.filename, s.page)
            if key not in seen:
                seen.add(key)
                unique_sources.append(s)

        # 7. Select System Prompt based on IntentType
        if intent == IntentType.PDF:
            system_prompt = PDF_SYSTEM_PROMPT
        elif intent == IntentType.INTERVIEW:
            system_prompt = INTERVIEW_SYSTEM_PROMPT
        elif intent == IntentType.CODE:
            system_prompt = CODE_SYSTEM_PROMPT
        elif intent == IntentType.COMPARISON:
            system_prompt = COMPARISON_SYSTEM_PROMPT
        elif intent == IntentType.REPORT:
            system_prompt = REPORT_SYSTEM_PROMPT
        elif intent == IntentType.SUMMARY:
            system_prompt = SUMMARY_SYSTEM_PROMPT
        else:
            system_prompt = FACTUAL_SYSTEM_PROMPT


        system_prompt += "\n" + CITATION_PROMPT
        retrieval_prompt = RETRIEVAL_PROMPT_TEMPLATE.format(question=question, context=context_str)

        confidence = 0.90 if len(unique_sources) > 0 else 0.50
        confidence_reason = f"✓ Grounded using {len(compressed_chunks)} compressed chunks from active workspace."

        if stream:
            llm_stream = self.llm.generate_stream(retrieval_prompt, system_prompt, history)
            return {
                "stream": llm_stream,
                "sources": [s.model_dump() for s in unique_sources],
                "confidence": confidence,
                "confidence_reason": confidence_reason
            }
        else:
            llm_res = self.llm.generate(retrieval_prompt, system_prompt, history)
            raw_answer = llm_res.get("answer", "")
            
            # Response Pipeline: Validator -> Formatter
            repaired_answer, warnings = ResponseValidator.validate_and_repair(raw_answer, context=context_str)
            if warnings:
                confidence_reason += "\n" + "\n".join([f"  - {w}" for w in warnings[:2]])

            ai_response = ResponseFormatter.build_ai_response(
                raw_answer=repaired_answer,
                citations=unique_sources,
                confidence=confidence,
                confidence_reason=confidence_reason,
                intent=intent,
                layout=ResponseLayout.MARKDOWN
            )

            return {
                "answer": ai_response.answer,
                "sources": [s.model_dump() for s in ai_response.citations],
                "confidence": ai_response.confidence,
                "confidence_reason": ai_response.confidence_reason,
                "ai_response": ai_response
            }

