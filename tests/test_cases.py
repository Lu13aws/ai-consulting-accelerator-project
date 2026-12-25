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
    tickets,
)
from apps.consulting_api.services.case_service import CaseService, WrongStep, case_report
from apps.consulting_api.services.handover import (
    GitHubTarget,
    HandoverError,
    JiraTarget,
    OpenTicket,
    hand_over,
    open_tickets,
)
from apps.consulting_api.services.ticket_match import read_matches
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
        self.comments: list[tuple[str, str]] = []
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
        if request.url.path.endswith("/comments"):
            self.comments.append((request.url.path.split("/")[-2], body["body"]))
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


# ── Comparison with open tickets ─────────────────────────────────────────────


def _open(number: int, title: str, level: str | None = "story") -> OpenTicket:
    return OpenTicket(
        key=f"#{number}", url=f"https://github.com/i/{number}", title=title, level=level,
        number=number, issue_id=100 + number,
    )


def _pairs(*pairs: tuple) -> str:
    return json.dumps({"matches": [dict(zip(("id", "ticket", "relation", "reason"), p, strict=False)) for p in pairs]})


async def test_github_reads_open_issues_page_by_page():
    pages = []

    def api(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        pages.append(page)
        assert request.method == "GET" and request.url.params["state"] == "open"
        issues = [
            {"number": page * 1000 + n, "id": n, "html_url": "u", "title": "T", "body": None, "labels": [{"name": "Story"}]}
            for n in range(100 if page == 1 else 1)
        ]
        if page == 2:
            issues.append(issues[0] | {"pull_request": {}})
        return httpx.Response(200, json=issues)

    found, more = await open_tickets(GITHUB, transport=httpx.MockTransport(api))
    assert pages == [1, 2] and len(found) == 101 and not more
    assert found[0].level == "story" and found[0].excerpt == ""


async def test_reading_stops_at_the_limit_and_says_so():
    issue = {"number": 1, "id": 1, "html_url": "u", "title": "T", "body": "B", "labels": []}
    api = httpx.MockTransport(lambda _: httpx.Response(200, json=[issue] * 100))
    found, more = await open_tickets(GITHUB, transport=api)
    assert len(found) == 300 and more and found[0].level is None


async def test_reading_explains_a_refusal():
    with pytest.raises(HandoverError, match="Zugangsdaten"):
        await open_tickets(GITHUB, transport=httpx.MockTransport(lambda _: httpx.Response(401)))


async def test_jira_reads_open_issues_without_subtasks():
    text = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Als Kundin"}]}]}

    def issue(key: str, **type_: object) -> dict:
        return {"key": key, "fields": {"summary": "T", "description": text, "issuetype": type_}}

    def api(request: httpx.Request) -> httpx.Response:
        assert request.url.params["jql"].startswith('project = "CR" AND statusCategory != Done')
        if "nextPageToken" not in request.url.params:
            return httpx.Response(200, json={"issues": [issue("CR-1", hierarchyLevel=1)], "nextPageToken": "n"})
        return httpx.Response(200, json={"issues": [
            issue("CR-2", hierarchyLevel=0), issue("CR-3", subtask=True, hierarchyLevel=-1),
        ]})

    found, more = await open_tickets(JIRA, transport=httpx.MockTransport(api))
    assert [(t.key, t.level, t.excerpt) for t in found] == [("CR-1", "epic", "Als Kundin"), ("CR-2", "story", "Als Kundin")]
    assert not more


def test_matches_accept_only_pairs_that_can_exist():
    new = tickets(BACKLOG, "de")
    existing = [_open(1, "Upload", "epic"), _open(2, "Anderes"), _open(3, "Ohne Label", None)]
    answer = _pairs(
        ("S1", "#2", "similar", "PDF fehlt"), ("S1", "#3", "same"),  # the closer one wins
        ("S2", "#99", "same"), ("S9", "#2", "same"), ("S2", "#1", "same"), ("S2", "#2", "equal"),
    )
    matches = read_matches(f"```json\n{answer}\n```", new, existing)
    assert {i: (m.ticket.key, m.relation) for i, m in matches.items()} == {
        "S1": ("#3", "same"),
        "E1": ("#1", "similar"),  # missed by the model, found by its title
    }


@pytest.mark.parametrize("answer", ["", "nichts", '{"matches": 1}', '{"matches": [', "{}"])
def test_matches_refuse_unusable_output(answer):
    with pytest.raises(ValueError):
        read_matches(answer, tickets(BACKLOG, "de"), [_open(1, "T")])


def _checked(choices: dict, *found: tuple[str, OpenTicket]) -> dict:
    matches = {i: {"relation": "similar", "ticket": t.model_dump(), "reason": ""} for i, t in found}
    return {"destination": "me/demo", "items": {}, "check": {"matches": matches}, "choices": choices}


async def test_github_uses_and_extends_open_issues():
    api = FakeGitHub()
    record = _checked(
        {"E1": "use", "F1": "create", "S1": "extend", "S2": "create"},
        ("E1", _open(50, "Upload", "epic")), ("F1", _open(51, "F", "feature")),
        ("S1", _open(52, "Hochladen")), ("S2", _open(53, "S")),
    )
    record = await hand_over(GITHUB, BACKLOG, "de", record, transport=httpx.MockTransport(api))
    assert record["done"]
    assert [i["title"] for i in api.issues] == ["Dokument Upload", "Story S2"]
    assert api.links == [("50", 101), ("1", 102)]  # the new feature under the open epic, S1 stays where it is
    assert [n for n, _ in api.comments] == ["52"] and "**Ergänzung: Story S1**" in api.comments[0][1]
    assert record["items"]["E1"]["reused"] == "use" and record["items"]["S1"]["key"] == "#52"


async def test_jira_uses_and_extends_open_issues():
    sent = []

    def api(request: httpx.Request) -> httpx.Response:
        sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(201, json={"key": "CR-9"})

    epic = _open(1, "Upload", "epic").model_copy(update={"key": "CR-1"})
    story = _open(2, "S").model_copy(update={"key": "CR-2"})
    record = _checked({"E1": "use", "S1": "extend"}, ("E1", epic), ("S1", story)) | {"destination": JIRA.destination}
    record = await hand_over(JIRA, BACKLOG, "de", record, transport=httpx.MockTransport(api))
    assert record["done"]
    assert [path for path, _ in sent] == ["/rest/api/3/issue/CR-2/comment", "/rest/api/3/issue"]
    assert sent[0][1]["body"]["type"] == "doc" and sent[1][1]["fields"]["parent"] == {"key": "CR-1"}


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


async def test_handover_needs_a_comparison_and_a_decision_for_every_match(flow, monkeypatch):
    service = flow.service
    case = await service.create("change_request", "Upload", "Dokumente hochladen", "Portal")
    await service.approve_scope(case.id)
    await service.approve_backlog(case.id)
    with pytest.raises(WrongStep, match="abgleichen"):
        await service.hand_over(case.id, GITHUB)

    async def fake_open(target):
        return [_open(7, "Hochladen")], False

    async def fake_match(self, skill, inputs, lang):
        assert skill == "consulting.match-tickets" and "#7" in inputs["open_tickets"]
        return _pairs(("S1", "#7", "same", "Gleich"))

    api, real = FakeGitHub(), case_service.hand_over
    monkeypatch.setattr(case_service, "open_tickets", fake_open)
    monkeypatch.setattr(case_service.ConsultingService, "structure_json", fake_match)
    monkeypatch.setattr(
        case_service, "hand_over", lambda *args: real(*args, transport=httpx.MockTransport(api))
    )
    await service.compare_tickets(case.id, GITHUB)
    assert case.handover["github"]["check"]["matches"]["S1"]["relation"] == "same"
    assert "secret" not in json.dumps(case.handover)
    with pytest.raises(WrongStep, match="S1"):
        await service.hand_over(case.id, GITHUB)
    with pytest.raises(WrongStep, match="abgleichen"):  # compared with another repository
        await service.hand_over(case.id, GITHUB.model_copy(update={"repository": "me/other"}))

    await service.hand_over(case.id, GITHUB.model_copy(update={"choices": {"S1": "use"}}))
    assert case.handover["github"]["done"] and len(api.issues) == 3

    # Nothing is left to create, so the next comparison costs no model call.
    monkeypatch.setattr(case_service.ConsultingService, "structure_json", None)
    await service.compare_tickets(case.id, GITHUB)
    assert case.handover["github"]["check"]["matches"] == {}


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
