import re
from dataclasses import dataclass
from typing import Optional
from backend.models.enums import ResponseLayout

@dataclass
class ResponseStyle:
    max_words: Optional[int] = None
    paragraph_limit: Optional[int] = None
    layout: ResponseLayout = ResponseLayout.PARAGRAPH
    tone: str = "professional"
    is_brief: bool = False
    is_detailed: bool = False
    is_eli5: bool = False

class ResponseStyleParser:
    @staticmethod
    def parse(question: str) -> ResponseStyle:
        q_clean = question.lower()
        style = ResponseStyle()

        # Word count constraints
        word_match = re.search(r'(\d+)\s*words?', q_clean)
        if word_match:
            style.max_words = int(word_match.group(1))

        # Paragraph limits
        if "one paragraph" in q_clean or "single paragraph" in q_clean:
            style.paragraph_limit = 1
            style.is_brief = True
        elif "two paragraphs" in q_clean:
            style.paragraph_limit = 2

        # Brief vs Detailed
        if any(kw in q_clean for kw in ["brief", "short", "concise", "quick"]):
            style.is_brief = True
            if not style.max_words:
                style.max_words = 120
        elif any(kw in q_clean for kw in ["detailed", "deep dive", "in-depth", "comprehensive", "1500 words", "2000 words"]):
            style.is_detailed = True

        # ELI5
        if "eli5" in q_clean or "explain like i'm 5" in q_clean or "simple terms" in q_clean:
            style.is_eli5 = True
            style.tone = "simple"

        # Layout preferences
        if "table" in q_clean or "comparison" in q_clean:
            style.layout = ResponseLayout.TABLE
        elif "bullet" in q_clean or "list" in q_clean:
            style.layout = ResponseLayout.BULLETS
        elif "report" in q_clean:
            style.layout = ResponseLayout.REPORT

        return style
