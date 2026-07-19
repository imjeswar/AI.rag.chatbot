import re
import logging
from backend.models.enums import IntentType

logger = logging.getLogger(__name__)

class IntentClassifier:
    @staticmethod
    def classify(question: str) -> IntentType:
        q_clean = question.lower().strip()

        # Check export document triggers
        if any(kw in q_clean for kw in ["generate pdf", "export as pdf", "make a pdf", "download pdf", "save pdf", "pdf report"]):
            return IntentType.PDF
        if any(kw in q_clean for kw in ["generate docx", "export as word", "make a word doc", "docx"]):
            return IntentType.DOCX

        # Check specific functional intents
        if any(kw in q_clean for kw in ["quiz", "multiple choice", "mcq", "mcqs", "questions and options"]):
            return IntentType.QUIZ
        if any(kw in q_clean for kw in ["flashcard", "flash cards", "study cards"]):
            return IntentType.FLASHCARDS
        if any(kw in q_clean for kw in ["presentation", "slide deck", "powerpoint", "slides"]):
            return IntentType.PRESENTATION
        if any(kw in q_clean for kw in ["compare", "vs", "versus", "difference between", "comparison table"]):
            return IntentType.COMPARISON
        if any(kw in q_clean for kw in ["interview", "candidate", "why should we hire", "introduce yourself", "tell me about yourself"]):
            return IntentType.INTERVIEW
        if any(kw in q_clean for kw in ["code", "architecture", "database", "implementation", "tech stack", "function", "class", "algorithm"]):
            return IntentType.CODE
        if any(kw in q_clean for kw in ["report", "project report", "research paper", "executive summary", "whitepaper"]):
            return IntentType.REPORT
        if any(kw in q_clean for kw in ["summarize", "summary", "key takeaways", "brief description", "overview"]):
            return IntentType.SUMMARY

        return IntentType.GENERAL
