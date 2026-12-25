"""
One flow for change requests and new projects:

  create         request -> impact analysis or problem definition, plus open questions
  answer         answers or corrections -> updated analysis, next questions, business case (repeatable)
  approve_scope  HUMAN APPROVAL 1 -> backlog draft
  save_backlog   the person edits the draft
  approve_backlog HUMAN APPROVAL 2, only if every story meets the Definition of Ready
  compare_tickets open tickets of the target system that already cover an item
  hand_over      tickets in GitHub or Jira, after the person decided about every match

Nothing moves on without the person: the model only ever produces drafts between two approvals.
"""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.consulting_api.services.backlog import (
    Backlog,
    backlog_markdown,
    check_ready,
    jira_items,
    parse_backlog,
    tickets,
)
from apps.consulting_api.services.consulting_service import ConsultingService
from apps.consulting_api.services.engagement_service import (
    as_context,
    nested,
    run_skill_isolated,
    without_disclaimer,
)
from apps.consulting_api.services.handover import (
    GitHubTarget,
    JiraTarget,
    hand_over,
    open_tickets,
)
from apps.consulting_api.services.language import detect_language
from apps.consulting_api.services.ticket_match import match_inputs, read_matches
from apps.consulting_api.storage.case_models import Case


class CaseNotFound(Exception):
    pass


class WrongStep(Exception):
    """The case is not at the step this action belongs to."""


async def _draft(skill: str, inputs: dict[str, str], *, top_k: int = 6) -> str:
    # The app and the report show one draft notice, not one under every text.
    return without_disclaimer(await run_skill_isolated(skill, inputs, top_k=top_k)).strip()


def _all_answers(case: Case) -> str:
    return "\n\n".join(r["answers"] for r in case.rounds)


class CaseService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_recent(self, limit: int = 50) -> list[Case]:
        stmt = select(Case).order_by(Case.created_at.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get(self, case_id: UUID) -> Case:
        case = await self._session.get(Case, case_id)
        if case is None:
            raise CaseNotFound
        return case

    async def _at(self, case_id: UUID, status: str) -> Case:
        case = await self.get(case_id)
        if case.status != status:
            raise WrongStep(f"Dieser Schritt passt nicht zum Stand «{case.status}».")
        return case

    async def delete(self, case_id: UUID) -> None:
        await self._session.delete(await self.get(case_id))
        await self._session.flush()

    async def create(self, kind: str, title: str, request: str, context: str) -> Case:
        if kind == "change_request":
            analysis = _draft(
                "consulting.change-impact", {"change_request": request, "system_context": context}
            )
        else:
            analysis = _draft(
                "consulting.structure-business-problem",
                {"problem_description": request, "additional_context": context},
            )
        questions = _draft("consulting.open-questions", {"context": f"{request}\n\n{context}"})
        # In parallel: API Gateway cuts a request off after 30 seconds.
        analysis_text, question_text = await asyncio.gather(analysis, questions)
        case = Case(
            kind=kind, title=title, request=request, context=context,
            language=detect_language(f"{request}\n{context}"),
            analysis=analysis_text, open_questions=question_text, rounds=[], handover={},
        )
        self._session.add(case)
        await self._session.flush()
        return case

    async def answer(self, case_id: UUID, answers: str) -> Case:
        case = await self._at(case_id, "clarify")
        said = "\n\n".join(filter(None, [case.request, case.context, _all_answers(case), answers]))
        analysis, questions, business_case = await asyncio.gather(
            _draft("consulting.refine-analysis", {
                "initial_input": case.request,
                "initial_analysis": as_context(case.analysis),
                "open_questions": as_context(case.open_questions),
                "answers": answers,
            }),
            _draft("consulting.open-questions", {"context": said}),
            # Only the person's own words: figures repeated in an analysis are no second source.
            _draft("consulting.quantify-business-case", {"context": said}, top_k=0),
        )
        done = {"analysis": case.analysis, "questions": case.open_questions, "answers": answers}
        case.rounds = [*case.rounds, done]
        case.analysis, case.open_questions, case.business_case = analysis, questions, business_case
        await self._session.flush()
        return case

    async def approve_scope(self, case_id: UUID) -> Case:
        case = await self._at(case_id, "clarify")
        approved_at = datetime.now(UTC)
        # No retrieval in this step, so the service needs no RAG session.
        text = await ConsultingService(self._session).structure_json(
            "consulting.structure-backlog",
            {
                "kind": case.kind,
                "request": case.request,
                "context": case.context,
                "answers": _all_answers(case),
                "approved_analysis": as_context(case.analysis),
            },
            case.language,
        )
        draft = parse_backlog(text).model_dump()
        case.backlog_draft, case.backlog = draft, draft
        case.scope_approved_at, case.status = approved_at, "backlog"
        await self._session.flush()
        return case

    async def save_backlog(self, case_id: UUID, backlog: Backlog) -> Case:
        case = await self._at(case_id, "backlog")
        case.backlog = backlog.model_dump()
        await self._session.flush()
        return case

    async def approve_backlog(self, case_id: UUID) -> Case:
        case = await self._at(case_id, "backlog")
        findings = check_ready(Backlog.model_validate(case.backlog))
        if findings:
            raise WrongStep(f"Noch nicht bereit: {len(findings)} offene Punkte im Backlog.")
        case.status, case.backlog_approved_at = "approved", datetime.now(UTC)
        await self._session.flush()
        return case

    async def _approved(self, case_id: UUID) -> Case:
        # Locked: a second click must wait and then find the tickets of the first one.
        case = await self._session.get(Case, case_id, with_for_update=True)
        if case is None:
            raise CaseNotFound
        if case.status != "approved":
            raise WrongStep("Das Backlog ist noch nicht freigegeben.")
        return case

    async def compare_tickets(self, case_id: UUID, target: GitHubTarget | JiraTarget) -> Case:
        case = await self._approved(case_id)
        record = case.handover.get(target.target)
        if record is None or record["destination"] != target.destination:
            record = {"destination": target.destination, "items": {}, "done": False}

        existing, more = await open_tickets(target)
        # Tickets of an interrupted handover are the case's own.
        own = {item["key"] for item in record["items"].values()}
        existing = [e for e in existing if e.key not in own]
        backlog = Backlog.model_validate(case.backlog)
        if isinstance(target, GitHubTarget):
            planned = tickets(backlog, case.language)
        else:
            planned = [ticket for ticket, *_ in jira_items(backlog, case.language)]
        new = [t for t in planned if t.id not in record["items"]]

        matches = {}
        if new and existing:
            answer = await ConsultingService(self._session).structure_json(
                "consulting.match-tickets", match_inputs(new, existing), case.language
            )
            matches = read_matches(answer, new, existing)
        check = {
            "at": datetime.now(UTC).isoformat(), "read": len(existing), "more": more,
            "matches": {i: m.model_dump() for i, m in matches.items()},
        }
        record = {**record, "error": None, "check": check, "choices": {}}
        case.handover = {**case.handover, target.target: record}
        await self._session.flush()
        return case

    async def hand_over(self, case_id: UUID, target: GitHubTarget | JiraTarget) -> Case:
        case = await self._approved(case_id)
        record = case.handover.get(target.target)
        # A handover that began before the comparison existed may still finish.
        if record is None or record["destination"] != target.destination or not (record.get("check") or record["items"]):
            raise WrongStep("Bitte zuerst mit den bestehenden Tickets abgleichen.")
        choices = {**record.get("choices", {}), **target.choices}
        undecided = (record.get("check") or {}).get("matches", {}).keys() - choices.keys() - record["items"].keys()
        if undecided:
            raise WrongStep(f"Noch zu entscheiden: {', '.join(sorted(undecided))}.")
        record = await hand_over(
            target, Backlog.model_validate(case.backlog), case.language, {**record, "choices": choices}
        )
        case.handover = {**case.handover, target.target: record}
        await self._session.flush()
        return case


_REPORT = {
    "de": {
        "change_request": "Change Request", "new_project": "Neues Projekt",
        "draft": "KI-gestützter Entwurf. Vor der Verwendung durch eine Fachperson zu prüfen.",
        "approved": "KI-gestützter Entwurf, Umfang und Backlog von einem Menschen geprüft und freigegeben.",
        "request": "Auftrag", "context": "Kontext", "analysis": "Analyse", "answers": "Antworten, Runde",
        "business_case": "Wirtschaftlichkeit", "questions": "Offene Fragen", "backlog": "Backlog",
    },
    "en": {
        "change_request": "Change request", "new_project": "New project",
        "draft": "AI-assisted draft. A qualified person must review it before use.",
        "approved": "AI-assisted draft; scope and backlog reviewed and approved by a person.",
        "request": "Request", "context": "Context", "analysis": "Analysis", "answers": "Answers, round",
        "business_case": "Business case", "questions": "Open questions", "backlog": "Backlog",
    },
}


def case_report(case: Case) -> str:
    """The whole case as one Markdown document (pure)."""
    text = _REPORT["de" if case.language == "de" else "en"]
    notice = text["approved" if case.status == "approved" else "draft"]
    parts = [f"# {case.title}", f"{text[case.kind]}. _{notice}_"]

    def section(title: str, body: str | None) -> None:
        if body and body.strip():
            parts.append(f"## {title}\n\n{nested(body.strip(), title)}")

    section(text["request"], case.request)
    section(text["context"], case.context)
    for n, done in enumerate(case.rounds, start=1):
        section(f"{text['answers']} {n}", done["answers"])
    section(text["analysis"], case.analysis)
    section(text["business_case"], case.business_case)
    section(text["questions"], case.open_questions)
    if case.backlog:
        section(text["backlog"], backlog_markdown(Backlog.model_validate(case.backlog), case.language))
    return "\n\n".join(parts) + "\n"
