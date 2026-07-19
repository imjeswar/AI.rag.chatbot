import re
import logging
from typing import List, Dict, Any, Optional
from backend.models.schemas import (
    StructuredDocument,
    StructuredDocumentSection,
    StructuredDocumentTable,
    SourceCitation,
    AIResponse
)
from backend.models.enums import IntentType, ResponseLayout

logger = logging.getLogger(__name__)

class ResponseFormatter:
    """
    Parses cleaned markdown text into a StructuredDocument representation,
    isolating section headings, paragraphs, markdown tables, and code blocks.
    """

    @classmethod
    def parse_to_structured_document(
        cls,
        title: str,
        content: str,
        citations: Optional[List[SourceCitation]] = None,
        subtitle: Optional[str] = None
    ) -> StructuredDocument:
        sections: List[StructuredDocumentSection] = []
        tables: List[StructuredDocumentTable] = []
        code_blocks: List[Dict[str, str]] = []

        # 1. Extract Code Blocks
        code_pattern = r'```(\w*)\n(.*?)```'
        raw_code_matches = re.findall(code_pattern, content, flags=re.DOTALL)
        for lang, code_text in raw_code_matches:
            code_blocks.append({
                "language": lang.strip() or "text",
                "code": code_text.strip()
            })

        # Remove code blocks temporarily for section parsing
        content_no_code = re.sub(code_pattern, '[CODE_BLOCK_PLACEHOLDER]', content, flags=re.DOTALL)

        # 2. Extract Tables
        lines = content_no_code.splitlines()
        current_section_title = "Overview"
        current_section_body = []
        current_bullets = []

        in_table = False
        table_lines = []

        def flush_section():
            nonlocal current_section_title, current_section_body, current_bullets
            body_str = "\n".join(current_section_body).strip()
            if body_str or current_bullets:
                sections.append(StructuredDocumentSection(
                    heading=current_section_title,
                    body=body_str,
                    bullets=list(current_bullets)
                ))
            current_section_body = []
            current_bullets = []

        def parse_and_add_table(t_lines: List[str]):
            if not t_lines:
                return
            parsed_rows = []
            for l in t_lines:
                cells = [c.strip() for c in l.strip().strip('|').split('|')]
                parsed_rows.append(cells)
            if not parsed_rows:
                return
            headers = parsed_rows[0]
            data_rows = []
            for r in parsed_rows[1:]:
                # skip separator row
                if all(set(c).issubset({'-', ':', ' '}) for c in r if c):
                    continue
                data_rows.append(r)
            tables.append(StructuredDocumentTable(headers=headers, rows=data_rows))

        for line in lines:
            stripped = line.strip()
            if stripped.startswith('|') and '|' in stripped[1:]:
                in_table = True
                table_lines.append(line)
                continue
            else:
                if in_table:
                    parse_and_add_table(table_lines)
                    table_lines = []
                    in_table = False

            if stripped.startswith('#'):
                flush_section()
                current_section_title = re.sub(r'^#+\s*', '', stripped)
            elif stripped.startswith(('-', '*', '+')) and not stripped.startswith('---'):
                bullet_text = re.sub(r'^[\-\*\+]\s*', '', stripped)
                current_bullets.append(bullet_text)
            else:
                if stripped != '[CODE_BLOCK_PLACEHOLDER]':
                    current_section_body.append(line)

        if in_table:
            parse_and_add_table(table_lines)
        flush_section()

        return StructuredDocument(
            title=title,
            subtitle=subtitle,
            sections=sections,
            tables=tables,
            code_blocks=code_blocks,
            citations=citations or [],
            metadata={"parsed_sections_count": len(sections)}
        )

    @classmethod
    def build_ai_response(
        cls,
        raw_answer: str,
        citations: List[SourceCitation],
        confidence: float,
        confidence_reason: str,
        intent: IntentType,
        layout: ResponseLayout,
        usage: Optional[Dict[str, Any]] = None
    ) -> AIResponse:

        doc = cls.parse_to_structured_document(
            title=f"AI Response - {intent.value.title()}",
            content=raw_answer,
            citations=citations
        )
        return AIResponse(
            answer=raw_answer,
            citations=citations,
            followups=[],
            confidence=confidence,
            confidence_reason=confidence_reason,
            export_ready=True,
            intent_type=intent,
            layout=layout,
            document=doc,
            metadata={"intent": intent.value, "layout": layout.value},
            usage=usage or {}
        )
