from enum import Enum

class IntentType(str, Enum):
    GENERAL = "general"
    SUMMARY = "summary"
    REPORT = "report"
    INTERVIEW = "interview"
    COMPARISON = "comparison"
    CODE = "code"
    QUIZ = "quiz"
    FLASHCARDS = "flashcards"
    PRESENTATION = "presentation"
    PDF = "pdf"
    DOCX = "docx"
    GREETING = "greeting"
    SMALL_TALK = "small_talk"

class ResponseLayout(str, Enum):
    PARAGRAPH = "paragraph"
    BULLETS = "bullets"
    TABLE = "table"
    REPORT = "report"
    MARKDOWN = "markdown"
    PDF = "pdf"
    DOCX = "docx"

class SearchScope(str, Enum):
    ALL = "all"
    SELECTED = "selected"
    NONE = "none"

class ExportFormat(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    MARKDOWN = "markdown"
    TXT = "txt"
    HTML = "html"
    ZIP = "zip"

class DocumentTemplate(str, Enum):
    REPORT = "report"
    RESUME = "resume"
    RESEARCH = "research"
    MEETING_NOTES = "meeting_notes"
    GENERIC = "generic"

