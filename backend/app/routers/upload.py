"""
POST /api/upload-model

Accepts a PDF, runs the full parsing + AI categorization pipeline,
persists the result, and returns the structure_id for downstream use.

Pipeline (runs once per PDF):
  1. Save upload to disk
  2. parse_pdf()           → pdfplumber, no AI
  3. categorize_questions() → 1 AI call for the whole document
  4. save_structure()       → JSON to disk
  5. append_to_category()   → per-category .txt files
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.config import UPLOADS_DIR
from app.models.exam import ExamStructure
from app.services.ai_analyzer import categorize_questions
from app.services.pdf_parser import parse_pdf
from app.storage.category_store import append_to_category
from app.storage.structure_store import save_structure

router = APIRouter(tags=["upload"])


@router.post("/upload-model")
async def upload_model(file: UploadFile = File(...)):
    # -----------------------------------------------------------------------
    # 1. Validate file type
    # -----------------------------------------------------------------------
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    structure_id = str(uuid.uuid4())
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    upload_path = UPLOADS_DIR / f"{structure_id}.pdf"

    try:
        # -------------------------------------------------------------------
        # 2. Persist raw upload
        # -------------------------------------------------------------------
        content = await file.read()
        upload_path.write_bytes(content)

        # -------------------------------------------------------------------
        # 3. Parse PDF — the ONLY point where the original file is read
        # -------------------------------------------------------------------
        _, parsed_questions, layout = parse_pdf(upload_path)

        if not parsed_questions:
            raise HTTPException(
                status_code=422,
                detail=(
                    "No questions could be extracted from this PDF. "
                    "Make sure questions are numbered (e.g. '1.', '2)'...)."
                ),
            )

        # -------------------------------------------------------------------
        # 4. AI categorization — single call for the entire document
        # -------------------------------------------------------------------
        categorized = categorize_questions(parsed_questions)

        # -------------------------------------------------------------------
        # 5. Build and persist structure
        # -------------------------------------------------------------------
        category_distribution = dict(Counter(q.detected_category for q in categorized))

        structure = ExamStructure(
            structure_id=structure_id,
            original_filename=file.filename or "unknown.pdf",
            total_questions=len(categorized),
            layout=layout,
            questions=categorized,
            category_distribution=category_distribution,
            created_at=datetime.utcnow(),
        )
        save_structure(structure)

        # -------------------------------------------------------------------
        # 6. Append to per-category files
        # -------------------------------------------------------------------
        for q in categorized:
            append_to_category(
                category=q.detected_category,
                question_texts=[q.raw_text],
                source_id=structure_id,
                difficulties=[q.difficulty],
            )

        return {
            "structure_id": structure_id,
            "original_filename": file.filename,
            "total_questions": structure.total_questions,
            "layout": structure.layout,
            "category_distribution": structure.category_distribution,
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Processing failed: {exc}") from exc
