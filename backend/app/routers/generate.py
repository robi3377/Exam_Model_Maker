"""
POST /api/generate

Accepts a structure_id + number_of_models.
Generates N exam models, validates them, renders PDFs, optionally zips.

Key invariant:
  load_structure() reads from disk — the original PDF is never touched.
  All N models reuse the same in-memory ExamStructure object.
"""
from __future__ import annotations

import uuid
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException

from app.config import GENERATED_DIR
from app.models.generation import (
    GenerateRequest,
    GenerateResponse,
    GeneratedExamModel,
    ModelDownloadInfo,
)
from app.services.generator import generate_exam_model
from app.services.pdf_renderer import render_exam_pdf
from app.services.validator import validate_mcq_questions
from app.storage.category_store import append_to_category
from app.storage.structure_store import load_structure

router = APIRouter(tags=["generate"])


@router.post("/generate", response_model=GenerateResponse)
async def generate_models(request: GenerateRequest):
    # -----------------------------------------------------------------------
    # Load structure ONCE — all N models share this object
    # -----------------------------------------------------------------------
    try:
        structure = load_structure(request.structure_id)
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=f"Structure '{request.structure_id}' not found. Upload a PDF first.",
        )

    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    batch_id = str(uuid.uuid4())[:8]
    generated_models: list[GeneratedExamModel] = []

    try:
        for model_num in range(1, request.number_of_models + 1):
            model_id = f"{request.structure_id[:8]}-m{model_num:02d}-{batch_id}"

            # -----------------------------------------------------------------
            # Generate questions (uses stored structure, no PDF I/O)
            # -----------------------------------------------------------------
            questions = generate_exam_model(
                structure,
                model_num,
                num_questions=request.num_questions,
                question_type=request.question_type,
                options_count=request.options_count,
                coding_language=request.coding_language,
                difficulty=request.difficulty,
                category_overrides=request.category_overrides,
            )

            # -----------------------------------------------------------------
            # Validate MCQ correctness (second AI pass)
            # -----------------------------------------------------------------
            questions = validate_mcq_questions(questions)

            # -----------------------------------------------------------------
            # Persist generated questions to category files
            # -----------------------------------------------------------------
            for q in questions:
                append_to_category(
                    category=q.category,
                    question_texts=[q.text],
                    source_id=model_id,
                    difficulties=[q.difficulty],
                )

            # -----------------------------------------------------------------
            # Render PDF
            # -----------------------------------------------------------------
            pdf_filename = f"{model_id}.pdf"
            pdf_path = GENERATED_DIR / pdf_filename

            exam_model = GeneratedExamModel(
                model_id=model_id,
                structure_id=request.structure_id,
                model_number=model_num,
                questions=questions,
                pdf_path=str(pdf_path),
                created_at=datetime.utcnow(),
            )

            render_exam_pdf(
                model=exam_model,
                structure=structure,
                output_path=pdf_path,
                exam_title=structure.original_filename,
            )

            generated_models.append(exam_model)

    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Generation failed: {exc}") from exc

    # -----------------------------------------------------------------------
    # Create ZIP if more than one model
    # -----------------------------------------------------------------------
    zip_url = ""
    if len(generated_models) > 1:
        zip_filename = f"exam-models-{batch_id}.zip"
        zip_path = GENERATED_DIR / zip_filename
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for m in generated_models:
                zf.write(Path(m.pdf_path), Path(m.pdf_path).name)
        zip_url = f"/api/download/{zip_filename}"

    return GenerateResponse(
        structure_id=request.structure_id,
        models=[
            ModelDownloadInfo(
                model_id=m.model_id,
                model_number=m.model_number,
                download_url=f"/api/download/{Path(m.pdf_path).name}",
            )
            for m in generated_models
        ],
        zip_download_url=zip_url,
    )
