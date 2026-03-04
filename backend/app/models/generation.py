from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    structure_id: str
    number_of_models: int = Field(ge=1, le=20, description="How many exam models to produce")
    num_questions: Optional[int] = Field(
        default=None, ge=1, le=100,
        description="Override total questions per model (redistributed proportionally across categories)"
    )
    question_type: Optional[Literal["open", "multiple_choice", "multiple_select"]] = Field(
        default=None,
        description="Override question type: open (written), multiple_choice (single answer), multiple_select (multiple answers)"
    )
    options_count: Optional[int] = Field(
        default=None, ge=2, le=8,
        description="Number of answer options for MCQ questions (2-8); ignored for open questions"
    )
    coding_language: Optional[str] = Field(
        default=None,
        description="Programming language to use for all code examples (e.g. 'C++', 'Python'); None = auto-detect from model"
    )
    difficulty: Optional[Literal["easy", "medium", "hard"]] = Field(
        default=None,
        description="Force all questions to this difficulty level; None = keep original distribution from uploaded exam"
    )
    category_overrides: Optional[Dict[str, int]] = Field(
        default=None,
        description="Exact question count per category (e.g. {'recursivitate': 3, 'vectori': 2}). Overrides num_questions when provided."
    )


class GeneratedQuestion(BaseModel):
    index: int
    text: str
    type: Literal["multiple_choice", "multiple_select", "open"]
    options: Optional[List[str]] = None
    correct_answer: Optional[str] = None
    explanation: str
    category: str
    difficulty: str


class GeneratedExamModel(BaseModel):
    """In-memory representation of one generated exam before PDF rendering."""

    model_id: str
    structure_id: str
    model_number: int
    questions: List[GeneratedQuestion]
    pdf_path: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ModelDownloadInfo(BaseModel):
    model_id: str
    model_number: int
    download_url: str


class GenerateResponse(BaseModel):
    structure_id: str
    models: List[ModelDownloadInfo]
    zip_download_url: str
