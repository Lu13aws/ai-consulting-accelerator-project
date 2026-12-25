"""
Create an approved backlog as tickets in GitHub or Jira Cloud.

The access token comes with the request, is used for it and is never stored or logged. What was
created is recorded item by item, so a second attempt continues instead of creating duplicates.
"""

import re
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

import httpx
from pydantic import BaseModel, Field, SecretStr

from apps.consulting_api.services.backlog import (
    Backlog,
    Ticket,
    feature_label,
    jira_items,
    texts,
    ticket_markdown,
    tickets,
)

# API Gateway ends a request after 30 seconds. Stop earlier; the UI asks again until done.
TIME_BUDGET = 18.0
COMMON_LABEL = "accelerator"


class GitHubTarget(BaseModel):
    target: Literal["github"]
    repository: str = Field(pattern=r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
    token: SecretStr = Field(min_length=1)

    @property
    def destination(self) -> str:
        return self.repository.lower()


class JiraTarget(BaseModel):
    target: Literal["jira"]
    # Only Jira Cloud: the server must not send requests to any address a user types in.
    site: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}\.atlassian\.net$")
    project: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,49}$")
    email: str = Field(min_length=3, max_length=254)
    token: SecretStr = Field(min_length=1)

    @property
    def destination(self) -> str:
        return f"{self.site}/{self.project}"


Target = Annotated[GitHubTarget | JiraTarget, Field(discriminator="target")]


class HandoverError(Exception):
    """A message for the person: what the target system refused."""


async def hand_over(
    target: GitHubTarget | JiraTarget,
    backlog: Backlog,
    lang: str,
    record: dict[str, Any] | None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Create what is still missing and return the new record. Never raises for a refusal of the
    target system: the record then has an `error` and everything created so far."""
    if record is None or record["destination"] != target.destination:
        record = {"destination": target.destination, "items": {}}
    record = {**record, "items": {k: dict(v) for k, v in record["items"].items()}, "done": False, "error": None}
    deadline = clock() + TIME_BUDGET
    run = _github if isinstance(target, GitHubTarget) else _jira
    try:
        async with httpx.AsyncClient(timeout=10, transport=transport) as client:
            record["done"] = await run(client, target, backlog, lang, record["items"], lambda: clock() > deadline)
    except HandoverError as exc:
        record["error"] = str(exc)
    except httpx.HTTPError:
        record["error"] = "Keine Verbindung zum Zielsystem."
    return record


async def _send(client: httpx.AsyncClient, method: str, url: str, system: str, **kwargs: Any) -> Any:
    response = await client.request(method, url, **kwargs)
    if response.is_success:
        return response.json()
    reasons = {
        401: "Zugangsdaten ungültig oder abgelaufen.",
        403: "Keine Berechtigung oder Limit erreicht.",
        404: "Nicht gefunden. Stimmt die Adresse, und darf der Schlüssel darauf zugreifen?",
        410: "Issues sind in diesem Repository ausgeschaltet.",
    }
    reason = reasons.get(response.status_code) or _detail(response) or f"HTTP {response.status_code}"
    raise HandoverError(f"{system}: {reason}")


def _detail(response: httpx.Response) -> str:
    """The target system's own explanation, e.g. Jira's {"errors": {"issuetype": "..."}}."""
    try:
        body = response.json()
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    errors = body.get("errors")
    fields = [f"{k}: {v}" for k, v in errors.items()] if isinstance(errors, dict) else []
    return "; ".join([*body.get("errorMessages", []), *fields] or [str(body.get("message", ""))])[:300]


# ── GitHub: issues, linked as sub-issues ──────────────────────────────────────


async def _github(
    client: httpx.AsyncClient, target: GitHubTarget, backlog: Backlog, lang: str,
    items: dict[str, dict], out_of_time: Callable[[], bool],
) -> bool:
    base = f"https://api.github.com/repos/{target.repository}/issues"
    client.headers.update({
        "Authorization": f"Bearer {target.token.get_secret_value()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2026-03-10",
        "User-Agent": "consulting-accelerator",
    })
    note = texts(lang)["note"]
    for ticket in tickets(backlog, lang):
        if ticket.id not in items:
            if out_of_time():
                return False
            issue = await _send(client, "POST", base, "GitHub", json={
                "title": ticket.title,
                "body": _no_mentions(f"{ticket_markdown(ticket, lang, checkboxes=True)}\n\n_{note}_"),
                "labels": [*ticket.labels, COMMON_LABEL],
            })
            items[ticket.id] = {
                "key": f"#{issue['number']}", "url": issue["html_url"],
                "number": issue["number"], "issue_id": issue["id"],
            }
        item = items[ticket.id]
        if ticket.parent and not item.get("linked"):
            if out_of_time():
                return False
            parent = items[ticket.parent]["number"]
            await _send(client, "POST", f"{base}/{parent}/sub_issues", "GitHub",
                        json={"sub_issue_id": item["issue_id"]})
            item["linked"] = True
    return True


def _no_mentions(text: str) -> str:
    """GitHub notifies whoever an @name happens to belong to. A zero-width space prevents that."""
    return re.sub(r"@(?=\w)", "@\u200b", text)


# ── Jira Cloud: epics and stories, the feature as a label ─────────────────────


async def _jira(
    client: httpx.AsyncClient, target: JiraTarget, backlog: Backlog, lang: str,
    items: dict[str, dict], out_of_time: Callable[[], bool],
) -> bool:
    client.auth = httpx.BasicAuth(target.email, target.token.get_secret_value())
    for ticket, epic, feature in jira_items(backlog, lang):
        if ticket.id in items:
            continue
        if out_of_time():
            return False
        labels = [*ticket.labels, COMMON_LABEL, *([feature_label(feature)] if feature else [])]
        fields: dict[str, Any] = {
            "project": {"key": target.project},
            "issuetype": {"name": ticket.level.capitalize()},
            "summary": ticket.title,
            "description": _adf(ticket, lang, feature),
            "labels": labels,
        }
        if epic:
            fields["parent"] = {"key": items[epic]["key"]}
        issue = await _send(client, "POST", f"https://{target.site}/rest/api/3/issue", "Jira",
                            json={"fields": fields})
        items[ticket.id] = {"key": issue["key"], "url": f"https://{target.site}/browse/{issue['key']}"}
    return True


def _adf(ticket: Ticket, lang: str, feature: Ticket | None) -> dict[str, Any]:
    """Atlassian Document Format: Jira's API takes no Markdown."""
    def text(value: str, bold: bool = False) -> dict[str, Any]:
        node: dict[str, Any] = {"type": "text", "text": value}
        return node | {"marks": [{"type": "strong"}]} if bold else node

    def paragraph(*nodes: dict[str, Any]) -> dict[str, Any]:
        return {"type": "paragraph", "content": list(nodes)}

    label = texts(lang)
    content = [paragraph(text(ticket.intro))] if ticket.intro else []
    if ticket.criteria:
        content.append(paragraph(text(label["criteria"], bold=True)))
        rows = [{"type": "listItem", "content": [paragraph(text(c))]} for c in ticket.criteria]
        content.append({"type": "bulletList", "content": rows})
    facts = [*([(label["feature"], feature.title)] if feature else []), *ticket.facts]
    content += [paragraph(text(f"{name}: ", bold=True), text(value)) for name, value in facts if value]
    content.append(paragraph(text(label["note"])))
    return {"type": "doc", "version": 1, "content": content}
