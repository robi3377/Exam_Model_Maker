"""
PDF parsing service.

Responsibilities:
- Extract raw text from a PDF
- Detect single-column vs two-column layout via word x-position analysis
- Split text into question boundaries
- Detect multiple-choice options within each question

No AI calls happen here. This module is pure text/layout analysis.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

import pdfplumber

from app.models.exam import ParsedQuestion

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

# Matches question starters like: "1.", "1)", "Exercise 1:", "Problem 1."
# Captures the question number.
_Q_BOUNDARY = re.compile(
    r"(?m)^(\d{1,2})[.)]\s+",
)

# MCQ option patterns: a) | a. | A) | A. | (a) | (A)
_OPTION_LINE = re.compile(
    r"^\s*(?:[a-eA-E][.)]\s+|\([a-eA-E]\)\s+).+",
)

# Standalone option capture (greedy per option)
_OPTION_CAPTURE = re.compile(
    r"(?m)^[ \t]*([a-eA-E][.)]\s+.+?)(?=\n[ \t]*[a-eA-E][.)]\s|\Z)",
    re.DOTALL,
)


# ---------------------------------------------------------------------------
# Layout detection
# ---------------------------------------------------------------------------

def detect_layout(pages: list) -> str:
    """
    Heuristic: if >20 % of word x-positions fall in the right half of the page
    (x0 > 55 % of page width), the document is two-column.
    We sample the first 3 pages to keep this fast.
    """
    x_positions: List[float] = []
    page_width: float = 0.0

    for page in pages[:3]:
        words = page.extract_words()
        if not words:
            continue
        page_width = page.width
        x_positions.extend(w["x0"] for w in words)

    if not x_positions or page_width == 0:
        return "single_column"

    right_count = sum(1 for x in x_positions if x / page_width > 0.55)
    ratio = right_count / len(x_positions)
    return "two_column" if ratio > 0.20 else "single_column"


# ---------------------------------------------------------------------------
# Option extraction
# ---------------------------------------------------------------------------

def _extract_options(question_text: str) -> Tuple[List[str], str]:
    """
    Given the full text of a question (stem + possible options), split into
    (options_list, stem_only).  Returns ([], text) if no MCQ options found.
    """
    matches = _OPTION_CAPTURE.findall(question_text)
    if len(matches) < 2:
        return [], question_text.strip()

    # Find where options start in the original text
    first_option_start = question_text.find(matches[0])
    stem = question_text[:first_option_start].strip()
    options = [m.strip() for m in matches]
    return options, stem


# ---------------------------------------------------------------------------
# Question extraction
# ---------------------------------------------------------------------------

def _extract_questions(full_text: str) -> List[ParsedQuestion]:
    """
    Split the full document text into individual ParsedQuestion objects.
    Strategy: find all "N." / "N)" anchors, treat the text between consecutive
    anchors as a single question.
    """
    # Collect all (index, start_pos) pairs
    anchors = [(int(m.group(1)), m.end()) for m in _Q_BOUNDARY.finditer(full_text)]

    if not anchors:
        return []

    questions: List[ParsedQuestion] = []
    for i, (idx, start) in enumerate(anchors):
        end = anchors[i + 1][1] - len(_Q_BOUNDARY.pattern) if i + 1 < len(anchors) else len(full_text)
        # Use a safer boundary: next anchor's match start
        if i + 1 < len(anchors):
            next_match = list(_Q_BOUNDARY.finditer(full_text))[i + 1]
            end = next_match.start()
        else:
            end = len(full_text)

        raw_chunk = full_text[start:end].strip()
        options, stem = _extract_options(raw_chunk)

        questions.append(
            ParsedQuestion(
                index=idx,
                raw_text=stem,
                type="multiple_choice" if options else "open",
                options_count=len(options) if options else None,
                options=options if options else None,
            )
        )

    return sorted(questions, key=lambda q: q.index)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def parse_pdf(file_path: Path) -> Tuple[str, List[ParsedQuestion], str]:
    """
    Open a PDF and return:
        (full_text, parsed_questions, layout)

    This is the ONLY function in the system that reads the original PDF.
    It is called once per upload and its results are persisted to disk.
    """
    all_text_parts: List[str] = []
    all_pages = []

    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            all_text_parts.append(text)
            all_pages.append(page)

    layout = detect_layout(all_pages)
    full_text = "\n".join(all_text_parts)
    questions = _extract_questions(full_text)

    return full_text, questions, layout
