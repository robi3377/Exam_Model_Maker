from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ParsedQuestion(BaseModel):
    """Raw question extracted from the uploaded PDF — no AI involved."""

    index: int
    raw_text: str
    type: Literal["multiple_choice", "open"]
    options_count: Optional[int] = None
    options: Optional[List[str]] = None


class CategorizedQuestion(ParsedQuestion):
    """ParsedQuestion enriched with AI-assigned category and difficulty."""

    detected_category: str
    difficulty: Literal["easy", "medium", "hard"]


class ExamStructure(BaseModel):
    """
    Complete metadata for one uploaded exam PDF.
    Persisted to disk as {structure_id}.json — never re-parsed from the original PDF.
    """

    structure_id: str
    original_filename: str
    total_questions: int
    layout: Literal["single_column", "two_column"]
    questions: List[CategorizedQuestion]
    category_distribution: Dict[str, int]
    created_at: datetime = Field(default_factory=datetime.utcnow)
