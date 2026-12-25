"""Render an engagement's Markdown report to Word (.docx) or PDF.

Both renderers are pure-Python (python-docx, fpdf2) — no system dependencies, so they
run on AWS Lambda. They share one small parser for the Markdown these skills emit:
headings, nested lists, tables, quotes, **bold**, *italic*, `code` and links.
"""

import re
from dataclasses import dataclass, field
from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

# ── Markdown → blocks ─────────────────────────────────────────────────────────


@dataclass
class Block:
    kind: str  # heading | item | table | text
    text: str = ""
    level: int = 0  # heading level 1–6, or nesting depth of a list item (0 = top)
    marker: str = ""  # list items: "" for a bullet, "1." for a numbered item
    rows: list[list[str]] = field(default_factory=list)  # tables: the first row is the header
    aligns: list[str] = field(default_factory=list)  # tables: "left" | "center" | "right"


_HEADING = re.compile(r"\s*(#{1,6})\s+(.*?)\s*#*$")
_ITEM = re.compile(r"(\s*)(?:[-*+]|(\d+[.)]))\s+(.*)")
_RULE = re.compile(r"\s*([-*_])(\s*\1){2,}\s*$")
_SEPARATOR = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")


def _cells(line: str) -> list[str]:
    s = line.strip().removeprefix("|")
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells = re.split(r"(?<!\\)\|", s)
    return [re.sub(r"<br\s*/?>", "\n", c.replace("\\|", "|")).strip() for c in cells]


def _align(cell: str) -> str:
    if cell.startswith(":") and cell.endswith(":"):
        return "center"
    return "right" if cell.endswith(":") else "left"


def parse_blocks(markdown: str) -> list[Block]:
    blocks: list[Block] = []
    indents: list[int] = []  # indentation of the open list levels
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].rstrip().expandtabs(4)
        i += 1
        if not line.strip() or _RULE.match(line):
            continue

        if "|" in line and i < len(lines) and "|" in lines[i] and _SEPARATOR.match(lines[i]):
            header = _cells(line)
            width = len(header)
            aligns = [_align(c) for c in _cells(lines[i])]
            rows = [header]
            i += 1
            while i < len(lines) and "|" in lines[i]:
                rows.append((_cells(lines[i]) + [""] * width)[:width])
                i += 1
            blocks.append(
                Block("table", rows=rows, aligns=(aligns + ["left"] * width)[:width])
            )
            indents = []
            continue

        if heading := _HEADING.match(line):
            blocks.append(Block("heading", heading[2], level=len(heading[1])))
            indents = []
            continue

        if item := _ITEM.match(line):
            indent = len(item[1])
            while indents and indents[-1] >= indent:
                indents.pop()
            blocks.append(Block("item", item[3], level=len(indents), marker=item[2] or ""))
            indents.append(indent)
            continue

        if not line.startswith(" "):
            indents = []
        blocks.append(Block("text", re.sub(r"^\s*(>\s?)*", "", line)))
    return blocks


_INLINE = re.compile(
    r"\*\*(?P<bold>.+?)\*\*"
    r"|`(?P<code>[^`]+)`"
    r"|(?<![\w*])\*(?P<star>[^\s*](?:[^*]*[^\s*])?)\*(?![\w*])"
    r"|(?<!\w)_(?P<under>[^\s_](?:.*?[^\s_])?)_(?!\w)"
    r"|\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)"
)


def parse_inline(text: str, bold: bool = False, italic: bool = False) -> list[tuple[str, bool, bool]]:
    """Split text into (text, bold, italic) runs without the Markdown markers."""
    runs: list[tuple[str, bool, bool]] = []
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos : m.start()], bold, italic))
        if m["bold"]:
            runs += parse_inline(m["bold"], True, italic)
        elif m["code"]:
            runs.append((m["code"], bold, italic))
        elif m["label"]:
            runs.append((f"{m['label']} ({m['url']})", bold, italic))
        else:
            runs += parse_inline(m["star"] or m["under"], bold, True)
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], bold, italic))
    return runs


def _plain(text: str) -> str:
    return "".join(run for run, _, _ in parse_inline(text))


def column_layout(rows: list[list[str]], line_chars: int) -> tuple[list[float], float]:
    """Share of the page width per column (its longest word, the rest by text length) and the
    factor by which the font must shrink so that no word is cut."""
    columns = [[_plain(c) for c in column] for column in zip(*rows, strict=True)]
    # +3: cell padding, and bold headers are wider
    words = [max(len(w) for c in col for w in (c.split() or [""])) + 3 for col in columns]
    texts = [min(max(len(c) for c in col) + 3, 60) for col in columns]
    spare = max(line_chars - sum(words), 0)
    wanted = [max(t - w, 0) for t, w in zip(texts, words, strict=True)]
    total = sum(wanted) or 1
    widths = [w + spare * want / total for w, want in zip(words, wanted, strict=True)]
    scale = max(min(line_chars / sum(words), 1.0), 0.7)
    return [w / sum(widths) for w in widths], scale


# ── Word (.docx) ──────────────────────────────────────────────────────────────

_DOCX_ALIGN = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
}


def _add_runs(paragraph, text: str, bold: bool = False, size: Pt | None = None) -> None:
    for part, is_bold, is_italic in parse_inline(text, bold=bold):
        run = paragraph.add_run(part)
        run.bold = is_bold or None
        run.italic = is_italic or None
        run.font.size = size


def _add_docx_table(doc, block: Block) -> None:
    section = doc.sections[0]
    page_width = section.page_width - section.left_margin - section.right_margin
    table = doc.add_table(rows=len(block.rows), cols=len(block.rows[0]), style="Table Grid")
    table.autofit = False
    shares, scale = column_layout(block.rows, line_chars=88)
    size = Pt(round(9 * scale * 2) / 2)  # Word knows half points only
    for column, share in zip(table.columns, shares, strict=True):
        column.width = int(page_width * share)
        for cell in column.cells:
            cell.width = column.width

    for r, (row, texts) in enumerate(zip(table.rows, block.rows, strict=True)):
        properties = row._tr.get_or_add_trPr()
        properties.append(OxmlElement("w:cantSplit"))  # keep a row on one page
        if r == 0:
            properties.append(OxmlElement("w:tblHeader"))  # repeat the header on every page
        for cell, text, align in zip(row.cells, texts, block.aligns, strict=True):
            paragraph = cell.paragraphs[0]
            paragraph.alignment = _DOCX_ALIGN[align]
            paragraph.paragraph_format.space_after = Pt(0)
            _add_runs(paragraph, text, bold=r == 0, size=size)
            if r == 0:
                shading = OxmlElement("w:shd")
                shading.set(qn("w:val"), "clear")
                shading.set(qn("w:fill"), "E8ECF2")
                cell._tc.get_or_add_tcPr().append(shading)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def render_docx(markdown: str) -> bytes:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(20)
    for block in parse_blocks(markdown):
        if block.kind == "heading":
            # md '#' is the document title → Word heading level 0; deeper levels shift down.
            doc.add_heading(_plain(block.text), level=min(block.level - 1, 4))
        elif block.kind == "table":
            _add_docx_table(doc, block)
        elif block.kind == "item" and not block.marker:
            style = "List Bullet" if block.level == 0 else f"List Bullet {min(block.level + 1, 3)}"
            paragraph = doc.add_paragraph(style=style)
            if block.level > 2:  # Word has three bullet styles
                paragraph.paragraph_format.left_indent = Mm(6.35 * (block.level + 1))
            _add_runs(paragraph, block.text)
        elif block.kind == "item":
            # The number stays text: Word would continue counting across separate lists.
            paragraph = doc.add_paragraph()
            paragraph.paragraph_format.left_indent = Mm(6.35 * (block.level + 1))
            paragraph.paragraph_format.first_line_indent = Mm(-6.35)
            _add_runs(paragraph, f"{block.marker}\t{block.text}")
        else:
            _add_runs(doc.add_paragraph(), block.text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ── PDF ─────────────────────────────────────────────────────────────────────

_UNICODE_REPLACEMENTS = {
    "—": "-", "–": "-", "‑": "-", "−": "-", "‘": "'", "’": "'", "‚": ",",
    "“": '"', "”": '"', "„": '"', "•": "-", "…": "...",
    "→": "->", "≥": ">=", "≤": "<=", "≈": "~", "€": "EUR",
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": "", "\u00ad": "",
}  # fmt: skip
_BODY_SIZE = 10.5
_TABLE_SIZE = 8.5
_MAX_CELL_CHARS = 700  # fpdf2 cannot split a row across pages


def _latin1(text: str) -> str:
    """fpdf2 core fonts are Latin-1 only — map common punctuation, drop the rest safely."""
    for src, dst in _UNICODE_REPLACEMENTS.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", "replace").decode("latin-1")


def _wrap_tokens(text: str, limit: int = 70) -> str:
    """Insert break points into over-long tokens so fpdf2's WORD wrapping can fit them
    (avoids both the 'no horizontal space' crash and the wrapmode=CHAR loop in fpdf2)."""
    return re.sub(rf"(\S{{{limit}}})(?=\S)", r"\1 ", text)


def _pdf_markup(text: str) -> str:
    """Inline Markdown in fpdf2's own dialect: **bold**, __italic__, everything else escaped."""
    out = ""
    for run, bold, italic in parse_inline(text):
        run = re.sub(r"(\*\*|__|--|~~)", r"\\\1", _wrap_tokens(_latin1(run)))
        run = run.replace("](", "] (")
        if italic:
            run = f"__{run}__"
        out += f"**{run}**" if bold else run
    return out


def _add_pdf_table(pdf: FPDF, block: Block) -> None:
    shares, scale = column_layout(block.rows, line_chars=100)
    pdf.set_font("Helvetica", size=_TABLE_SIZE * scale)
    pdf.set_draw_color(170)
    with pdf.table(
        col_widths=[round(share * 1000) for share in shares],
        text_align=[align.upper() for align in block.aligns],
        headings_style=FontFace(emphasis="BOLD", fill_color=(232, 236, 242)),
        line_height=_TABLE_SIZE * 0.5,
        padding=1.2,
        markdown=True,
    ) as table:
        for r, texts in enumerate(block.rows):
            row = table.row()
            for text in texts:
                row.cell(_wrap_tokens(_latin1(_plain(text))) if r == 0 else _pdf_markup(text))
    pdf.ln(3)


def render_pdf(markdown: str) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    def paragraph(text: str, height: float, gap: float = 1.5) -> None:
        # new_x=LMARGIN resets the cursor to the left margin; without it a full-width
        # (w=0) cell leaves x at the right edge, so the next w=0 cell gets zero width.
        pdf.multi_cell(
            0, height, text, align="L", markdown=True, new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )
        pdf.ln(gap)

    blocks = parse_blocks(markdown)
    for i, block in enumerate(blocks):
        if block.kind == "heading":
            size = {1: 18, 2: 15, 3: 12.5}.get(block.level, _BODY_SIZE)
            pdf.ln(3 if block.level < 3 else 1.5)
            # No heading alone at the end of a page; a table needs room for its first rows.
            table_next = any(b.kind == "table" for b in blocks[i + 1 : i + 4])
            if pdf.will_page_break(size * 0.5 + (45 if table_next else 18)):
                pdf.add_page()
            pdf.set_font("Helvetica", "B", size)
            pdf.multi_cell(
                0, size * 0.5, _wrap_tokens(_latin1(_plain(block.text)), 40),
                align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT,
            )  # fmt: skip
            pdf.ln(1.5)
            continue

        if block.kind == "table":
            if all(len(c) <= _MAX_CELL_CHARS for row in block.rows for c in row):
                _add_pdf_table(pdf, block)
                continue
            block = Block("text", "\n".join(" - ".join(row) for row in block.rows))

        pdf.set_font("Helvetica", size=_BODY_SIZE)
        if block.kind == "item":
            pdf.set_x(pdf.l_margin + 2 + 5 * min(block.level, 5))
            pdf.cell(6 if block.marker else 4, 5, _latin1(block.marker) or "\x95")  # bullet in the PDF core font encoding
            paragraph(_pdf_markup(block.text), 5, gap=0.8)
        else:
            paragraph(_pdf_markup(block.text), 5)
    return bytes(pdf.output())
