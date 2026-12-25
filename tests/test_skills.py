"""Unit tests for the structuring skills registry (no DB / no LLM)."""

import pytest
from apps.consulting_api.services.language import detect_language
from apps.consulting_api.services.skills import (
    DRAFT_DISCLAIMER,
    SKILLS,
    StructuringSkill,
    get_skill,
)

EXPECTED_SKILLS = {
    "consulting.match-tickets",
    "consulting.structure-business-problem",
    "consulting.structure-requirements",
    "consulting.analyze-stakeholders",
    "consulting.structure-roadmap",
    "consulting.identify-risks",
    "consulting.detect-assumptions",
    "consulting.open-questions",
    "consulting.generate-hypotheses",
    "consulting.interview-guide",
    "consulting.refine-analysis",
    "consulting.quantify-business-case",
    "consulting.consultant-assessment",
    "consulting.match-patterns",
    "consulting.relevant-knowledge",
    "compliance.assess-maturity",
    "consulting.assess-ai-readiness",
    "consulting.articulate-value",
    "consulting.assess-ai-governance",
    "consulting.change-impact",
    "consulting.structure-backlog",
}

VALID_LAYERS = {"discovery", "analysis", "delivery"}
VALID_NAMESPACES = {"consulting", "compliance"}


def test_all_expected_skills_registered():
    assert set(SKILLS) == EXPECTED_SKILLS


def test_get_skill_returns_registered_skill():
    skill = get_skill("consulting.structure-business-problem")
    assert isinstance(skill, StructuringSkill)
    assert skill.name == "consulting.structure-business-problem"


def test_get_skill_unknown_raises_valueerror_listing_available():
    with pytest.raises(ValueError) as exc:
        get_skill("consulting.does-not-exist")
    # The error lists the available skills so the API surface is discoverable
    assert "consulting.structure-business-problem" in str(exc.value)


@pytest.mark.parametrize("skill", SKILLS.values(), ids=lambda s: s.name)
def test_skill_contract_is_well_formed(skill: StructuringSkill):
    assert skill.name.split(".")[0] in VALID_NAMESPACES, "skill name must use a known namespace"
    assert "." in skill.name, "skill name must be namespaced (namespace.skill)"
    assert skill.version  # non-empty, e.g. "1.0"
    assert skill.description
    assert skill.required_fields, "every skill must declare at least one required field"
    assert skill.system_prompt.strip()
    assert skill.method_question.keys() == {"de", "en"}
    assert all(detect_language(q) == lang for lang, q in skill.method_question.items())
    assert skill.layer in VALID_LAYERS


@pytest.mark.parametrize("skill", SKILLS.values(), ids=lambda s: s.name)
def test_system_prompt_enforces_language_and_disclaimer(skill: StructuringSkill):
    prompt = skill.system_prompt.lower()
    # Language fidelity is a hard requirement (CLAUDE.md principle #6)
    assert "language" in prompt
    # The prompt instructs the model to emit the draft disclaimer. The backlog is JSON: the app adds it.
    assert "disclaimer" in prompt or skill.name in ("consulting.structure-backlog", "consulting.match-tickets")


def test_draft_disclaimer_marks_output_as_review_draft():
    assert "draft" in DRAFT_DISCLAIMER.lower()
    assert "human review" in DRAFT_DISCLAIMER.lower()


def test_owns_disclaimer_flag():
    # skills whose prompt ends with a tailored disclaimer are flagged (service skips the shared one)
    for name in (
        "compliance.assess-maturity",
        "consulting.assess-ai-readiness",
        "consulting.articulate-value",
        "consulting.assess-ai-governance",
    ):
        assert get_skill(name).owns_disclaimer, name
    # classic skills rely on the shared DRAFT_DISCLAIMER appended by the service
    assert not get_skill("consulting.structure-business-problem").owns_disclaimer
