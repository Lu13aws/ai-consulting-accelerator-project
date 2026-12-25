"""Routes of the change request / new project flow under /api/v1/consulting/cases."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from aiplatform.retrieval.embedder import CostLimitExceeded
from fastapi import APIRouter, Body, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from apps.consulting_api.services.backlog import (
    Acceptance,
    Backlog,
    Finding,
    backlog_csv,
    check_ready,
    compare,
)
from apps.consulting_api.services.case_service import (
    CaseNotFound,
    CaseService,
    WrongStep,
    case_report,
)
from apps.consulting_api.services.handover import HandoverError, Target
from apps.consulting_api.services.report_render import render_docx, render_pdf
from apps.consulting_api.storage.case_models import Case
from apps.consulting_api.storage.engagement_db import get_engagement_session

router = APIRouter()

MAX_TEXT = 20_000  # characters per field; keeps one request from costing dollars


class CaseCreate(BaseModel):
    kind: Literal["change_request", "new_project"]
    title: str = Field(min_length=1, max_length=200)
    request: str = Field(min_length=1, max_length=MAX_TEXT)
    context: str = Field(default="", max_length=MAX_TEXT)

    @model_validator(mode="after")
    def _filled(self) -> "CaseCreate":
        self.title, self.request, self.context = self.title.strip(), self.request.strip(), self.context.strip()
        if not self.title or not self.request:
            raise ValueError("title and request must not be blank")
        if self.kind == "change_request" and not self.context:
            # Without it the impact analysis would be guesswork.
            raise ValueError("a change request needs a short description of the system")
        return self


class Answers(BaseModel):
    answers: str = Field(min_length=1, max_length=MAX_TEXT, pattern=r"\S")


class CaseSummary(BaseModel):
    id: str
    kind: str
    status: str
    title: str
    created_at: datetime


class CaseDetail(CaseSummary):
    updated_at: datetime
    request: str
    context: str
    analysis: str
    open_questions: str
    business_case: str | None
    rounds: list[dict[str, str]]
    backlog: Backlog | None
    findings: list[Finding]
    acceptance: Acceptance | None
    handover: dict[str, Any]
    scope_approved_at: datetime | None
    backlog_approved_at: datetime | None


def _summary(case: Case) -> dict[str, Any]:
    return {
        "id": str(case.id), "kind": case.kind, "status": case.status,
        "title": case.title, "created_at": case.created_at,
    }


def _detail(case: Case) -> CaseDetail:
    backlog = Backlog.model_validate(case.backlog) if case.backlog else None
    return CaseDetail(
        **_summary(case),
        updated_at=case.updated_at,
        request=case.request,
        context=case.context,
        analysis=case.analysis,
        open_questions=case.open_questions,
        business_case=case.business_case,
        rounds=case.rounds,
        backlog=backlog,
        findings=check_ready(backlog) if backlog else [],
        acceptance=compare(Backlog.model_validate(case.backlog_draft), backlog) if backlog else None,
        handover=case.handover,
        scope_approved_at=case.scope_approved_at,
        backlog_approved_at=case.backlog_approved_at,
    )


@contextmanager
def _http_errors() -> Iterator[None]:
    try:
        yield
    except CaseNotFound as exc:
        raise HTTPException(404, "Vorhaben nicht gefunden.") from exc
    except WrongStep as exc:
        raise HTTPException(409, str(exc)) from exc
    except CostLimitExceeded as exc:
        raise HTTPException(429, str(exc)) from exc


def _service(session: AsyncSession = Depends(get_engagement_session)) -> CaseService:
    return CaseService(session)


@router.get("")
async def list_cases(service: CaseService = Depends(_service)) -> list[CaseSummary]:
    return [CaseSummary(**_summary(c)) for c in await service.list_recent()]


@router.post("")
async def create_case(body: CaseCreate, service: CaseService = Depends(_service)) -> CaseDetail:
    with _http_errors():
        return _detail(await service.create(body.kind, body.title, body.request, body.context))


@router.get("/{case_id}")
async def get_case(case_id: UUID, service: CaseService = Depends(_service)) -> CaseDetail:
    with _http_errors():
        return _detail(await service.get(case_id))


@router.delete("/{case_id}", status_code=204)
async def delete_case(case_id: UUID, service: CaseService = Depends(_service)) -> Response:
    with _http_errors():
        await service.delete(case_id)
    return Response(status_code=204)


@router.post("/{case_id}/answers")
async def answer(case_id: UUID, body: Answers, service: CaseService = Depends(_service)) -> CaseDetail:
    with _http_errors():
        return _detail(await service.answer(case_id, body.answers.strip()))


@router.post("/{case_id}/approve-scope")
async def approve_scope(case_id: UUID, service: CaseService = Depends(_service)) -> CaseDetail:
    with _http_errors():
        try:
            return _detail(await service.approve_scope(case_id))
        except ValueError as exc:  # unusable model output; the case stays where it was
            raise HTTPException(502, "Das Backlog kam unvollständig zurück. Bitte nochmals freigeben.") from exc


@router.put("/{case_id}/backlog")
async def save_backlog(case_id: UUID, body: Backlog, service: CaseService = Depends(_service)) -> CaseDetail:
    with _http_errors():
        return _detail(await service.save_backlog(case_id, body))


@router.post("/{case_id}/approve-backlog")
async def approve_backlog(case_id: UUID, service: CaseService = Depends(_service)) -> CaseDetail:
    with _http_errors():
        return _detail(await service.approve_backlog(case_id))


@router.post("/{case_id}/compare-tickets")
async def compare_tickets(
    case_id: UUID, target: Target = Body(), service: CaseService = Depends(_service)
) -> CaseDetail:
    with _http_errors():
        try:
            return _detail(await service.compare_tickets(case_id, target))
        except HandoverError as exc:
            raise HTTPException(502, str(exc)) from exc
        except ValueError as exc:  # unusable model output
            raise HTTPException(502, "Der Abgleich kam unvollständig zurück. Bitte nochmals starten.") from exc


@router.post("/{case_id}/handover")
async def handover(
    case_id: UUID, target: Target = Body(), service: CaseService = Depends(_service)
) -> CaseDetail:
    with _http_errors():
        return _detail(await service.hand_over(case_id, target))


_EXPORTS = {
    "csv": "text/csv; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}


@router.get("/{case_id}/export")
async def export(
    case_id: UUID, format: Literal["csv", "md", "docx", "pdf"], service: CaseService = Depends(_service)
) -> Response:
    with _http_errors():
        case = await service.get(case_id)
    content: str | bytes
    if format == "csv":
        if case.status != "approved":
            raise HTTPException(409, "Die Ticketliste gibt es erst nach der Freigabe des Backlogs.")
        content = backlog_csv(Backlog.model_validate(case.backlog), case.language)
    else:
        content = case_report(case)
        if format != "md":
            content = render_docx(content) if format == "docx" else render_pdf(content)
    slug = re.sub(r"[^a-z0-9]+", "-", case.title.lower()).strip("-")[:50] or "vorhaben"
    return Response(
        content, media_type=_EXPORTS[format],
        headers={"Content-Disposition": f'attachment; filename="{slug}.{format}"'},
    )
