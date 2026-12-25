"""structure_artifact without LLM/DB: what is searched, output language, cut-off answers."""

import asyncio
from types import SimpleNamespace

import pytest
from apps.consulting_api.api.schemas import StructureRequest
from apps.consulting_api.services import consulting_service
from apps.consulting_api.services.consulting_service import ConsultingService
from apps.consulting_api.services.eval_checks import check_method_sources
from apps.consulting_api.services.language import detect_language
from apps.consulting_api.services.skills import DRAFT_DISCLAIMER, get_skill

SKILL = "consulting.identify-risks"
GERMAN = "Rechnungen werden manuell erfasst, Fehler passieren oft"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Was ist BPMN?", "de"),
        ("Welche Stakeholder fehlen?", "de"),
        (GERMAN, "de"),
        ("Unser CRM ist veraltet. Kunden warten lange, Mitarbeitende tippen Daten doppelt.", "de"),
        ("Automatisierung Belegerfassung Treuhand", "de"),
        ("What is BPMN?", "en"),
        ("The approach by Müller is described in the handbook and used for process analysis.", "en"),
        ("Our invoices are typed by hand and errors happen often.", "en"),
        ("BPMN gateways", "en"),
    ],
)
def test_detect_language(text: str, expected: str):
    assert detect_language(text) == expected


def _run(monkeypatch, answers: list[str], output_tokens: int = 10):
    """Run one skill; returns the response, the embedded search texts and the LLM calls."""
    searched, calls = [], []

    class FakeProvider:
        async def complete(self, messages, *, system_prompt):
            calls.append(list(messages))
            return SimpleNamespace(
                content=answers[len(calls) - 1], model="m", input_tokens=5, output_tokens=output_tokens
            )

    class FakeEmbedder:
        def __init__(self, _):
            pass

        async def embed_query(self, text):
            searched.append(text)
            return SimpleNamespace(vector=[0.0])

    class FakeStore:
        def __init__(self, _):
            pass

        async def search(self, *_, **__):
            return [
                SimpleNamespace(
                    chunk_id=1, source_uri="framework://a/b", score=0.6, content="Risks are assessed.", metadata={}
                )
            ]

    monkeypatch.setattr(consulting_service, "get_llm_provider", FakeProvider)
    monkeypatch.setattr(consulting_service, "Embedder", FakeEmbedder)
    monkeypatch.setattr(consulting_service, "VectorStore", FakeStore)
    request = StructureRequest(skill=SKILL, inputs={"context": GERMAN})
    return asyncio.run(ConsultingService(None).structure_artifact(request)), searched, calls


def test_search_asks_for_the_method_not_for_the_client_text(monkeypatch):
    response, searched, calls = _run(monkeypatch, ["Das Risiko ist hoch und wird geprüft."])
    assert searched == [get_skill(SKILL).method_question["de"]]
    assert "Rechnungen" not in searched[0]
    assert "entire response in German" in calls[0][0].content and GERMAN in calls[0][0].content
    assert len(response.sources) == 1 and len(calls) == 1


def test_wrong_output_language_is_corrected_once(monkeypatch):
    response, _, calls = _run(monkeypatch, ["The risk is high.", "Das Risiko ist hoch."])
    assert response.artifact.startswith("Das Risiko") and len(calls) == 2
    assert (response.input_tokens, response.output_tokens) == (10, 20)

    _, _, calls = _run(monkeypatch, ["The risk is high.", "The risk is still high."])
    assert len(calls) == 2


def test_cut_off_answer_is_marked(monkeypatch):
    limit = consulting_service.settings.llm_max_tokens
    response, _, _ = _run(monkeypatch, ["Das Risiko ist hoch und"], output_tokens=limit)
    assert "unvollständig" in response.artifact and response.artifact.endswith(DRAFT_DISCLAIMER)


def test_report_without_citations_fails_the_source_check():
    assert not check_method_sources("Kein Verweis.").passed
    assert not check_method_sources("- [1] bpmn (x)\n- [2] bpmn (x)").passed
    assert check_method_sources("- [1] bpmn (x)\n- [2] babok (y)").passed
