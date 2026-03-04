"""
FastAPI application entry point.

Starts the server, registers middleware, mounts routers,
and serves the frontend as static files.

Run from the backend/ directory:
    uvicorn app.main:app --reload
Or use the project-root launcher:
    python main.py
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    CATEGORIES_DIR,
    FRONTEND_DIR,
    GENERATED_DIR,
    STRUCTURES_DIR,
    UPLOADS_DIR,
)
from app.routers import download, generate, upload


# ---------------------------------------------------------------------------
# Startup: ensure all data directories exist
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    for directory in [UPLOADS_DIR, STRUCTURES_DIR, CATEGORIES_DIR, GENERATED_DIR]:
        directory.mkdir(parents=True, exist_ok=True)
    yield


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Exam Model Generator",
    version="1.0.0",
    description="Upload an exam PDF → generate N structurally equivalent new exam models.",
    lifespan=lifespan,
)

# CORS — permissive for development; tighten origins for production
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# API routers — all under /api prefix
# ---------------------------------------------------------------------------

app.include_router(upload.router, prefix="/api")
app.include_router(generate.router, prefix="/api")
app.include_router(download.router, prefix="/api")

# ---------------------------------------------------------------------------
# Frontend static files
# ---------------------------------------------------------------------------

# Mount CSS / JS under /static
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index():
    """Serve the SPA index page."""
    return FileResponse(str(FRONTEND_DIR / "index.html"))
