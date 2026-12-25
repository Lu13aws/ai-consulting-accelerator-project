"""
The backlog as data: read the model's JSON, check it against the Definition of Ready, compare it
with the draft, and write it as text or CSV. Pure functions, no LLM and no DB.
"""

import csv
import io
import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

Priority = Literal["Must", "Should", "Could"]
MIN_CRITERIA = 2


class Story(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    title: str = Field(max_length=250)
    role: str = Field(default="", max_length=500)
    goal: str = Field(default="", max_length=1000)
    benefit: str = Field(default="", max_length=1000)
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=20)
    priority: Priority = "Should"
    depends_on: list[str] = Field(default_factory=list, max_length=20)
    source: str = Field(default="", max_length=2000)
    assumption: bool = False

    @field_validator("priority", mode="before")
    @classmethod
    def _known_priority(cls, value: object) -> object:
        # "must", "MUST HAVE" -> Must. Anything unknown becomes Should, the person decides.
        word = str(value).strip().split(" ")[0].capitalize()
        return word if word in ("Must", "Should", "Could") else "Should"

    @field_validator("acceptance_criteria", "depends_on")
    @classmethod
    def _no_blanks(cls, values: list[str]) -> list[str]:
        return [v.strip() for v in values if v.strip()]


class Feature(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    title: str = Field(max_length=250)
    description: str = Field(default="", max_length=2000)
    stories: list[Story] = Field(default_factory=list, max_length=50)


class Epic(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    title: str = Field(max_length=250)
    goal: str = Field(default="", max_length=2000)
    features: list[Feature] = Field(default_factory=list, max_length=20)


class Backlog(BaseModel):
    epics: list[Epic] = Field(default_factory=list, max_length=20)
    assumptions: list[str] = Field(default_factory=list, max_length=50)

    def stories(self) -> Iterator[Story]:
        for epic in self.epics:
            for feature in epic.features:
                yield from feature.stories


class Finding(BaseModel):
    id: str  # the item the finding is about
    message: str


def parse_backlog(text: str) -> Backlog:
    """Read the model's answer. Tolerates text or a code fence around the JSON object."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("The model returned no backlog.")
    try:
        backlog = Backlog.model_validate(json.loads(text[start : end + 1]))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError("The model returned an incomplete backlog.") from exc
    if not any(backlog.stories()):
        raise ValueError("The model returned a backlog without stories.")
    return _renumber(backlog)


def _renumber(backlog: Backlog) -> Backlog:
    """Ids run through the whole backlog; models often restart them in every feature."""
    features = [f for e in backlog.epics for f in e.features]
    # With a repeated id nobody can tell which story is meant: the first one wins.
    new_ids: dict[str, str] = {}
    for n, story in enumerate(backlog.stories(), start=1):
        new_ids.setdefault(story.id, f"S{n}")
    for n, story in enumerate(backlog.stories(), start=1):
        story.id = f"S{n}"
        story.depends_on = [new_ids.get(d, d) for d in story.depends_on]
    for n, feature in enumerate(features, start=1):
        feature.id = f"F{n}"
    for n, epic in enumerate(backlog.epics, start=1):
        epic.id = f"E{n}"
    return backlog


def check_ready(backlog: Backlog) -> list[Finding]:
    """Definition of Ready. Every finding blocks the approval."""
    stories = list(backlog.stories())
    if not stories:
        return [Finding(id="", message="Das Backlog enthält keine Story.")]
    ids = [i.id for e in backlog.epics for i in (e, *e.features)] + [s.id for s in stories]
    findings = [
        Finding(id=i, message="Diese Nummer kommt mehrfach vor.")
        for i in sorted({i for i in ids if ids.count(i) > 1})
    ]
    for epic in backlog.epics:
        for item in (epic, *epic.features):
            if not item.title.strip():
                findings.append(Finding(id=item.id, message="Titel fehlt."))
    depends = {s.id: s.depends_on for s in stories}
    for story in stories:
        for label, value in (
            ("Titel", story.title), ("Rolle", story.role), ("Ziel", story.goal),
            ("Nutzen", story.benefit), ("Herkunft", story.source),
        ):
            if not value.strip():
                findings.append(Finding(id=story.id, message=f"{label} fehlt."))
        if len(story.acceptance_criteria) < MIN_CRITERIA:
            findings.append(
                Finding(id=story.id, message=f"Mindestens {MIN_CRITERIA} Akzeptanzkriterien nötig.")
            )
        for other in story.depends_on:
            if other not in depends:
                findings.append(Finding(id=story.id, message=f"Abhängig von {other}, das es nicht gibt."))
        if _reaches(story.id, story.id, depends):
            findings.append(Finding(id=story.id, message="Hängt über Umwege von sich selbst ab."))
    return findings


def _reaches(start: str, target: str, depends: dict[str, list[str]]) -> bool:
    seen: set[str] = set()
    todo = list(depends.get(start, []))
    while todo:
        current = todo.pop()
        if current == target:
            return True
        if current not in seen:
            seen.add(current)
            todo += depends.get(current, [])
    return False


class Acceptance(BaseModel):
    """What the person did with the drafted stories."""

    drafted: int
    unchanged: int
    edited: int
    removed: int
    added: int


def compare(draft: Backlog, final: Backlog) -> Acceptance:
    before = {s.id: s for s in draft.stories()}
    after = {s.id: s for s in final.stories()}
    # A dependency that went away with a removed story is no edit of the remaining one.
    def content(story: Story) -> dict:
        return story.model_dump() | {"depends_on": [d for d in story.depends_on if d in after]}

    kept = before.keys() & after.keys()
    unchanged = sum(content(before[i]) == content(after[i]) for i in kept)
    return Acceptance(
        drafted=len(before),
        unchanged=unchanged,
        edited=len(kept) - unchanged,
        removed=len(before.keys() - after.keys()),
        added=len(after.keys() - before.keys()),
    )


# ── Text for tickets and exports ──────────────────────────────────────────────

_TEXT = {
    "de": {
        "story": "Als {role} möchte ich {goal}, damit {benefit}.", "criteria": "Akzeptanzkriterien",
        "priority": "Priorität", "depends": "Abhängig von", "source": "Herkunft",
        "assumption": "Annahme, zu bestätigen", "feature": "Feature", "assumptions": "Annahmen",
        "note": "KI-gestützter Entwurf, von einem Menschen geprüft und freigegeben.",
        "addition": "Ergänzung",
    },
    "en": {
        "story": "As {role}, I want {goal}, so that {benefit}.", "criteria": "Acceptance criteria",
        "priority": "Priority", "depends": "Depends on", "source": "Origin",
        "assumption": "Assumption, to be confirmed", "feature": "Feature", "assumptions": "Assumptions",
        "note": "AI-assisted draft, reviewed and approved by a person.", "addition": "Addition",
    },
}


@dataclass(frozen=True)
class Ticket:
    """One item as every target needs it. `sections` are (heading, lines) pairs."""

    id: str
    level: Literal["epic", "feature", "story"]
    parent: str | None
    title: str
    intro: str
    criteria: tuple[str, ...] = ()
    facts: tuple[tuple[str, str], ...] = ()  # label, value
    labels: tuple[str, ...] = ()


def texts(lang: str) -> dict[str, str]:
    return _TEXT["de" if lang == "de" else "en"]


def tickets(backlog: Backlog, lang: str) -> list[Ticket]:
    """All items, parents before children."""
    text = texts(lang)
    titles = {s.id: s.title for s in backlog.stories()}
    result: list[Ticket] = []
    for epic in backlog.epics:
        result.append(Ticket(epic.id, "epic", None, epic.title, epic.goal, labels=("epic",)))
        for feature in epic.features:
            result.append(
                Ticket(feature.id, "feature", epic.id, feature.title, feature.description, labels=("feature",))
            )
            for s in feature.stories:
                facts = [(text["priority"], s.priority)]
                if s.depends_on:
                    named = ", ".join(f"{d} {titles[d]}" if d in titles else d for d in s.depends_on)
                    facts.append((text["depends"], named))
                facts.append((text["assumption"] if s.assumption else text["source"], s.source))
                intro = text["story"].format(role=s.role, goal=s.goal, benefit=s.benefit)
                result.append(
                    Ticket(
                        s.id, "story", feature.id, s.title, intro,
                        tuple(s.acceptance_criteria), tuple(facts), ("story", s.priority.lower()),
                    )
                )
    return result


def ticket_markdown(ticket: Ticket, lang: str, *, checkboxes: bool = False) -> str:
    parts = [ticket.intro] if ticket.intro else []
    if ticket.criteria:
        box = "- [ ] " if checkboxes else "- "
        criteria = "\n".join(f"{box}{c}" for c in ticket.criteria)
        parts.append(f"**{texts(lang)['criteria']}**\n\n{criteria}")
    if ticket.facts:
        parts.append("\n".join(f"- **{label}:** {value}" for label, value in ticket.facts))
    return "\n\n".join(parts)


def backlog_markdown(backlog: Backlog, lang: str) -> str:
    level = {"epic": "###", "feature": "####", "story": "#####"}
    name = {"epic": "Epic", "feature": "Feature", "story": "Story"}
    parts = [
        f"{level[t.level]} {name[t.level]} {t.id}: {t.title}\n\n{ticket_markdown(t, lang)}".rstrip()
        for t in tickets(backlog, lang)
    ]
    if backlog.assumptions:
        lines = "\n".join(f"- {a}" for a in backlog.assumptions)
        parts.append(f"### {texts(lang)['assumptions']}\n\n{lines}")
    return "\n\n".join(parts)


def _cell(value: str) -> str:
    """Spreadsheets run a cell that starts with one of these as a formula."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def backlog_csv(backlog: Backlog, lang: str) -> str:
    """One row per item, for the CSV import of Jira and others. Jira has no level between epic and
    story, so the feature becomes a label and the story points to its epic."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Issue Id", "Parent", "Issue Type", "Summary", "Description", "Labels"])
    for ticket, parent, feature in jira_items(backlog, lang):
        labels = [*ticket.labels, *([feature_label(feature)] if feature else [])]
        row = [ticket.id, parent or "", ticket.level.capitalize(), ticket.title,
               ticket_markdown(ticket, lang), " ".join(labels)]
        writer.writerow([_cell(v) for v in row])
    return "\ufeff" + out.getvalue()  # BOM: without it Excel shows broken umlauts


def jira_items(backlog: Backlog, lang: str) -> list[tuple[Ticket, str | None, Ticket | None]]:
    """(ticket, id of its epic, its feature) for epics and stories."""
    items: list[tuple[Ticket, str | None, Ticket | None]] = []
    epic = feature = None
    for ticket in tickets(backlog, lang):
        if ticket.level == "epic":
            epic, feature = ticket, None
            items.append((ticket, None, None))
        elif ticket.level == "feature":
            feature = ticket
        else:
            items.append((ticket, epic.id if epic else None, feature))
    return items


def feature_label(feature: Ticket) -> str:
    """Jira labels must not contain spaces."""
    return "-".join(feature.title.split())[:200]
