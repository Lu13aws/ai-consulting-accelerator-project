"""
Engagement orchestration (Phase 2 — Interview/Discovery Mode).

A light, stateful multi-round flow over the existing single-shot skills:

  Round 1 (create):  initial input → Initial Analysis + Hypotheses + Open Questions
  Round 2+ (answer): + the user's answers → Refined Analysis + the next Open Questions
  Conclude:          Business Case → Requirements + Consultant's Assessment

Persistence uses the dedicated engagement session (confidential DB); the skill calls
reuse ConsultingService against the RAG/vector session.
"""

import asyncio
import re
from uuid import UUID

from aiplatform.storage.database import get_async_session
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.consulting_api.api.schemas import SourceReference, StructureRequest
from apps.consulting_api.services.consulting_service import ConsultingService
from apps.consulting_api.services.language import detect_language
from apps.consulting_api.services.patterns import load_pattern_catalog
from apps.consulting_api.services.skills import DRAFT_DISCLAIMER
from apps.consulting_api.storage.engagement_models import Engagement


def _title(text: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else "Engagement"
    return (first[:97] + "…") if len(first) > 98 else first


_CITATION = re.compile(r"[ \t]?\[(\d+)\](?!\()")
_CITATION_GROUP = re.compile(r"[ \t]?\[\d+\](?!\()(?:, ?\[\d+\](?!\())*")
_SOURCES_LABEL = {"de": "Quellen", "en": "Sources"}
_SOURCES_BLOCK = re.compile(r"\n+\*\*(?:Quellen|Sources):\*\*\n(?:- \[\d+\] .*(?:\n|$))+")


def _source_name(source_uri: str) -> str:
    """framework://requirements_engineering/cpre_handbook_de → cpre handbook de (requirements engineering)"""
    category, _, name = source_uri.split("://", 1)[-1].partition("/")
    if not name:
        return source_uri
    return f"{name.replace('_', ' ')} ({category.replace('_', ' ')})"


def with_sources(artifact: str, sources: list[SourceReference], lang: str) -> str:
    """List the documents behind the [n] labels an artifact uses, above its disclaimer.
    Labels without a retrieved source are removed: they cannot be checked."""
    artifact = _CITATION.sub(
        lambda m: m.group(0) if 1 <= int(m.group(1)) <= len(sources) else "", artifact
    )
    cited = sorted({int(n) for n in _CITATION.findall(artifact)})
    if not cited:
        return artifact
    body = artifact.replace(DRAFT_DISCLAIMER, "").rstrip()
    lines = "\n".join(f"- [{n}] {_source_name(sources[n - 1].source_uri)}" for n in cited)
    result = f"{body}\n\n**{_SOURCES_LABEL[lang]}:**\n{lines}"
    return f"{result}\n\n{DRAFT_DISCLAIMER}" if DRAFT_DISCLAIMER in artifact else result


# Models often translate the disclaimer they are asked to copy: one italic line about AI and draft.
_DISCLAIMER_LINE = re.compile(
    r"^_[^_\n]*\b(?:KI|AI)\b[^_\n]*(?:Entwurf|draft)[^_\n]*_[ \t]*$", re.MULTILINE | re.IGNORECASE
)


def without_disclaimer(text: str) -> str:
    return _DISCLAIMER_LINE.sub("", text.replace(DRAFT_DISCLAIMER, ""))


def as_context(artifact: str | None) -> str:
    """An artifact as input for the next step. Its [n] labels and source list are dropped, because
    the next step numbers its own sources; the disclaimer is dropped as noise."""
    text = without_disclaimer(_SOURCES_BLOCK.sub("\n", artifact or ""))
    return _CITATION_GROUP.sub("", text).strip()


_REPORT_TEXT = {
    "en": {
        "intro": "AI Consulting Accelerator — engagement report. AI-generated draft for human "
        "review; validate before use. A starting point, not a final deliverable.",
        "status": "Status",
        "situation": "Situation",
        "analysis": "Initial Analysis",
        "hypotheses": "Hypotheses",
        "round": "Round",
        "questions": "Questions",
        "answers": "Answers",
        "findings": "Updated Findings",
        "refined": "Refined Analysis",
        "open": "Open Questions (not answered yet)",
        "business_case": "Business Case",
        "requirements": "Requirements",
        "assessment": "Consultant's Assessment",
        "patterns": "Pattern Fit (to validate)",
        "knowledge": "Relevant Existing Knowledge (references)",
        "roadmap": "Roadmap",
        "stakeholders": "Stakeholder Analysis",
    },
    "de": {
        "intro": "AI Consulting Accelerator — Bericht zum Engagement. KI-generierter Entwurf, vor "
        "der Verwendung durch eine Fachperson zu prüfen. Ein Ausgangspunkt, kein fertiges Ergebnis.",
        "status": "Status",
        "in_discovery": "in Abklärung",
        "concluded": "abgeschlossen",
        "situation": "Ausgangslage",
        "analysis": "Erste Analyse",
        "hypotheses": "Hypothesen",
        "round": "Runde",
        "questions": "Fragen",
        "answers": "Antworten",
        "findings": "Aktualisierte Erkenntnisse",
        "refined": "Verfeinerte Analyse",
        "open": "Offene Fragen (noch nicht beantwortet)",
        "business_case": "Wirtschaftlichkeit",
        "requirements": "Anforderungen",
        "assessment": "Einschätzung",
        "patterns": "Ähnliche Projektmuster (zu prüfen)",
        "knowledge": "Vorhandenes Wissen (Referenzen)",
        "roadmap": "Roadmap",
        "stakeholders": "Stakeholder-Analyse",
    },
}


_HEADING = re.compile(r"^(#{1,6})(?=\s)", re.MULTILINE)


def nested(body: str, title: str) -> str:
    """Put an artifact's own headings below its section heading; drop one that repeats it."""
    first, _, rest = body.partition("\n")
    if first.lstrip("# ").strip().lower() == title.lower():
        body = rest.strip()
    levels = [len(marks) for marks in _HEADING.findall(body)]
    if not levels:
        return body
    shift = max(3 - min(levels), 0)
    return _HEADING.sub(lambda m: "#" * min(len(m[1]) + shift, 6), body)


def build_report(engagement: Engagement) -> str:
    """Compose all of an engagement's artifacts into one Markdown report (pure)."""
    text = _REPORT_TEXT["de" if engagement.language == "de" else "en"]
    parts: list[str] = [
        f"# {engagement.title}",
        f"_{text['intro']}_",
        f"{text['status']}: {text.get(engagement.status, engagement.status)}",
    ]

    def section(title: str, body: str | None) -> None:
        # The draft notice stands once at the top instead of under every section.
        body = without_disclaimer(body or "").strip()
        if body:
            parts.append(f"## {title}\n\n{nested(body, title)}")

    section(text["situation"], engagement.initial_input)
    section(text["analysis"], engagement.initial_analysis)
    section(text["hypotheses"], engagement.hypotheses)

    # Each round answers the questions of the round before it (the first: the kickoff's).
    questions = engagement.open_questions
    for i, turn in enumerate(engagement.turns or [], start=1):
        prefix = f"{text['round']} {i} — "
        section(prefix + text["questions"], questions)
        section(prefix + text["answers"], turn.get("answers"))
        section(prefix + text["findings"], turn.get("findings"))
        questions = turn.get("open_questions")

    # Legacy (pre-turns) engagements kept answers/refined in columns
    if not (engagement.turns or []):
        section(text["answers"], engagement.answers)
        section(text["refined"], engagement.refined_analysis)

    extras = engagement.extras or {}
    section(text["business_case"], extras.get("business_case"))
    section(text["requirements"], engagement.requirements)
    section(text["assessment"], engagement.assessment)
    section(text["open"], questions)
    for tool in ("patterns", "knowledge", "roadmap", "stakeholders"):
        section(text[tool], extras.get(tool))

    return "\n\n".join(parts) + "\n"


async def run_skill(
    consulting: ConsultingService, skill: str, inputs: dict[str, str], top_k: int = 6
) -> str:
    """Run one skill and list the documents it cites below its text."""
    resp = await consulting.structure_artifact(
        StructureRequest(skill=skill, inputs=inputs, top_k=top_k)
    )
    # Steps without retrieval (top_k=0) cite the items passed in, not framework sources.
    if top_k == 0:
        return resp.artifact
    return with_sources(resp.artifact, resp.sources, detect_language("\n".join(inputs.values())))


async def run_skill_isolated(skill: str, inputs: dict[str, str], *, top_k: int = 6) -> str:
    """run_skill on its own DB session: one session cannot serve parallel steps."""
    async with get_async_session() as session:
        return await run_skill(ConsultingService(session), skill, inputs, top_k)


class EngagementService:
    def __init__(self, engagement_session: AsyncSession, rag_session: AsyncSession) -> None:
        self._eng = engagement_session
        self._consulting = ConsultingService(rag_session)

    async def _run(self, skill: str, inputs: dict[str, str], *, top_k: int = 6) -> str:
        return await run_skill(self._consulting, skill, inputs, top_k)

    async def _run_isolated(self, skill: str, inputs: dict[str, str], *, top_k: int = 6) -> str:
        return await run_skill_isolated(skill, inputs, top_k=top_k)

    async def create(self, initial_input: str) -> Engagement:
        """Round 1: kick off discovery (analysis + hypotheses + open questions)."""
        analysis = await self._run(
            "consulting.structure-business-problem", {"problem_description": initial_input}
        )
        hypotheses = await self._run(
            "consulting.generate-hypotheses", {"context": initial_input}
        )
        open_questions = await self._run(
            "consulting.open-questions", {"context": initial_input}
        )
        engagement = Engagement(
            title=_title(initial_input),
            status="in_discovery",
            language=detect_language(initial_input),
            initial_input=initial_input,
            initial_analysis=analysis,
            hypotheses=hypotheses,
            open_questions=open_questions,
            turns=[],
        )
        self._eng.add(engagement)
        await self._eng.flush()
        return engagement

    @staticmethod
    def _current_open_questions(engagement: Engagement) -> str:
        """The questions awaiting an answer: the last round's, or the kickoff's."""
        if engagement.turns:
            return engagement.turns[-1].get("open_questions") or ""
        return engagement.open_questions or ""

    @staticmethod
    def _all_answers(engagement: Engagement) -> str:
        return "\n\n".join(t.get("answers", "") for t in (engagement.turns or []) if t.get("answers"))

    async def answer(self, engagement_id: UUID, answers: str) -> Engagement:
        """One discovery round: refine (delta) and generate the NEXT, deeper questions."""
        engagement = await self._eng.get(Engagement, engagement_id)
        if engagement is None:
            raise ValueError(f"Engagement {engagement_id} not found.")

        prev_analysis = as_context(engagement.refined_analysis or engagement.initial_analysis)
        current_questions = as_context(self._current_open_questions(engagement))

        # Delta-aware refinement: show what THIS round's answers changed.
        findings = await self._run(
            "consulting.refine-analysis",
            {
                "initial_analysis": prev_analysis,
                "open_questions": current_questions,
                "answers": answers,
                "initial_input": engagement.initial_input,
            },
        )
        # Next, deeper questions — given the updated picture and what's already covered.
        next_questions = await self._run(
            "consulting.open-questions",
            {
                "context": (
                    f"{engagement.initial_input}\n\nCurrent findings:\n{as_context(findings)}\n\n"
                    f"Already covered by previous answers:\n{self._all_answers(engagement)}\n{answers}"
                )
            },
        )

        turn = {"answers": answers, "findings": findings, "open_questions": next_questions}
        engagement.turns = [*(engagement.turns or []), turn]
        engagement.refined_analysis = findings  # latest picture
        engagement.status = "in_discovery"
        await self._eng.flush()
        return engagement

    async def conclude(self, engagement_id: UUID) -> Engagement:
        """Synthesize the engagement: business case first, then classified requirements and the
        consultant assessment, which both quote its figures."""
        engagement = await self._eng.get(Engagement, engagement_id)
        if engagement is None:
            raise ValueError(f"Engagement {engagement_id} not found.")

        analysis = as_context(engagement.refined_analysis or engagement.initial_analysis)
        answers = self._all_answers(engagement)
        # Only the customer's own words: figures repeated in an analysis are not a second source.
        business_case = await self._run(
            "consulting.quantify-business-case",
            {"context": f"{engagement.initial_input}\n\n{answers}"},
            top_k=0,
        )
        context = (
            f"{engagement.initial_input}\n\nAnalysis:\n{analysis}\n\n"
            f"Discovery answers:\n{answers}\n\n{as_context(business_case)}"
        )
        # In parallel: API Gateway cuts a request off after 30 seconds.
        requirements, assessment = await asyncio.gather(
            self._run_isolated("consulting.structure-requirements", {"requirements": context}),
            self._run_isolated("consulting.consultant-assessment", {"context": context}),
        )

        engagement.extras = {**(engagement.extras or {}), "business_case": business_case}
        engagement.requirements = requirements
        engagement.assessment = assessment
        engagement.status = "concluded"
        await self._eng.flush()
        return engagement

    # Tools that can be generated from a (concluded) engagement's context.
    DOWNSTREAM_TOOLS = ("roadmap", "stakeholders", "patterns", "knowledge")

    async def generate(self, engagement_id: UUID, tool: str) -> Engagement:
        """Generate a downstream artifact (roadmap / stakeholders) from the engagement
        context and attach it under `extras[tool]`."""
        if tool not in self.DOWNSTREAM_TOOLS:
            raise ValueError(
                f"Unknown tool '{tool}'. Available: {', '.join(self.DOWNSTREAM_TOOLS)}."
            )
        engagement = await self._eng.get(Engagement, engagement_id)
        if engagement is None:
            raise ValueError(f"Engagement {engagement_id} not found.")

        analysis = as_context(engagement.refined_analysis or engagement.initial_analysis)
        requirements = as_context(engagement.requirements)
        business_case = as_context((engagement.extras or {}).get("business_case"))
        if tool == "roadmap":
            artifact = await self._run(
                "consulting.structure-roadmap",
                {
                    "vision": engagement.initial_input,
                    "goals": analysis,
                    "known_scope": requirements,
                    "business_case": business_case,
                },
            )
        elif tool == "patterns":
            # Pattern recognition: match the understanding against the curated catalog.
            # top_k=0 — the grounding is the catalog (passed in), not the framework RAG.
            context = f"{engagement.initial_input}\n\n{analysis}"
            artifact = await self._run(
                "consulting.match-patterns",
                {"context": context, "patterns": load_pattern_catalog()},
                top_k=0,
            )
        elif tool == "knowledge":
            # Organizational Memory: retrieve relevant EXISTING internal knowledge (skills)
            # and present it as cited references — never invented. Empty → say so (no LLM).
            # Two complementary signals, merged: (1) a focused technical keyword bag distilled
            # from the context (sharp query — best recall), and (2) the business context itself
            # (matches skills tagged with a business-language `description`). Neither alone
            # suffices: a long business problem embeds diffusely; an un-tagged skill needs the
            # keywords. Merge by source, keep the best score.
            context = f"{engagement.initial_input}\n\n{analysis}\n\n{requirements}"
            keywords = await self._consulting.derive_search_keywords(context)
            # Cross-source Organizational Memory: query with the keyword bag AND the business
            # context (each embedded once), capped per source so dense weekly reports can't crowd
            # out the how-to skills. More sources later = more (app_name, cap) entries.
            hits = await self._consulting.retrieve_knowledge(
                [keywords, context],
                [("skills", 4), ("projects", 1), ("radar", 1), ("competitor", 1), ("regulatory", 1)],
            )
            if not hits:
                note = (
                    "Keine relevante interne Vorwissensbasis gefunden."
                    if engagement.language == "de"
                    else "No relevant prior internal knowledge found."
                )
                artifact = (
                    f"## Relevant Existing Knowledge (references — validate)\n\n{note}\n\n{DRAFT_DISCLAIMER}"
                )
            else:
                block = "\n\n".join(
                    f"[{i}] {h.source_uri}\n{h.excerpt}" for i, h in enumerate(hits, 1)
                )
                artifact = await self._run(
                    "consulting.relevant-knowledge",
                    {"context": context, "knowledge": block},
                    top_k=0,
                )
        else:  # stakeholders — single-field skill input mapped to both required fields
            context = f"{engagement.initial_input}\n\n{analysis}"
            artifact = await self._run(
                "consulting.analyze-stakeholders",
                {"project_description": context, "known_stakeholders": context},
            )

        # Reassign (not in-place mutate) so SQLAlchemy tracks the JSONB change.
        engagement.extras = {**(engagement.extras or {}), tool: artifact}
        await self._eng.flush()
        return engagement

    async def get(self, engagement_id: UUID) -> Engagement | None:
        return await self._eng.get(Engagement, engagement_id)

    async def update(
        self, engagement_id: UUID, *, title: str | None = None, archived: bool | None = None
    ) -> Engagement:
        """Rename and/or (un)archive an engagement."""
        engagement = await self._eng.get(Engagement, engagement_id)
        if engagement is None:
            raise ValueError(f"Engagement {engagement_id} not found.")
        if title is not None:
            engagement.title = title.strip()[:200]
        if archived is not None:
            engagement.archived = archived
        await self._eng.flush()
        return engagement

    async def delete(self, engagement_id: UUID) -> None:
        engagement = await self._eng.get(Engagement, engagement_id)
        if engagement is None:
            raise ValueError(f"Engagement {engagement_id} not found.")
        await self._eng.delete(engagement)
        await self._eng.flush()

    async def list_recent(self, limit: int = 50, include_archived: bool = False) -> list[Engagement]:
        stmt = select(Engagement)
        if not include_archived:
            stmt = stmt.where(Engagement.archived.is_(False))
        stmt = stmt.order_by(Engagement.created_at.desc()).limit(limit)
        return list((await self._eng.execute(stmt)).scalars().all())
