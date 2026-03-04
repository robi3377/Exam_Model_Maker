"""
MCQ Validation Service.

After generation, all multiple-choice questions are sent to the AI in a single
batch for a second-pass correctness check. Open questions are passed through
unchanged (deterministic validation isn't feasible without domain knowledge).

The validator:
  - Confirms the claimed correct answer is actually correct
  - Corrects the answer label if the AI disagrees
  - Never removes or rewrites questions — only patches the correct_answer field
"""
from __future__ import annotations

import json
from typing import List

from app.models.generation import GeneratedQuestion
from app.services.ai_client import get_ai_client

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

_SYSTEM = """You are a rigorous computer science exam question validator.
For each MCQ provided, verify that the claimed correct answer is truly correct
and that the distractors are plausible but wrong. If the claimed answer is
incorrect, provide the right one. Always respond with valid JSON only."""

_USER_TEMPLATE = """\
Validate the following multiple-choice questions. For each:
1. Check if "claimed_answer" is actually correct.
2. If not, provide the correct option letter.

Questions:
{payload_json}

Return a JSON object:
{{
  "validations": [
    {{
      "index": 1,
      "is_valid": true,
      "correct_answer": "a",
      "issue": null
    }},
    ...
  ]
}}
If a question is valid, set is_valid=true and repeat the claimed_answer unchanged.
"""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_mcq_questions(questions: List[GeneratedQuestion]) -> List[GeneratedQuestion]:
    """
    Batch-validate all MCQ questions in `questions`.
    Returns a (possibly corrected) copy of the full question list.
    Open-ended questions are returned as-is.
    """
    mcq_qs = [q for q in questions if q.type == "multiple_choice"]
    if not mcq_qs:
        return questions

    client = get_ai_client()

    payload = [
        {
            "index": q.index,
            "text": q.text,
            "options": q.options,
            "claimed_answer": q.correct_answer,
        }
        for q in mcq_qs
    ]

    user_prompt = _USER_TEMPLATE.format(
        payload_json=json.dumps(payload, indent=2, ensure_ascii=False)
    )

    raw = client.chat_json(system_prompt=_SYSTEM, user_prompt=user_prompt, temperature=0.1)

    try:
        data = json.loads(raw)
        validations_list = data.get("validations", []) if isinstance(data, dict) else []
    except json.JSONDecodeError:
        # If validation call fails, return questions unchanged rather than crashing
        return questions

    corrections: dict[int, str] = {
        v["index"]: v["correct_answer"]
        for v in validations_list
        if not v.get("is_valid", True) and v.get("correct_answer")
    }

    corrected: List[GeneratedQuestion] = []
    for q in questions:
        if q.type == "multiple_choice" and q.index in corrections:
            q = q.model_copy(update={"correct_answer": corrections[q.index]})
        corrected.append(q)

    return corrected
