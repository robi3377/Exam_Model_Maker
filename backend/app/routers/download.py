"""
GET /api/download/{filename}

Serves generated PDF and ZIP files from data/generated/.
Path-traversal safe: only the filename component is used.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.config import GENERATED_DIR

router = APIRouter(tags=["download"])


@router.get("/download/{filename}")
async def download_file(filename: str):
    # Strip any directory components — prevent path traversal
    safe_name = Path(filename).name
    file_path = GENERATED_DIR / safe_name

    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"File '{safe_name}' not found.")

    if safe_name.endswith(".zip"):
        media_type = "application/zip"
    else:
        media_type = "application/pdf"

    return FileResponse(
        path=str(file_path),
        filename=safe_name,
        media_type=media_type,
    )
