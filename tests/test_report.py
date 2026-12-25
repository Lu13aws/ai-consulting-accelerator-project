"""Unit test for the engagement report composer (pure, no DB)."""

from io import BytesIO
from types import SimpleNamespace

from apps.consulting_api.services.engagement_service import build_report
from apps.consulting_api.services.report_render import (
    parse_blocks,
    parse_inline,
    render_docx,
    render_pdf,
)
from apps.consulting_api.services.skills import DRAFT_DISCLAIMER
from docx import Document


def _engagement(**overrides):
    base = {
        "title": "Onboarding too slow",
        "status": "concluded",
        "language": "en",
        "initial_input": "New hires take months to ramp up.",
        "initial_analysis": "## Problem Statement\nSlow onboarding.",
        "hypotheses": "### H1\nNo structured process.",
        "open_questions": "How many hires?",
        "answers": None,
        "refined_analysis": None,
        "requirements": "## Classification\n- Goal: faster onboarding",
        "assessment": "## Assessment\nBottleneck is process.",
        "extras": {"roadmap": "## Roadmap\nNow / Next / Later"},
        "turns": [
            {"answers": "50/year", "findings": "Refined: process gap", "open_questions": "Budget?"},
        ],
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_report_includes_all_sections():
    md = build_report(_engagement())
    assert md.startswith("# Onboarding too slow")
    assert "human review" in md  # draft disclaimer
    for heading in (
        "## Situation",
        "## Initial Analysis",
        "## Hypotheses",
        "## Round 1 — Questions",
        "## Round 1 — Answers",
        "## Round 1 — Updated Findings",
        "## Requirements",
        "## Consultant's Assessment",
        "## Roadmap",
    ):
        assert heading in md


def test_report_skips_empty_sections_and_legacy_fallback():
    # No turns + legacy refined_analysis present → legacy sections appear, no Round headings.
    md = build_report(
        _engagement(turns=[], answers="legacy answer", refined_analysis="legacy refined", extras={})
    )
    assert "## Round 1" not in md
    assert "## Refined Analysis" in md
    assert "## Roadmap" not in md  # extras empty → skipped


def test_report_pairs_questions_with_their_answers():
    md = build_report(_engagement())
    assert md.index("How many hires?") < md.index("50/year")
    # Budget? was asked after round 1 and never answered
    assert "## Open Questions (not answered yet)\n\nBudget?" in md


def test_german_report_has_german_headings_and_one_draft_notice():
    md = build_report(_engagement(language="de", assessment=f"## Fazit\nText\n\n{DRAFT_DISCLAIMER}",
                                  requirements="Text\n\n_Von KI erstellter Entwurf — menschliche Prüfung nötig._"))
    assert "## Ausgangslage" in md and "## Situation" not in md
    assert "KI-generierter Entwurf" in md
    assert DRAFT_DISCLAIMER not in md
    assert "Von KI erstellter" not in md


def test_render_docx_produces_a_word_file():
    data = render_docx(build_report(_engagement()))
    assert data[:2] == b"PK"  # .docx is a zip archive
    assert len(data) > 1000


def test_render_pdf_produces_a_pdf_file():
    # Includes German umlauts + an em-dash to exercise Latin-1 sanitisation.
    data = render_pdf("# Über — Onboarding\n\n## Ziele\n\n- **Schnell** ramping\n")
    assert data[:4] == b"%PDF"
    assert len(data) > 500


def test_render_pdf_handles_unbreakable_long_token():
    # A token wider than the page must not crash (wrapmode CHAR breaks it).
    data = render_pdf("## Link\n\n" + "x" * 400 + "\n")
    assert data[:4] == b"%PDF"


TABLE = """## Zahlen

| Zahl | Wert | Grundlage |
|---|---:|:-:|
| **Belege** pro Monat | 6'000 | *geschätzt* |
| Kosten ≥ 12 Monate | CHF 42'400 | a \\| b |

1. Erstens
- Punkt
  - Unterpunkt
    - Tiefer
      - Noch tiefer
"""


def test_parser_reads_tables_and_nested_lists():
    heading, table, *items = parse_blocks(TABLE)
    assert heading.kind == "heading" and table.kind == "table"
    assert table.aligns == ["left", "right", "center"]
    assert table.rows[2] == ["Kosten ≥ 12 Monate", "CHF 42'400", "a | b"]
    assert [(i.level, i.marker) for i in items] == [(0, "1."), (0, ""), (1, ""), (2, ""), (3, "")]


def test_inline_markup_leaves_names_and_numbers_alone():
    text = "**Wert:** `skill://a_b/c_d` 2 * 3 * 4, *kursiv*, _auch_"
    runs = parse_inline(text)
    assert "".join(r[0] for r in runs) == "Wert: skill://a_b/c_d 2 * 3 * 4, kursiv, auch"
    assert runs[0] == ("Wert:", True, False) and ("kursiv", False, True) in runs


def test_docx_tables_are_real_tables():
    doc = Document(BytesIO(render_docx(TABLE)))
    (table,) = doc.tables
    assert table.cell(1, 0).text == "Belege pro Monat"
    assert table.cell(2, 1).text == "CHF 42'400"
    assert not any("|" in p.text or "**" in p.text for p in doc.paragraphs)


def test_pdf_survives_awkward_tables():
    wide = "| " + " | ".join(["Datenschutzverantwortliche"] * 9) + " |"
    rows = "\n".join([wide, "|" + "---|" * 9, wide, "| zu kurz |", "| " + "lang " * 400 + "|"])
    text = f"{TABLE}\n{rows}\n\n| a |\n|---|\n| {'x' * 300} -- __y__ ~~z~~ [l](https://e.com) |"
    assert render_pdf(text).startswith(b"%PDF")
    assert render_docx(text)[:2] == b"PK"


def test_section_headings_stay_above_artifact_headings():
    md = build_report(_engagement(extras={"roadmap": "# Roadmap\n\n## Now\n- x"}))
    assert "## Roadmap\n\n### Now" in md
