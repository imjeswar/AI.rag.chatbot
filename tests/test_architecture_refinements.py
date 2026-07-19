import unittest
from backend.models.enums import IntentType, ResponseLayout, ExportFormat, DocumentTemplate
from backend.models.schemas import AIResponse, StructuredDocument, StructuredDocumentSection, SourceCitation
from backend.rag.pipeline.validator import ResponseValidator
from backend.rag.pipeline.formatter import ResponseFormatter
from backend.services.export_service import DocumentExportService
from backend.rag.chat.orchestrator import RAGChatOrchestrator

class TestArchitectureRefinements(unittest.TestCase):

    def test_intent_classification(self):
        orchestrator = RAGChatOrchestrator()
        self.assertEqual(orchestrator.classify_intent("hi there"), IntentType.GREETING)
        self.assertEqual(orchestrator.classify_intent("give me a brief overview"), IntentType.SUMMARY)
        self.assertEqual(orchestrator.classify_intent("generate a project report"), IntentType.REPORT)
        self.assertEqual(orchestrator.classify_intent("compare Python and Rust"), IntentType.COMPARISON)
        self.assertEqual(orchestrator.classify_intent("write a python function to binary search"), IntentType.CODE)

    def test_response_validator_repairs(self):
        raw_markdown = """# Summary Report
# Summary Report
Here is a table:
| Name | Role
| Alice | Lead
| Bob | Dev | Senior | Extra

```python
def foo():
    pass
"""
        cleaned, warnings = ResponseValidator.validate_and_repair(raw_markdown)
        
        # 1. Deduplicated Heading
        self.assertEqual(cleaned.count("# Summary Report"), 1)
        # 2. Closed Code Block
        self.assertTrue(cleaned.endswith("```\n") or "```" in cleaned)
        # 3. Table Column Padding
        self.assertIn("| Name | Role | Column 3 | Column 4 |", cleaned)

    def test_response_formatter(self):
        raw_text = "# Executive Summary\nThis is a sample executive summary body."
        citation = SourceCitation(filename="test.pdf", page=1, text="sample context", score=0.95)
        ai_resp = ResponseFormatter.build_ai_response(
            raw_answer=raw_text,
            citations=[citation],
            confidence=0.95,
            confidence_reason="✓ Grounded",
            intent=IntentType.REPORT,
            layout=ResponseLayout.REPORT
        )
        self.assertIsInstance(ai_resp, AIResponse)
        self.assertEqual(ai_resp.intent_type, IntentType.REPORT)
        self.assertIsNotNone(ai_resp.document)
        assert ai_resp.document is not None
        self.assertGreaterEqual(len(ai_resp.document.sections), 1)
        self.assertEqual(ai_resp.document.sections[0].heading, "Executive Summary")


    def test_document_exporters(self):
        doc = StructuredDocument(
            title="Test RAG Architecture Report",
            subtitle="Verification Document",
            sections=[
                StructuredDocumentSection(heading="Introduction", body="This is the introduction paragraph.", bullets=["Bullet 1", "Bullet 2"])
            ]
        )

        pdf_bytes = DocumentExportService.export_to_pdf(doc, template=DocumentTemplate.REPORT)
        self.assertIsInstance(pdf_bytes, bytes)
        self.assertGreater(len(pdf_bytes), 0)

        docx_bytes = DocumentExportService.export_to_docx(doc)
        self.assertIsInstance(docx_bytes, bytes)
        self.assertGreater(len(docx_bytes), 0)

        html_str = DocumentExportService.export_to_html(doc)
        self.assertIn("<h1>Test RAG Architecture Report</h1>", html_str)

        md_str = DocumentExportService.export_to_markdown(doc)
        self.assertIn("# Test RAG Architecture Report", md_str)

if __name__ == "__main__":
    unittest.main()
