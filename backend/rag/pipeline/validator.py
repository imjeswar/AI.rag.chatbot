import re
import logging
from typing import List, Tuple, Optional, Dict, Any

logger = logging.getLogger(__name__)

class ResponseValidator:
    """
    Validates and cleans raw LLM generated content before returning to user or exporters.
    Handles:
    - Malformed markdown tables (padding missing columns, restoring headers)
    - Unclosed code blocks (fenced ``` handling)
    - Duplicated consecutive headings
    - Citation grounding checks
    """

    @staticmethod
    def fix_code_blocks(text: str) -> str:
        """Ensures all markdown triple backtick code blocks are properly closed."""
        code_block_matches = re.findall(r'```', text)
        if len(code_block_matches) % 2 != 0:
            logger.info("[Validator] Unclosed code block detected. Appending closing triple backticks.")
            text = text.rstrip() + "\n```\n"
        return text

    @staticmethod
    def fix_malformed_tables(text: str) -> str:
        """Identifies markdown pipe tables and ensures header separators and column alignments are valid."""
        lines = text.splitlines()
        new_lines = []
        in_table = False
        table_lines = []

        def repair_table(t_lines: List[str]) -> List[str]:
            if not t_lines:
                return []
            
            repaired = []
            parsed_rows = []
            for line in t_lines:
                cells = [c.strip() for c in line.strip().strip('|').split('|')]
                parsed_rows.append(cells)

            if not parsed_rows:
                return t_lines

            max_cols = max(len(row) for row in parsed_rows)
            max_cols = max(max_cols, 1)

            # Header row
            header_cells = parsed_rows[0]
            while len(header_cells) < max_cols:
                header_cells.append(f"Column {len(header_cells)+1}")
            repaired.append("| " + " | ".join(header_cells) + " |")

            # Separator row check
            if len(parsed_rows) > 1 and all(set(c).issubset({'-', ':', ' '}) for c in parsed_rows[1] if c):
                sep_cells = ["---"] * max_cols
                repaired.append("| " + " | ".join(sep_cells) + " |")
                data_rows = parsed_rows[2:]
            else:
                sep_cells = ["---"] * max_cols
                repaired.append("| " + " | ".join(sep_cells) + " |")
                data_rows = parsed_rows[1:]

            for row in data_rows:
                while len(row) < max_cols:
                    row.append("-")
                repaired.append("| " + " | ".join(row[:max_cols]) + " |")

            return repaired

        for line in lines:
            if line.strip().startswith('|') and '|' in line.strip()[1:]:
                in_table = True
                table_lines.append(line)
            else:
                if in_table:
                    new_lines.extend(repair_table(table_lines))
                    table_lines = []
                    in_table = False
                new_lines.append(line)

        if in_table:
            new_lines.extend(repair_table(table_lines))

        return "\n".join(new_lines)

    @staticmethod
    def deduplicate_headings(text: str) -> str:
        """Removes back-to-back duplicate headings."""
        lines = text.splitlines()
        cleaned = []
        last_heading = None

        for line in lines:
            stripped = line.strip()
            if stripped.startswith('#'):
                heading_text = re.sub(r'^#+\s*', '', stripped).lower()
                if heading_text == last_heading:
                    logger.info(f"[Validator] Duplicate heading omitted: '{stripped}'")
                    continue
                last_heading = heading_text
            else:
                if stripped:  # non-empty line resets last heading if needed, or keeps it until next header
                    pass
            cleaned.append(line)

        return "\n".join(cleaned)

    @classmethod
    def validate_and_repair(
        cls,
        answer: str,
        context: str = "",
        target_word_count: Optional[int] = None
    ) -> Tuple[str, List[str]]:
        """
        Runs full validation and repair suite on LLM text output.
        Returns repaired answer text and list of validation warning messages.
        """
        warnings = []
        text = answer

        # 1. Fix code blocks
        text = cls.fix_code_blocks(text)

        # 2. Fix malformed markdown tables
        text = cls.fix_malformed_tables(text)

        # 3. Remove duplicate headings
        text = cls.deduplicate_headings(text)

        # 4. Word count check if target provided
        if target_word_count:
            words = text.split()
            if len(words) > target_word_count * 1.5:
                warnings.append(f"Answer word count ({len(words)}) significantly exceeded target ({target_word_count}).")

        # 5. Fact/Number grounding warnings
        if context:
            digits_in_ans = set(re.findall(r'\b\d{2,}\b', text))
            context_lower = context.lower()
            for digit in digits_in_ans:
                if digit not in context_lower:
                    warnings.append(f"Unverified number '{digit}' in generated text.")

        return text, warnings
