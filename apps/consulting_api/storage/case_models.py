"""
ORM model for a case: one change request or one new project on its way into a backlog.

Shares the engagement database (and its rule: invented cases only, until that database is isolated).
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from apps.consulting_api.storage.engagement_models import Base


def _now() -> datetime:
    return datetime.now(UTC)


class Case(Base):
    __tablename__ = "consulting_cases"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # change_request | new_project
    # clarify -> backlog -> approved. The two transitions are the human approvals.
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="clarify")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="de")

    request: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str] = mapped_column(Text, nullable=False, default="")

    analysis: Mapped[str] = mapped_column(Text, nullable=False)
    open_questions: Mapped[str] = mapped_column(Text, nullable=False)
    business_case: Mapped[str | None] = mapped_column(Text)
    # Append-only: {"analysis": before the answers, "questions": str, "answers": str}
    rounds: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    backlog_draft: Mapped[dict | None] = mapped_column(JSONB)  # as generated, for the acceptance rate
    backlog: Mapped[dict | None] = mapped_column(JSONB)  # as edited by the person
    # Per target: {"github": {"destination", "done", "error", "items": {"S1": {"key", "url", ...}},
    # "check": open tickets that resemble an item, "choices": what the person decided about them}}
    handover: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )
    scope_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    backlog_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
