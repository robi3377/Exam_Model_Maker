"""
Category file store.

Each category gets a plain-text file in data/categories/{category}.txt.
Every question (from uploads and generated models) is appended there.

Purpose:
  1. Human-readable audit log of all questions per topic.
  2. Deduplication seed: the generator reads recent entries to avoid
     generating questions too similar to existing ones.
"""
from __future__ import annotations

from pathlib import Path
from typing import List

from app.config import CATEGORIES_DIR


def append_to_category(
    category: str,
    question_texts: List[str],
    source_id: str,
    difficulties: List[str] | None = None,
) -> None:
    """
    Append one or more question texts to the category file.

    Args:
        category:       Category name (used as filename).
        question_texts: Plain-text question bodies.
        source_id:      The structure_id or model_id they came from.
        difficulties:   Optional parallel list of difficulty labels.
    """
    CATEGORIES_DIR.mkdir(parents=True, exist_ok=True)
    path = CATEGORIES_DIR / f"{category}.txt"

    diffs = difficulties or ["unknown"] * len(question_texts)

    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"\n=== source:{source_id} ===\n")
        for text, diff in zip(question_texts, diffs):
            fh.write(f"[{diff.upper()}] {text.strip()}\n")


def read_category(category: str, limit: int = 20) -> List[str]:
    """
    Return up to `limit` recent question texts from the category file.
    Used by the generator to build the "already seen" block in prompts.
    """
    path = CATEGORIES_DIR / f"{category}.txt"
    if not path.exists():
        return []

    lines = path.read_text(encoding="utf-8").splitlines()
    question_lines = [
        line.split("] ", 1)[-1].strip()
        for line in lines
        if line.startswith("[") and "] " in line
    ]
    return question_lines[-limit:]
