"""
Structure persistence.

ExamStructure objects are serialized to JSON and stored in data/structures/.
Each uploaded PDF produces exactly one JSON file keyed by structure_id.
Loading is O(1) — no re-parsing or AI calls.
"""
from __future__ import annotations

from pathlib import Path

from app.config import STRUCTURES_DIR
from app.models.exam import ExamStructure


def save_structure(structure: ExamStructure) -> None:
    STRUCTURES_DIR.mkdir(parents=True, exist_ok=True)
    path = STRUCTURES_DIR / f"{structure.structure_id}.json"
    path.write_text(structure.model_dump_json(indent=2), encoding="utf-8")


def load_structure(structure_id: str) -> ExamStructure:
    path = STRUCTURES_DIR / f"{structure_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"No structure found for id '{structure_id}'")
    return ExamStructure.model_validate_json(path.read_text(encoding="utf-8"))


def structure_exists(structure_id: str) -> bool:
    return (STRUCTURES_DIR / f"{structure_id}.json").exists()
