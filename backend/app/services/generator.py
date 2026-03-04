"""
Question Generation Service.

Called N times (once per exam model). Uses the already-parsed ExamStructure
loaded from disk — the original PDF is never touched again.

Flow per model:
  for each category in structure.category_distribution:
      → 1 AI call to generate `count` new questions of the right type
  All results assembled into a flat ordered list of GeneratedQuestion objects.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Dict, List, Optional

from app.models.exam import CategorizedQuestion, ExamStructure
from app.models.generation import GeneratedQuestion
from app.services.ai_client import get_ai_client

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

_SYSTEM = """Ești un examinator expert de informatică pentru examene de liceu din România (clasa 9-11).
Creezi subiecte originale, PROVOCATOARE și discriminatorii, strict în limitele programei școlare și ale categoriilor de pe pbinfo.ro.
NU genera întrebări de nivel universitar sau din materii neacoperite în liceu.

OBIECTIV PRINCIPAL: Generezi un examen de 2 ORE — fiecare întrebare trebuie să solicite cu adevărat elevul.
  • Întrebările UȘOARE nu sunt triviale: necesită gândire și urmărire, dar sunt accesibile în 2-4 minute.
  • Întrebările MEDII combină 2 concepte și necesită 5-10 minute de lucru efectiv (urmărire pas cu pas, calcule).
  • Întrebările GRELE sunt cu adevărat dificile: 12-20 minute fiecare, implică cod complex, recursivitate adâncă,
    combinare de multiple concepte, capcane subtile, sau scrierea unui algoritm complet cu analiza complexității.

REGULI DE CALITATE:
  - Variantele greșite la grilă trebuie să fie ERORI REALISTE pe care le-ar face un elev (nu răspunsuri absurde).
  - Codul din întrebări trebuie să fie corect sintactic și să producă un rezultat non-evident care necesită urmărire manuală.
  - Evită întrebările cu răspuns imediat vizibil din enunț.
  - Preferă întrebări cu capcane subtile: off-by-one, condiții de oprire, valori la limită, efecte de bord.

IMPORTANT: Toate întrebările, opțiunile, răspunsurile și explicațiile se scriu EXCLUSIV ÎN LIMBA ROMÂNĂ.
Nu parafraza întrebările deja văzute. Răspunde ÎNTOTDEAUNA doar cu JSON valid — fără markdown, fără text suplimentar."""

_DIFFICULTY_GUIDELINES: dict = {
    "easy": """\
CALIBRARE DIFICULTATE — Ușor (timp estimat: 2-4 minute/întrebare):
  - Testează un SINGUR concept izolat (ex: o singură operație pe vector, o singură regulă de recursivitate).
  - Valorile din cod sunt mici și ușor de urmărit manual (ex: n≤5, array cu 4-5 elemente).
  - Codul de urmărit are maxim 8 linii fără bucle imbricate adânci.
  - Rezultatul nu este imediat evident, dar se obține printr-un singur pas de raționament.
  - La grilă: cel puțin o variantă greșită plauzibilă (eroare tipică de calcul sau confuzie de index).""",

    "medium": """\
CALIBRARE DIFICULTATE — Mediu (timp estimat: 5-10 minute/întrebare):
  - Combină OBLIGATORIU 2 concepte sau necesită mai mulți pași de raționament.
  - Codul de urmărit are 10-18 linii sau implică recursivitate cu 3-5 niveluri de apel.
  - Valorile produc rezultate ne-triviale care necesită urmărire pas cu pas pe hârtie.
  - Include cel puțin un caz-limită sau un comportament surprinzător (ex: condiție de oprire neobvioasă).
  - La grilă: TOATE variantele greșite sunt erori realistice (calcul greșit la un pas, off-by-one, greșeală de index).
  - La deschise: cere explicarea logicii algoritmului sau scrierea unei funcții scurte.""",

    "hard": """\
CALIBRARE DIFICULTATE — Greu (timp estimat: 12-20 minute/întrebare):
  - OBLIGATORIU combină multiple concepte (ex: recursivitate + vectori, grafuri + complexitate, backtracking + optimizare).
  - Codul de urmărit are 15-30 linii sau implică recursivitate adâncă cu stivă sau mai mulți parametri care se modifică.
  - Valorile sunt alese special pentru a produce rezultate CONTRA-INTUITIVE sau pentru a activa cazuri-limită.
  - Poate include: cod cu un BUG SUBTIL pe care elevul trebuie să îl identifice; funcție care pare că face X dar face Y;
    algoritm cu complexitate surprinzătoare; condiție de terminare complexă.
  - La grilă: fiecare variantă greșită corespunde unui tip specific de eroare de raționament sau calcul.
  - La deschise: OBLIGATORIU cere scrierea unui algoritm COMPLET (nu pseudocod vag) + analiza complexității timp/spațiu.
  - NU simplifica sub pretextul clarității — dacă un elev bun are nevoie de 15 minute, e corect calibrat.""",
}

_DIFFICULTY_GUIDELINES["medium-hard"] = _DIFFICULTY_GUIDELINES["hard"]  # alias

_MCQ_SINGLE_FORMAT = """\
Fiecare întrebare trebuie să fie de tip grilă cu alegere unică (un singur răspuns corect) cu exact {n} variante de răspuns.
Format:
  "text"         : enunțul întrebării (fără etichete de variantă)
  "options"      : lista cu exact {n} variante, fiecare prefixată cu a), b), c), ...
  "correct_answer": litera variantei corecte (ex. "a", "b", "c")
  "explanation"  : explicație pas cu pas a răspunsului corect"""

_MCQ_MULTI_FORMAT = """\
Fiecare întrebare trebuie să fie de tip grilă cu alegere multiplă (pot exista mai multe răspunsuri corecte) cu exact {n} variante de răspuns.
Format:
  "text"         : enunțul întrebării (fără etichete de variantă)
  "options"      : lista cu exact {n} variante, fiecare prefixată cu a), b), c), ...
  "correct_answer": literele separate prin virgulă ale tuturor variantelor corecte (ex. "a,c" sau "b,d")
  "explanation"  : explicație pas cu pas a motivului pentru care acele variante sunt corecte"""

_OPEN_FORMAT = """\
Fiecare întrebare trebuie să fie de tip întrebare deschisă (răspuns scris).
Format:
  "text"         : enunțul întrebării
  "options"      : null
  "correct_answer": răspunsul corect sau soluția concisă
  "explanation"  : explicație detaliată / parcurgerea soluției"""

_USER_TEMPLATE = """\
Generează exact {count} întrebare(i) nouă, originală, pe tema: "{category}".

Distribuția dificultății (aproximativă): {difficulty_dist}

{difficulty_guidelines}

{format_instruction}
{lang_instruction}
FORMATARE COD SURSĂ: Dacă enunțul ("text") sau explicația ("explanation") conțin cod sursă,
înconjoară OBLIGATORIU fragmentul de cod cu tagurile [KOD] și [/KOD].
ATENȚIE: tagul de DESCHIDERE este [KOD], tagul de ÎNCHIDERE este [/KOD] (cu slash /) — NU folosi [KOD] ca tag de închidere!
În interiorul tagurilor [KOD]...[/KOD] folosește OBLIGATORIU aceste taguri:
  [NL]  = rând nou — pune [NL] NUMAI la sfârșitul unei linii de cod complete (ca și cum ai apăsa Enter în editor).
           NU pune [NL] în mijlocul unei expresii sau instrucțiuni, chiar dacă linia este lungă!
           Dacă o linie de cod este lungă, scrie-o ÎNTREAGĂ fără [NL] — sistemul o va împărți automat.
  [IND] = un nivel de indentare (4 spații) — repetă pentru niveluri multiple (ex: [IND][IND] = 8 spații)
NU folosi \\n, spații sau tab-uri reale pentru formatare — folosește DOAR [NL] și [IND].
Exemplu: "Ce afișează codul?[KOD]int x = 10;[NL]if (x > 5) {{[NL][IND]x = x * 2;[NL][IND]x = x + 1;[NL]}}[NL]return x;[/KOD]Alege varianta."

Întrebări deja utilizate pentru această categorie (NU le repeta sau parafraza):
{existing}

Returnează un obiect JSON:
{{
  "questions": [
    {{
      "text": "...",
      "options": [...] sau null,
      "correct_answer": "...",
      "explanation": "..."
    }}
  ]
}}
"""

_LANG_INSTRUCTION = """\
IMPORTANT: Pentru toate exemplele de cod și conținuturile legate de programare din această întrebare, folosește exclusiv limbajul {language}.
"""

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _difficulty_distribution(questions: List[CategorizedQuestion], target: int) -> Dict[str, int]:
    """Scale the original difficulty ratio to the target question count."""
    counts = Counter(q.difficulty for q in questions)
    total = len(questions) or 1
    dist: Dict[str, int] = {}
    allocated = 0
    keys = list(counts.keys())
    for i, diff in enumerate(keys):
        if i == len(keys) - 1:
            dist[diff] = max(1, target - allocated)
        else:
            n = max(1, round((counts[diff] / total) * target))
            dist[diff] = n
            allocated += n
    return dist


def _format_difficulty(dist: Dict[str, int]) -> str:
    return ", ".join(f"{d}: {n}" for d, n in dist.items())


def _redistribute_categories(dist: Dict[str, int], target: int) -> Dict[str, int]:
    """Scale existing category distribution to a new total question count."""
    total = sum(dist.values()) or 1
    new_dist: Dict[str, int] = {}
    allocated = 0
    keys = list(dist.keys())
    for i, cat in enumerate(keys):
        if i == len(keys) - 1:
            new_dist[cat] = max(1, target - allocated)
        else:
            n = max(1, round((dist[cat] / total) * target))
            new_dist[cat] = n
            allocated += n
    return new_dist


# ---------------------------------------------------------------------------
# Per-category generation
# ---------------------------------------------------------------------------

def _generate_for_category(
    category: str,
    count: int,
    question_type: str,
    options_count: int,
    difficulty_dist: Dict[str, int],
    existing_texts: List[str],
    coding_language: Optional[str],
    primary_difficulty: str = "medium",
) -> List[dict]:
    """
    Make one AI call to generate `count` questions for a single category.
    Returns a list of raw question dicts (before indexing).

    question_type: "multiple_select", "multiple_choice", or "open"
    options_count: number of MCQ options (2–8)
    coding_language: e.g. "C++", "Python", or None for auto
    primary_difficulty: dominant difficulty level — used to pick calibration guidelines
    """
    client = get_ai_client()

    if question_type == "multiple_select":
        fmt = _MCQ_MULTI_FORMAT.format(n=options_count)
    elif question_type == "multiple_choice":
        fmt = _MCQ_SINGLE_FORMAT.format(n=options_count)
    else:
        fmt = _OPEN_FORMAT

    lang_block = (
        _LANG_INSTRUCTION.format(language=coding_language)
        if coding_language
        else ""
    )

    existing_block = "\n".join(f"- {t}" for t in existing_texts[:15]) or "Niciuna."

    diff_guideline = _DIFFICULTY_GUIDELINES.get(
        primary_difficulty,
        _DIFFICULTY_GUIDELINES["medium"],
    )

    user_prompt = _USER_TEMPLATE.format(
        count=count,
        category=category,
        difficulty_dist=_format_difficulty(difficulty_dist),
        difficulty_guidelines=diff_guideline,
        format_instruction=fmt,
        lang_instruction=lang_block,
        existing=existing_block,
    )

    raw = client.chat_json(system_prompt=_SYSTEM, user_prompt=user_prompt, temperature=0.75)

    try:
        parsed = json.loads(raw)
        array = parsed.get("questions", parsed) if isinstance(parsed, dict) else parsed
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"AI returned invalid JSON for category '{category}': {exc}\nRaw: {raw[:500]}"
        )

    return array[:count]  # Guard against over-generation


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_exam_model(
    structure: ExamStructure,
    model_number: int,
    num_questions: Optional[int] = None,
    question_type: Optional[str] = None,
    options_count: Optional[int] = None,
    coding_language: Optional[str] = None,
    difficulty: Optional[str] = None,
    category_overrides: Optional[Dict[str, int]] = None,
) -> List[GeneratedQuestion]:
    """
    Generate a complete set of questions for one exam model.

    Args:
        structure:          parsed exam structure (from disk, no PDF I/O)
        model_number:       which model number this is
        num_questions:      override total question count (redistributed proportionally)
        question_type:      override type — "open", "multiple_choice", or "multiple_select"
        options_count:      override number of MCQ options (2–8); defaults to template or 4
        coding_language:    programming language for code examples (None = from model)
        difficulty:         force all questions to "easy"/"medium"/"hard"; None = keep original distribution
        category_overrides: exact per-category question counts; takes priority over num_questions
    """
    from app.storage.category_store import read_category  # local import avoids circular

    cat_dist = dict(structure.category_distribution)
    if category_overrides is not None:
        # Keep only categories that exist in the structure and have count > 0
        cat_dist = {
            cat: category_overrides[cat]
            for cat in cat_dist
            if category_overrides.get(cat, 0) > 0
        }
    elif num_questions is not None:
        cat_dist = _redistribute_categories(cat_dist, num_questions)

    all_questions: List[GeneratedQuestion] = []
    question_index = 1

    for category, count in cat_dist.items():
        category_qs = [q for q in structure.questions if q.detected_category == category]
        if not category_qs:
            continue

        template = category_qs[0]

        # Resolve effective question type
        effective_type = question_type if question_type is not None else template.type
        stored_type = effective_type if effective_type in ("multiple_choice", "multiple_select", "open") else template.type

        # Resolve effective options count
        if effective_type == "open":
            effective_options_count = 0  # not used
        else:
            effective_options_count = options_count or template.options_count or 4

        # Resolve difficulty distribution
        if difficulty is not None:
            difficulty_dist = {difficulty: count}   # all questions at specified level
        else:
            difficulty_dist = _difficulty_distribution(category_qs, count)

        existing = read_category(category, limit=20)

        effective_difficulty = difficulty or next(iter(difficulty_dist.keys()), "medium")

        raw_questions = _generate_for_category(
            category=category,
            count=count,
            question_type=effective_type,
            options_count=effective_options_count,
            difficulty_dist=difficulty_dist,
            existing_texts=existing,
            coding_language=coding_language,
            primary_difficulty=effective_difficulty,
        )
        for raw_q in raw_questions:
            all_questions.append(
                GeneratedQuestion(
                    index=question_index,
                    text=raw_q.get("text", ""),
                    type=stored_type,
                    options=raw_q.get("options"),
                    correct_answer=raw_q.get("correct_answer"),
                    explanation=raw_q.get("explanation", ""),
                    category=category,
                    difficulty=effective_difficulty,
                )
            )
            question_index += 1

    return all_questions
