"""
AI Categorization Service.

Called EXACTLY ONCE per uploaded PDF (during the upload phase).
Classifies all extracted questions into CS topics (Romanian high school curriculum)
and assigns difficulty levels.

The result is stored in ExamStructure.questions and persisted to disk.
No re-calls happen during generation.

Categories follow the Romanian high school CS curriculum as defined by pbinfo.ro:
  9th  grade: algoritmi_elementari, vectori, matrice, siruri_caractere,
              sortare, cautare, operatii_biti
  10th grade: subprograme, recursivitate, divide_et_impera, stiva_coada,
              liste_legate, combinatorica, complexitate
  11th grade: backtracking, greedy, programare_dinamica, grafuri, arbori, oop
"""
from __future__ import annotations

import json
from typing import List

from app.models.exam import CategorizedQuestion, ParsedQuestion
from app.services.ai_client import get_ai_client

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

_SYSTEM = """Ești un expert în analiza subiectelor de informatică pentru liceu din România.
Sarcina ta este să clasifici întrebările de examen după capitolele din programa de liceu
(conform curriculum-ului românesc — pbinfo.ro) și să le atribuie nivelul de dificultate.
Răspunde ÎNTOTDEAUNA doar cu JSON valid — fără markdown, fără text suplimentar."""

# Full Romanian high school CS curriculum (pbinfo.ro, classes 9–11)
_VALID_CATEGORIES = [
    # Clasa a 9-a
    "algoritmi_elementari",   # sume/produse, max/min, cifre, divizibilitate, baze de numeratie
    "vectori",                # tablouri unidimensionale: parcurgere, sortare, cautare, secvente
    "matrice",                # tablouri bidimensionale: parcurgere, matrice patratice
    "siruri_caractere",       # prelucrari pe siruri de caractere
    "sortare",                # algoritmi de sortare (bubble, selection, insertion, merge, quick)
    "cautare",                # cautare liniara si binara
    "operatii_biti",          # operatii pe biti (AND, OR, XOR, shift)
    # Clasa a 10-a
    "subprograme",            # functii si proceduri, parametri, valori returnate
    "recursivitate",          # subprograme recursive
    "divide_et_impera",       # metoda divide et impera
    "stiva_coada",            # structuri de date liniare: stiva si coada
    "liste_legate",           # liste simplu si dublu inlantuite
    "combinatorica",          # combinatorica si numarare
    "complexitate",           # analiza eficientei algoritmilor (O-notation)
    # Clasa a 11-a
    "backtracking",           # metoda backtracking, probleme combinatoriale
    "greedy",                 # metoda greedy
    "programare_dinamica",    # programare dinamica
    "grafuri",                # teoria grafurilor: BFS, DFS, drumuri minime, costuri
    "arbori",                 # arbori binari, arbori cu radacina, parcurgeri
    "oop",                    # programare orientata pe obiecte, polimorfism
    # Diverse
    "diverse",                # altele / nu se incadreaza clar
]

_USER_TEMPLATE = """\
Analizează următoarele {count} întrebări de examen de informatică pentru liceu (România)
și clasifică fiecare după capitolul din programa școlară.

Întrebări:
{questions_json}

Pentru fiecare întrebare returnează:
- "index"     : numărul întrebării (integer)
- "category"  : una din {categories}
- "difficulty": una din "easy" (cunoștințe de bază), "medium" (aplicare), "hard" (analiză/sinteză)

Răspunde cu un obiect JSON cu o singură cheie "questions":
{{
  "questions": [
    {{"index": 1, "category": "vectori", "difficulty": "medium"}},
    ...
  ]
}}
"""


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def categorize_questions(questions: List[ParsedQuestion]) -> List[CategorizedQuestion]:
    """
    Send ALL questions to the AI in a single call and return them enriched
    with detected_category and difficulty.

    This is the only AI call in the upload pipeline.
    """
    client = get_ai_client()

    questions_payload = [
        {"index": q.index, "text": q.raw_text, "type": q.type}
        for q in questions
    ]

    user_prompt = _USER_TEMPLATE.format(
        count=len(questions),
        questions_json=json.dumps(questions_payload, indent=2, ensure_ascii=False),
        categories=_VALID_CATEGORIES,
    )

    raw = client.chat_json(system_prompt=_SYSTEM, user_prompt=user_prompt, temperature=0.1)

    try:
        parsed = json.loads(raw)
        array = parsed.get("questions", parsed) if isinstance(parsed, dict) else parsed
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"AI returned invalid JSON during categorization: {exc}\nRaw: {raw[:500]}"
        )

    cat_map: dict[int, dict] = {item["index"]: item for item in array}

    result: List[CategorizedQuestion] = []
    for q in questions:
        info = cat_map.get(q.index, {})
        category = info.get("category", "diverse")
        if category not in _VALID_CATEGORIES:
            category = "diverse"
        difficulty = info.get("difficulty", "medium")
        if difficulty not in ("easy", "medium", "hard"):
            difficulty = "medium"

        result.append(
            CategorizedQuestion(
                **q.model_dump(),
                detected_category=category,
                difficulty=difficulty,
            )
        )

    return result
