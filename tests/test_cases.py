"""The change request / new project flow without LLM and DB: backlog data, approvals, handover."""

import csv
import io
import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from apps.consulting_api.api.case_routes import _detail
from apps.consulting_api.main import app
from apps.consulting_api.services import case_service
from apps.consulting_api.services.backlog import (
    Backlog,
    backlog_csv,
    check_ready,
    compare,
    parse_backlog,
)
from apps.consulting_api.services.case_service import CaseService, WrongStep, case_report
from apps.consulting_api.services.handover import GitHubTarget, JiraTarget, hand_over
from apps.consulting_api.storage.case_models import Case
from apps.consulting_api.storage.engagement_db import get_engagement_session
from fastapi.testclient import TestClient


def _story(id: str, **changes) -> dict:
    return {
        "id": id, "title": f"Story {id}", "role": "Kundin", "goal": "ein Dokument hochladen",
        "benefit": "ich nichts per Post schicken muss", "acceptance_criteria": ["PDF geht", "EXE nicht"],
        "priority": "Must", "depends_on": [], "source": "Upload im Portal", "assumption": False,
    } | changes


def _raw(*stories: dict) -> dict:
    return {
        "epics": [{
            "id": "E1", "title": "Upload", "goal": "Weniger Post",
            "features": [{"id": "F1", "title": "Dokument Upload", "description": "D", "stories": list(stories)}],
        }],
        "assumptions": ["Portal bleibt"],
    }


BACKLOG = Backlog.model_validate(_raw(_story("S1"), _story("S2", depends_on=["S1"])))


# ── Backlog ──────────────────────────────────────────────────────────────────


def test_parse_reads_json_inside_a_code_fence_and_normalises_the_priority():
    raw = _raw(_story("a", priority="MUST have"), _story("b", priority="egal"))
    parsed = parse_backlog(f"Hier:\n```json\n{json.dumps(raw)}\n```")
    assert [s.priority for s in parsed.stories()] == ["Must", "Should"]


def test_parse_renumbers_and_keeps_dependencies():
    parsed = parse_backlog(json.dumps(_raw(_story("US-7"), _story("US-9", depends_on=["US-7", "X"]))))
    assert [(s.id, s.depends_on) for s in parsed.stories()] == [("S1", []), ("S2", ["S1", "X"])]


@pytest.mark.parametrize("text", ["", "kein JSON", '{"epics": [', '{"epics": []}', '{"epics": [{"id": 1}]}'])
def test_parse_refuses_unusable_output(text):
    with pytest.raises(ValueError):
        parse_backlog(text)


def test_ready_check():
    assert check_ready(BACKLOG) == []
    bad = Backlog.model_validate(_raw(
        _story("S1", acceptance_criteria=["nur eins", " "], depends_on=["S2"]),
        _story("S2", source="", depends_on=["S1", "S9"]),
        _story("S2"),
    ))
    found = {(f.id, f.message) for f in check_ready(bad)}
    assert ("S1", "Mindestens 2 Akzeptanzkriterien nötig.") in found
    assert ("S2", "Herkunft fehlt.") in found
    assert ("S2", "Abhängig von S9, das es nicht gibt.") in found
    assert ("S2", "Diese Nummer kommt mehrfach vor.") in found


def test_ready_check_finds_circles_but_accepts_shared_dependencies():
    circle = Backlog.model_validate(_raw(_story("S1", depends_on=["S2"]), _story("S2", depends_on=["S1"])))
    assert {f.id for f in check_ready(circle)} == {"S1", "S2"}
    diamond = Backlog.model_validate(_raw(
        _story("S1"), _story("S2", depends_on=["S1"]), _story("S3", depends_on=["S1"]),
        _story("S4", depends_on=["S2", "S3"]),
    ))
    assert check_ready(diamond) == []


def test_compare_counts_what_the_person_changed():
    final = Backlog.model_validate(_raw(_story("S2", title="Neu"), _story("S3")))
    result = compare(BACKLOG, final)
    assert result.model_dump() == {"drafted": 2, "unchanged": 0, "edited": 1, "removed": 1, "added": 1}
    only_second = Backlog.model_validate(_raw(_story("S2")))
    assert compare(BACKLOG, only_second).unchanged == 1  # lost only the dependency on the removed S1


def test_csv_has_one_row_per_epic_and_story_and_no_formulas():
    backlog = Backlog.model_validate(_raw(_story("S1", title="=HYPERLINK(1)")))
    rows = list(csv.DictReader(io.StringIO(backlog_csv(backlog, "de").removeprefix("\ufeff"))))
    assert [(r["Issue Id"], r["Parent"], r["Issue Type"]) for r in rows] == [("E1", "", "Epic"), ("S1", "E1", "Story")]
    assert rows[1]["Summary"] == "'=HYPERLINK(1)"
    assert "Dokument-Upload" in rows[1]["Labels"]
    assert "Als Kundin möchte ich ein Dokument hochladen" in rows[1]["Description"]


# ── Handover ─────────────────────────────────────────────────────────────────

GITHUB = GitHubTarget(target="github", repository="Me/demo", token="secret")
JIRA = JiraTarget(target="jira", site="demo.atlassian.net", project="CR", email="a@b.ch", token="secret")


class FakeGitHub:
    def __init__(self, fail_at: int | None = None) -> None:
        self.issues: list[dict] = []
        self.links: list[tuple[str, int]] = []
        self.calls = 0
        self.fail_at = fail_at

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        assert request.headers["authorization"] == "Bearer secret"
        if self.calls == self.fail_at:
            return httpx.Response(403, json={"message": "limit"})
        body = json.loads(request.content)
        if request.url.path.endswith("/sub_issues"):
            self.links.append((request.url.path.split("/")[-2], body["sub_issue_id"]))
            return httpx.Response(201, json={})
        self.issues.append(body)
        n = len(self.issues)
        return httpx.Response(201, json={"number": n, "id": 100 + n, "html_url": f"https://github.com/i/{n}"})


async def test_github_creates_linked_issues_once():
    api = FakeGitHub()
    record = await hand_over(GITHUB, BACKLOG, "de", None, transport=httpx.MockTransport(api))
    assert record["done"] and record["error"] is None
    assert [i["title"] for i in api.issues] == ["Upload", "Dokument Upload", "Story S1", "Story S2"]
    assert api.links == [("1", 102), ("2", 103), ("2", 104)]
    assert "- [ ] PDF geht" in api.issues[2]["body"] and "S1 Story S1" in api.issues[3]["body"]
    assert "secret" not in json.dumps(record)

    again = await hand_over(GITHUB, BACKLOG, "de", record, transport=httpx.MockTransport(api))
    assert again["done"] and len(api.issues) == 4


@pytest.mark.parametrize("fail_at", range(1, 8))
async def test_github_continues_after_a_failure_without_duplicates(fail_at):
    api = FakeGitHub(fail_at)
    record = await hand_over(GITHUB, BACKLOG, "de", None, transport=httpx.MockTransport(api))
    assert not record["done"] and record["error"].startswith("GitHub: Keine Berechtigung")
    record = await hand_over(GITHUB, BACKLOG, "de", record, transport=httpx.MockTransport(api))
    assert record["done"] and record["error"] is None
    assert len(api.issues) == 4 and len(api.links) == 3


async def test_handover_stops_in_time_and_continues():
    api, now = FakeGitHub(), iter(range(0, 1000, 8))  # every look at the clock costs 8 seconds
    record, rounds = None, 0
    while record is None or not record["done"]:
        record = await hand_over(
            GITHUB, BACKLOG, "de", record, transport=httpx.MockTransport(api), clock=lambda: next(now)
        )
        assert record["error"] is None
        rounds += 1
    assert rounds > 1 and len(api.issues) == 4 and len(api.links) == 3


async def test_another_destination_starts_from_scratch():
    api = FakeGitHub()
    record = await hand_over(GITHUB, BACKLOG, "de", None, transport=httpx.MockTransport(api))
    other = GITHUB.model_copy(update={"repository": "me/other"})
    await hand_over(other, BACKLOG, "de", record, transport=httpx.MockTransport(api))
    assert len(api.issues) == 8


async def test_github_text_notifies_nobody():
    api = FakeGitHub()
    backlog = Backlog.model_validate(_raw(_story("S1", source="Mail von @octocat")))
    await hand_over(GITHUB, backlog, "de", None, transport=httpx.MockTransport(api))
    assert "@octocat" not in api.issues[2]["body"]


async def test_jira_creates_epics_and_stories_with_the_feature_as_label():
    sent = []

    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "demo.atlassian.net"
        assert request.headers["authorization"].startswith("Basic ")
        sent.append(json.loads(request.content)["fields"])
        return httpx.Response(201, json={"key": f"CR-{len(sent)}"})

    record = await hand_over(JIRA, BACKLOG, "de", None, transport=httpx.MockTransport(api))
    assert record["done"]
    assert [(f["issuetype"]["name"], f.get("parent")) for f in sent] == [
        ("Epic", None), ("Story", {"key": "CR-1"}), ("Story", {"key": "CR-1"}),
    ]
    assert "Dokument-Upload" in sent[1]["labels"] and sent[1]["description"]["type"] == "doc"
    assert record["items"]["S1"]["url"] == "https://demo.atlassian.net/browse/CR-2"


async def test_jira_explains_what_it_refused():
    def api(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"errorMessages": [], "errors": {"issuetype": "Specify a valid type"}})

    record = await hand_over(JIRA, BACKLOG, "de", None, transport=httpx.MockTransport(api))
    assert record["error"] == "Jira: issuetype: Specify a valid type"


@pytest.mark.parametrize("site", ["evil.com", "demo.atlassian.net.evil.com", "x@demo.atlassian.net", "demo.atlassian.net/a", "demo.atlassian.net\n"])
def test_jira_accepts_only_jira_cloud_addresses(site):
    with pytest.raises(ValueError):
        JiraTarget(target="jira", site=site, project="CR", email="a@b.ch", token="x")


# ── Flow ─────────────────────────────────────────────────────────────────────


class FakeSession:
    def __init__(self) -> None:
        self.case: Case | None = None

    def add(self, case: Case) -> None:
        case.id = case.id or uuid4()
        case.status = case.status or "clarify"
        self.case = case

    async def get(self, _model, _id, **_):
        return self.case

    async def flush(self) -> None:
        pass


@pytest.fixture
def flow(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def fake_skill(skill, inputs, *, top_k=6):
        calls.append((skill, inputs))
        return f"OUT {skill}"

    async def fake_json(self, skill, inputs, lang):
        calls.append((skill, inputs))
        return json.dumps(BACKLOG.model_dump())

    monkeypatch.setattr(case_service, "run_skill_isolated", fake_skill)
    monkeypatch.setattr(case_service.ConsultingService, "structure_json", fake_json)
    return SimpleNamespace(service=CaseService(FakeSession()), calls=calls)


async def test_flow_needs_both_approvals(flow):
    service = flow.service
    case = await service.create("change_request", "Upload", "Kunden sollen Dokumente hochladen", "Portal mit Login")
    assert flow.calls[0][0] == "consulting.change-impact"
    with pytest.raises(WrongStep):
        await service.approve_backlog(case.id)
    with pytest.raises(WrongStep):
        await service.hand_over(case.id, GITHUB)

    await service.answer(case.id, "Nur PDF")
    assert case.rounds[0]["answers"] == "Nur PDF" and case.business_case

    await service.approve_scope(case.id)
    assert case.status == "backlog" and case.scope_approved_at
    skill, inputs = flow.calls[-1]
    assert skill == "consulting.structure-backlog"
    assert inputs["kind"] == "change_request" and inputs["answers"] == "Nur PDF"
    with pytest.raises(WrongStep):
        await service.answer(case.id, "zu spät")

    await service.save_backlog(case.id, Backlog.model_validate(_raw(_story("S1", benefit=""))))
    with pytest.raises(WrongStep):
        await service.approve_backlog(case.id)
    await service.save_backlog(case.id, Backlog.model_validate(_raw(_story("S1"))))
    await service.approve_backlog(case.id)
    assert case.status == "approved" and case.backlog_approved_at
    with pytest.raises(WrongStep):
        await service.save_backlog(case.id, BACKLOG)

    case.created_at = case.updated_at = case.scope_approved_at
    detail = _detail(case)
    assert detail.acceptance.unchanged == 1 and detail.acceptance.removed == 1
    report = case_report(case)
    assert "## Backlog" in report and "##### Story S1: Story S1" in report
    assert "geprüft und freigegeben" in report


async def test_new_project_starts_with_the_problem(flow):
    await flow.service.create("new_project", "Portal", "Wir brauchen ein Portal für unsere Kunden", "")
    assert flow.calls[0][0] == "consulting.structure-business-problem"


async def test_unusable_backlog_leaves_the_case_where_it_was(flow, monkeypatch):
    case = await flow.service.create("new_project", "Portal", "Wir brauchen ein Portal", "")

    async def cut_off(self, *_):
        return '{"epics": [{"id": "E1", "ti'

    monkeypatch.setattr(case_service.ConsultingService, "structure_json", cut_off)
    with pytest.raises(ValueError):
        await flow.service.approve_scope(case.id)
    assert case.status == "clarify" and case.scope_approved_at is None and case.backlog is None


@pytest.mark.parametrize("body", [
    {"kind": "change_request", "title": "T", "request": "R"},  # system description missing
    {"kind": "new_project", "title": " ", "request": "R"},
    {"kind": "other", "title": "T", "request": "R"},
])
def test_create_rejects_incomplete_input(body):
    app.dependency_overrides[get_engagement_session] = lambda: None
    try:
        with TestClient(app) as client:
            assert client.post("/api/v1/consulting/cases", json=body).status_code == 422
    finally:
        app.dependency_overrides.clear()
