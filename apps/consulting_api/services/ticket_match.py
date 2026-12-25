"""
Find open tickets that already cover an item of the backlog. The model proposes pairs, this module
accepts only pairs that can exist, and the person decides about each one before the handover.
"""

import json
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from apps.consulting_api.services.backlog import Ticket
from apps.consulting_api.services.handover import OpenTicket


class Match(BaseModel):
    relation: Literal["same", "similar"]
    ticket: OpenTicket
    reason: str = ""


class _Pair(BaseModel):
    id: str
    ticket: str
    relation: Literal["same", "similar"]
    reason: str = Field(default="", max_length=1000)


def match_inputs(new: list[Ticket], existing: list[OpenTicket]) -> dict[str, str]:
    """The input of the skill consulting.match-tickets."""
    items = [{"id": t.id, "level": t.level, "title": t.title, "text": t.intro, "criteria": t.criteria} for t in new]
    tickets = [{"ticket": e.key, "level": e.level, "title": e.title, "text": e.excerpt} for e in existing]
    return {
        "new_items": json.dumps(items, ensure_ascii=False),
        "open_tickets": json.dumps(tickets, ensure_ascii=False),
    }


def read_matches(answer: str, new: list[Ticket], existing: list[OpenTicket]) -> dict[str, Match]:
    """At most one ticket per item. Raises ValueError if the answer is no usable JSON."""
    start, end = answer.find("{"), answer.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The model returned no comparison.")
    raw: Any = json.loads(answer[start : end + 1]).get("matches")
    if not isinstance(raw, list):
        raise ValueError("The model returned no comparison.")

    items = {t.id: t for t in new}
    tickets = {e.key: e for e in existing}
    matches: dict[str, Match] = {}
    for entry in raw:
        try:
            pair = _Pair.model_validate(entry)
        except ValidationError:
            continue
        item, ticket = items.get(pair.id), tickets.get(pair.ticket)
        if item is None or ticket is None or not _comparable(item, ticket):
            continue
        if pair.id not in matches or (pair.relation == "same" and matches[pair.id].relation == "similar"):
            matches[pair.id] = Match(relation=pair.relation, ticket=ticket, reason=pair.reason)

    # An equal title never slips through, even if the model missed it. The person looks at it.
    for item in new:
        if item.id not in matches:
            twin = next((e for e in existing if _comparable(item, e) and _plain(e.title) == _plain(item.title)), None)
            if twin:
                matches[item.id] = Match(relation="similar", ticket=twin)
    return matches


def _comparable(item: Ticket, ticket: OpenTicket) -> bool:
    return ticket.level in (None, item.level)


def _plain(title: str) -> str:
    return " ".join(title.casefold().split())
