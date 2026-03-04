"""
PDF Rendering Service.

Converts a GeneratedExamModel into a formatted, downloadable PDF.
Supports both single-column and two-column layouts to mirror the original exam.

Library: ReportLab (industry standard for programmatic PDF in Python)

Layout strategy:
  - Single column:
      SimpleDocTemplate. Title + questions flow on the same page.
      Each question is wrapped in KeepTogether so it never splits across pages.

  - Two column:
      BaseDocTemplate with three PageTemplates:
        "FirstPage"  — title frame (full-width, top) + two column frames below,
                        all on page 1 so questions start immediately under the title.
        "TwoColumn"  — two equal-width column frames for overflow pages.
        "Full"       — one full-width frame for the answer-key section.
      Each question is wrapped in KeepTogether.
"""
from __future__ import annotations

import html as _html
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING

from reportlab.lib import colors
from reportlab.lib.fonts import addMapping
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    FrameBreak,
    HRFlowable,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)
from reportlab.platypus.frames import Frame

if TYPE_CHECKING:
    from app.models.exam import ExamStructure
    from app.models.generation import GeneratedExamModel, GeneratedQuestion

# ---------------------------------------------------------------------------
# Page geometry
# ---------------------------------------------------------------------------

PAGE_W, PAGE_H = A4
MARGIN = 2.0 * cm
CONTENT_W = PAGE_W - 2 * MARGIN
CONTENT_H = PAGE_H - 2 * MARGIN
COL_GAP = 0.8 * cm
COL_W = (CONTENT_W - COL_GAP) / 2

# Height reserved for the title block on the first page of a two-column layout.
# Must comfortably contain: title + subtitle + HR + section header.
# Content ≈ 85 pt for a single-line title; 105 pt for a two-line title.
TITLE_BLOCK_H = 80   # points — single-line title + HR + section header
TITLE_COL_GAP =   4  # vertical gap between title block and columns

# Max characters per code line before hard-wrapping (Courier 9 pt = 5.4 pt/char).
# Keeps Preformatted blocks inside their column without overflowing.
_COURIER_CHAR_W   = 5.4          # pt per character at 9 pt
_CODE_SIDE_INDENT = 20 + 8       # leftIndent + rightIndent of "code" style
_CODE_MAX_CHARS_SINGLE  = int((CONTENT_W - _CODE_SIDE_INDENT) / _COURIER_CHAR_W)
_CODE_MAX_CHARS_TWO_COL = int((COL_W     - _CODE_SIDE_INDENT) / _COURIER_CHAR_W)


# ---------------------------------------------------------------------------
# Unicode font registration (supports Romanian diacritics: ă â î ș ț)
# ---------------------------------------------------------------------------

_BASE_FONT = "Helvetica"
_BOLD_FONT = "Helvetica-Bold"
_CODE_FONT = "Courier"          # fallback — no diacritics


def _register_unicode_fonts() -> None:
    """
    Register a Unicode-capable TTF font so Romanian diacritics render correctly.
    Falls back to Helvetica (no diacritics) if no suitable font is found.
    """
    global _BASE_FONT, _BOLD_FONT

    candidates = [
        # Windows — Arial
        ("C:/Windows/Fonts/arial.ttf",    "C:/Windows/Fonts/arialbd.ttf"),
        # Linux — DejaVu Sans
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        # macOS
        ("/Library/Fonts/Arial.ttf",      "/Library/Fonts/Arial Bold.ttf"),
    ]

    for regular, bold in candidates:
        if os.path.exists(regular) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("UniFont",      regular))
                pdfmetrics.registerFont(TTFont("UniFont-Bold", bold))
                addMapping("UniFont", 0, 0, "UniFont")
                addMapping("UniFont", 1, 0, "UniFont-Bold")
                addMapping("UniFont", 0, 1, "UniFont")       # italic → regular fallback
                addMapping("UniFont", 1, 1, "UniFont-Bold")  # bold-italic → bold fallback
                _BASE_FONT = "UniFont"
                _BOLD_FONT = "UniFont-Bold"
                return
            except Exception:
                continue


def _register_code_font() -> None:
    """
    Register a Unicode-capable monospace TTF font for code blocks.
    Standard PDF 'Courier' only covers ASCII — it cannot render Romanian
    diacritics that may appear in code comments or mixed explanations.
    Falls back to built-in Courier if no TTF is found.
    """
    global _CODE_FONT

    candidates = [
        # Windows — Courier New
        "C:/Windows/Fonts/cour.ttf",
        # Linux — DejaVu Sans Mono
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        # macOS
        "/Library/Fonts/Courier New.ttf",
        "/System/Library/Fonts/Courier New.ttf",
    ]

    for path in candidates:
        if os.path.exists(path):
            try:
                pdfmetrics.registerFont(TTFont("UniMono", path))
                _CODE_FONT = "UniMono"
                return
            except Exception:
                continue


_register_unicode_fonts()
_register_code_font()


# ---------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------

def _build_styles() -> dict:
    def ps(name: str, bold: bool = False, **kw) -> ParagraphStyle:
        return ParagraphStyle(name, fontName=(_BOLD_FONT if bold else _BASE_FONT), **kw)

    return {
        "title": ps("ExTitle", bold=True, fontSize=15, leading=20, spaceAfter=4, alignment=1),
        "subtitle": ps("ExSubtitle", fontSize=9, leading=12,
                        textColor=colors.HexColor("#666666"), spaceAfter=8, alignment=1),
        "section": ps("ExSection", bold=True, fontSize=11, leading=14, spaceBefore=10, spaceAfter=4),
        "question": ps("ExQuestion", fontSize=10, leading=14, spaceBefore=6, spaceAfter=2),
        "option":   ps("ExOption",   fontSize=10, leading=13, leftIndent=14, spaceAfter=1),
        "explanation": ps("ExExplanation", fontSize=9, leading=13, leftIndent=10, spaceAfter=6,
                           textColor=colors.HexColor("#1a1a2e")),
        "answer_label": ps("ExAnswerLabel", fontSize=9, leading=13, leftIndent=10,
                            spaceBefore=4, spaceAfter=1, textColor=colors.HexColor("#006400")),
        # Monospace style for code blocks — uses Unicode TTF so diacritics render
        "code": ParagraphStyle(
            "ExCode",
            fontName=_CODE_FONT,
            fontSize=9,
            leading=13,
            leftIndent=20,
            rightIndent=8,
            spaceBefore=4,
            spaceAfter=4,
            textColor=colors.HexColor("#1a1a2e"),
            backColor=colors.HexColor("#f4f4f4"),
        ),
        # Per-line variant: no vertical margins (consecutive lines form one block)
        "code_line": ParagraphStyle(
            "ExCodeLine",
            fontName=_CODE_FONT,
            fontSize=9,
            leading=13,
            leftIndent=20,
            rightIndent=8,
            spaceBefore=0,
            spaceAfter=0,
            textColor=colors.HexColor("#1a1a2e"),
            backColor=colors.HexColor("#f4f4f4"),
        ),
    }


# ---------------------------------------------------------------------------
# Code-block helpers
# ---------------------------------------------------------------------------

# Match [KOD]...[/KOD] — also accepts [KOD] as closing tag (common AI mistake)
_CODE_TAG_RE  = re.compile(r'\[KOD\](.*?)(?:\[/KOD\]|\[KOD\])', re.DOTALL)
# Stray tags that may survive in plain-text when the AI misplaces them
_STRAY_TAG_RE = re.compile(r'\[/?KOD\]|\[NL\]|\[IND\]')
# Detects lines that contain no letter/underscore (operators, numbers, brackets only)
_NO_LETTER_RE = re.compile(r'^[^a-zA-Z_]+$')
# Detects a line that ends with a statement boundary (; { } :)
_STMT_END_RE  = re.compile(r'[;{}:]\s*$')


def _wrap_code(code: str, max_chars: int) -> str:
    """Wrap code lines that exceed max_chars, preferring to break at a space."""
    lines = code.split('\n')
    result = []
    for line in lines:
        while len(line) > max_chars:
            # Prefer breaking at the last space that fits on the line
            break_at = line.rfind(' ', 0, max_chars)
            if break_at <= 0:
                break_at = max_chars   # no space found → hard break mid-token
            result.append(line[:break_at])
            line = '  ' + line[break_at + 1:]  # skip the space, mark continuation
        result.append(line)
    return '\n'.join(result)


def _join_continuation_lines(lines: list) -> list:
    """
    Heuristically rejoin lines that the AI split mid-expression with a wrong [NL].

    A line is treated as a continuation fragment (and appended to the previous
    line) when it:
      - is non-empty
      - contains NO alphabetic characters or underscores (only operators,
        digits, brackets, punctuation — e.g. '-', '1);', '+ 5')
      - is ≤ 15 characters long

    The join is skipped when the previous line already ends with a statement
    boundary (';', '{', '}', ':'), which means the previous line is complete.
    """
    if len(lines) < 2:
        return lines
    result = [lines[0]]
    for line in lines[1:]:
        stripped = line.strip()
        prev = result[-1]
        is_fragment = (
            stripped
            and bool(_NO_LETTER_RE.match(stripped))
            and len(stripped) <= 15
        )
        if is_fragment and not _STMT_END_RE.search(prev):
            result[-1] = prev + ' ' + stripped
        else:
            result.append(line)
    return result


def _decode_entities(text: str) -> str:
    """Iteratively decode HTML/XML entities until stable (handles any encoding depth)."""
    prev = None
    while prev != text:
        prev = text
        text = _html.unescape(text)
    return text


def _xml_escape(text: str) -> str:
    """Prepare text for ReportLab Paragraph (XML parser): decode entities then re-encode."""
    return _html.escape(_decode_entities(text), quote=False)


def _render_code_lines(code: str, line_style: ParagraphStyle, max_chars: int) -> list:
    """
    Render a decoded code block as individual Paragraph lines.

    Uses Paragraph (not Preformatted) so ReportLab's XML parser correctly
    handles entity references such as &lt; and &gt;.

    ALL spaces are converted to &nbsp; so ReportLab's word-wrap cannot split
    a code line at a space — _wrap_code already controls line length.
    """
    code = _wrap_code(code, max_chars)
    flowables = [Spacer(1, 4)]          # top padding before the block
    for line in code.split('\n'):
        # XML-encode so < > & render as actual characters, then make every
        # space non-breaking to suppress ReportLab's internal word-wrap.
        content_xml = _html.escape(line, quote=False).replace(' ', '&nbsp;')
        flowables.append(Paragraph(content_xml or '&nbsp;', line_style))
    flowables.append(Spacer(1, 4))      # bottom padding after the block
    return flowables


def _text_to_flowables(text: str, text_style: ParagraphStyle,
                       code_style: ParagraphStyle,
                       code_line_style=None,
                       prefix: str = "", max_code_chars: int = 80) -> list:
    """
    Convert a text string (possibly containing [KOD]...[/KOD] blocks) into
    a list of flowables.

    - Plain-text segments → Paragraph with text_style.
      The optional `prefix` (e.g. '<b>1.</b> ') is prepended to the first
      plain-text segment so the question number appears inline.
    - Code segments → individual Paragraph lines (via _render_code_lines):
      entities decoded to real characters, leading spaces → &nbsp;,
      long lines hard-wrapped.
    """
    line_style = code_line_style if code_line_style is not None else code_style
    parts = _CODE_TAG_RE.split(text)   # [plain, code, plain, code, ...]
    flowables = []
    prefix_used = False

    for i, part in enumerate(parts):
        if i % 2 == 1:
            # ── Code segment ──────────────────────────────────────────────
            # 1. Expand explicit formatting tags the AI writes ([NL], [IND])
            code = part.replace('[NL]', '\n').replace('[IND]', '    ')
            # 2. Normalise any raw whitespace the AI may also have used
            code = code.replace('\r\n', '\n').replace('\r', '\n')
            code = code.replace('\t', '    ')   # tabs → 4 spaces
            code = code.strip('\n')             # drop surrounding blank lines
            code = _decode_entities(code)       # decode &lt; → <  etc.
            # 3. Rejoin lines the AI split mid-expression with a wrong [NL]
            code = '\n'.join(_join_continuation_lines(code.split('\n')))
            if code.strip():
                flowables.extend(_render_code_lines(code, line_style, max_code_chars))
        else:
            # ── Plain-text segment ────────────────────────────────────────
            # Strip any stray [KOD], [/KOD], [NL], [IND] tags the AI
            # may have left outside a properly matched code block.
            stripped = _STRAY_TAG_RE.sub('', part).strip()
            if stripped:
                lead = ""
                if prefix and not prefix_used:
                    lead = prefix + " "
                    prefix_used = True
                flowables.append(Paragraph(lead + _xml_escape(stripped), text_style))

    # If every part was code (no plain text consumed the prefix), add number alone
    if prefix and not prefix_used:
        flowables.insert(0, Paragraph(prefix, text_style))

    return flowables


# ---------------------------------------------------------------------------
# Flowable builders
# ---------------------------------------------------------------------------

def _question_flowables(q: "GeneratedQuestion", styles: dict,
                        max_code_chars: int = 80) -> list:
    """Build all flowables for one question (stem + options). Caller wraps in KeepTogether."""
    elems = []

    prefix = f"<b>{q.index}.</b>"
    if '[KOD]' in (q.text or ''):
        elems.extend(_text_to_flowables(q.text, styles["question"], styles["code"],
                                        code_line_style=styles["code_line"],
                                        prefix=prefix, max_code_chars=max_code_chars))
    else:
        elems.append(Paragraph(f"{prefix} {_xml_escape(q.text)}", styles["question"]))

    if q.options:
        for i, opt in enumerate(q.options):
            label = chr(ord('a') + i)   # a, b, c, d, e, f, g, h, …
            opt_text = opt.strip().lstrip(
                "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ)."
            ).strip()
            elems.append(Paragraph(f"{label}) {_xml_escape(opt_text)}", styles["option"]))

    elems.append(Spacer(1, 3))
    return elems


def _explanation_flowables(q: "GeneratedQuestion", styles: dict,
                           max_code_chars: int = 80) -> list:
    """Build all flowables for one answer-key entry. Caller wraps in KeepTogether."""
    elems = []
    answer_line = f"<b>{q.index}.</b>"
    if q.correct_answer:
        is_multi = q.type == "multiple_select" or "," in q.correct_answer
        label = "Răspunsuri corecte" if is_multi else "Răspuns corect"
        answer_line += f"  {label}: <b>{q.correct_answer.upper()}</b>"
    elems.append(Paragraph(answer_line, styles["answer_label"]))

    # Explanation may also contain code blocks
    if '[KOD]' in (q.explanation or ''):
        elems.extend(_text_to_flowables(q.explanation, styles["explanation"], styles["code"],
                                        code_line_style=styles["code_line"],
                                        max_code_chars=max_code_chars))
    else:
        elems.append(Paragraph(_xml_escape(q.explanation), styles["explanation"]))

    return elems


# ---------------------------------------------------------------------------
# Single-column renderer
# ---------------------------------------------------------------------------

def _render_single(model: "GeneratedExamModel", title: str,
                   output_path: Path, styles: dict) -> None:
    doc = SimpleDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
    )
    story = []

    # Title block — no forced page break; questions follow immediately
    story.append(Paragraph(title, styles["title"]))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.black, spaceAfter=8))
    story.append(Paragraph("Întrebări", styles["section"]))

    # Questions — each kept together (no mid-question page breaks)
    for q in model.questions:
        story.append(KeepTogether(_question_flowables(q, styles, _CODE_MAX_CHARS_SINGLE)))

    # Answer key — new page, full width
    story.append(PageBreak())
    story.append(Paragraph("Barem de corectare și explicații", styles["section"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.grey, spaceAfter=8))
    for q in model.questions:
        story.append(KeepTogether(_explanation_flowables(q, styles, _CODE_MAX_CHARS_SINGLE)))

    doc.build(story)


# ---------------------------------------------------------------------------
# Two-column renderer
# ---------------------------------------------------------------------------

def _render_two_column(model: "GeneratedExamModel", title: str,
                       output_path: Path, styles: dict) -> None:
    doc = BaseDocTemplate(
        str(output_path), pagesize=A4,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN, bottomMargin=MARGIN,
    )

    col_h_p1 = CONTENT_H - TITLE_BLOCK_H - TITLE_COL_GAP

    # ── Page 1: title frame (full-width, top) + two column frames below ──────
    title_frame_p1 = Frame(
        MARGIN,
        MARGIN + col_h_p1 + TITLE_COL_GAP,   # y = just above the columns
        CONTENT_W,
        TITLE_BLOCK_H,
        id="title_p1",
    )
    left_frame_p1  = Frame(MARGIN,                    MARGIN, COL_W, col_h_p1, id="left_p1")
    right_frame_p1 = Frame(MARGIN + COL_W + COL_GAP,  MARGIN, COL_W, col_h_p1, id="right_p1")
    first_page_tpl = PageTemplate(
        id="FirstPage",
        frames=[title_frame_p1, left_frame_p1, right_frame_p1],
    )

    # ── Subsequent pages: two equal columns ───────────────────────────────────
    left_frame  = Frame(MARGIN,                   MARGIN, COL_W, CONTENT_H, id="left")
    right_frame = Frame(MARGIN + COL_W + COL_GAP, MARGIN, COL_W, CONTENT_H, id="right")
    two_col_tpl = PageTemplate(id="TwoColumn", frames=[left_frame, right_frame])

    # ── Answer-key page: full width ───────────────────────────────────────────
    full_frame = Frame(MARGIN, MARGIN, CONTENT_W, CONTENT_H, id="full")
    full_tpl   = PageTemplate(id="Full", frames=[full_frame])

    doc.addPageTemplates([first_page_tpl, two_col_tpl, full_tpl])

    story = []

    # Title block flows into title_frame_p1 (top of page 1)
    story.append(NextPageTemplate("TwoColumn"))   # overflow pages use two columns
    story.append(Paragraph(title, styles["title"]))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.black, spaceAfter=8))
    story.append(Paragraph("Întrebări", styles["section"]))
    story.append(FrameBreak())  # move to left_frame_p1 on the SAME page 1

    # Questions — each kept together (no mid-question column/page breaks)
    for q in model.questions:
        story.append(KeepTogether(_question_flowables(q, styles, _CODE_MAX_CHARS_TWO_COL)))

    # Answer key — new full-width page
    story.append(NextPageTemplate("Full"))
    story.append(PageBreak())
    story.append(Paragraph("Barem de corectare și explicații", styles["section"]))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.grey, spaceAfter=8))
    for q in model.questions:
        story.append(KeepTogether(_explanation_flowables(q, styles, _CODE_MAX_CHARS_SINGLE)))

    doc.build(story)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def render_exam_pdf(
    model: "GeneratedExamModel",
    structure: "ExamStructure",
    output_path: Path,
    exam_title: str = "Exam",
) -> None:
    """
    Render `model` as a PDF at `output_path`.
    Layout (single/two-column) is taken from `structure.layout`.
    """
    styles = _build_styles()
    # Extract the short batch id (last segment of model_id, e.g. "5bebcb75")
    batch = model.model_id.split("-")[-1]
    title = f"Model nr. {model.model_number}  ·  lot {batch}"

    if structure.layout == "two_column":
        _render_two_column(model, title, output_path, styles)
    else:
        _render_single(model, title, output_path, styles)
