"""Engagement steps without LLM/DB: sources, context hand-over, order of the synthesis."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

from apps.consulting_api.api.schemas import SourceReference
from apps.consulting_api.services.engagement_service import (
    EngagementService,
    as_context,
    with_sources,
)
from apps.consulting_api.services.eval_checks import check_must_share, check_raci
from apps.consulting_api.services.raci import raci_problems, repair_raci
from apps.consulting_api.services.skills import DRAFT_DISCLAIMER


def _source(uri: str) -> SourceReference:
    return SourceReference(chunk_id="1", source_uri=uri, score=0.5, excerpt="x")


SOURCES = [
    _source("framework://requirements_engineering/cpre_handbook_de"),
    _source("framework://business_analysis/iiba_babok_v3"),
]


def test_with_sources_lists_only_cited_documents_before_the_disclaimer():
    out = with_sources(f"Eindeutigkeit [2].\n\n{DRAFT_DISCLAIMER}", SOURCES, "de")
    assert "**Quellen:**\n- [2] iiba babok v3 (business analysis)" in out
    assert "cpre" not in out
    assert out.endswith(DRAFT_DISCLAIMER) and out.count(DRAFT_DISCLAIMER) == 1


def test_with_sources_removes_labels_without_a_source():
    out = with_sources("Known [1], unknown [7]. A [link](https://example.com).", SOURCES, "en")
    assert "[7]" not in out and "unknown." in out
    assert "**Sources:**\n- [1] cpre handbook de" in out


def test_with_sources_leaves_uncited_text_alone():
    assert with_sources("No labels.", SOURCES, "en") == "No labels."


def test_as_context_is_free_of_labels_sources_and_disclaimer():
    artifact = with_sources(f"Klar [1], [2]: ja.\n\n{DRAFT_DISCLAIMER}", SOURCES, "de")
    assert as_context(artifact) == "Klar: ja."
    assert as_context(None) == ""


def test_conclude_computes_the_figures_first_and_hands_them_on(monkeypatch):
    engagement = SimpleNamespace(
        initial_input="6'000 Belege", initial_analysis="Analyse [3]", refined_analysis=None,
        turns=[{"answers": "2 Minuten pro Beleg"}], extras={"roadmap": "R"},
    )
    calls: dict[str, dict] = {}

    async def fake_run(self, skill, inputs, *, top_k=6):
        calls[skill] = inputs
        return f"OUT {skill}"

    async def fake_get(*_):
        return engagement

    async def fake_flush():
        return None

    monkeypatch.setattr(EngagementService, "_run", fake_run)
    monkeypatch.setattr(EngagementService, "_run_isolated", fake_run)
    service = EngagementService(SimpleNamespace(get=fake_get, flush=fake_flush), None)
    asyncio.run(service.conclude(uuid4()))

    assert next(iter(calls)) == "consulting.quantify-business-case"
    assert "Analyse" not in calls["consulting.quantify-business-case"]["context"]
    for skill, field in (
        ("consulting.structure-requirements", "requirements"),
        ("consulting.consultant-assessment", "context"),
    ):
        assert "OUT consulting.quantify-business-case" in calls[skill][field]
        assert "[3]" not in calls[skill][field]
    assert engagement.extras == {"roadmap": "R", "business_case": "OUT consulting.quantify-business-case"}
    assert engagement.status == "concluded"


RACI = """| Wer | Messen | Entscheiden |
|---|:-:|:-:|
| Geschäftsleitung | I | {decide} |
| Team — **Vorschlag** | A/R | C |
"""


def test_check_raci_finds_activities_nobody_does():
    assert check_raci(RACI.format(decide="A/R")).passed
    result = check_raci(RACI.format(decide="A"))
    assert not result.passed and "Entscheiden: 0 R, 1 A" in result.detail
    assert not check_raci("| a | b |\n|---|---|\n| x | text |\n").passed


def test_check_must_share():
    assert check_must_share("- Priorität: Must\n- **Priorität:** Should").passed
    assert not check_must_share("- Priorität: Must\n- Priority: Must\n- Priority: Could").passed


def test_repair_raci_leaves_one_accountable_and_someone_who_does_it():
    broken = (
        "Text\n\n| Wer | Prüfen | Kosten | Entscheiden | Offen |\n|:---|:-:|:-:|:-:|:-:|\n"
        "| Geschäftsleitung | A | A | A | C |\n| **Team** | A/R | A | I | R |\n\n"
        "| Einfluss | Stufe |\n|---|---|\n| Team | hoch |\n"
    )
    fixed = repair_raci(broken)
    assert "| Geschäftsleitung | A | A/R | A/R | C |" in fixed
    assert "| **Team** | R | C | I | R |" in fixed
    assert fixed.startswith("Text\n\n| Wer |") and fixed.endswith("| Team | hoch |\n")
    # Nobody accountable: reported, not invented
    assert raci_problems(fixed) == ["Offen: 1 R, 0 A"]


def test_repair_raci_leaves_correct_and_other_tables_alone():
    for text in (RACI.format(decide="A/R"), "| a | b |\n|---|---|\n| x | text |\n", "no table"):
        assert repair_raci(text) == text
