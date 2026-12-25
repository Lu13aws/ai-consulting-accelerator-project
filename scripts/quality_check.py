#!/usr/bin/env python3
"""
Quality check of the LIVE flow with two fixed, invented cases: a change request (meter reading by
photo) and a new project (a fiduciary office with an AI offer). Each runs from the request to the
approved backlog; the handover is left out because it needs access to a ticket system.

Prints the duration of every step, rule-based checks and both reports, then deletes the cases
again. Complements scripts/eval.py, which tests single skills on a local setup.

    uv run python scripts/quality_check.py     # needs lambda:InvokeFunction, costs a few cents

Run it before and after a prompt or model change. The cases are invented, so their reports may
appear in the public workflow log. Never put a real client's text here.
"""

import json
import re
import sys
import time

import boto3
from apps.consulting_api.services.backlog import Backlog, Ticket, backlog_markdown
from apps.consulting_api.services.eval_checks import (
    CheckResult,
    check_language,
    check_method_sources,
    check_must_share,
)
from apps.consulting_api.services.handover import OpenTicket
from apps.consulting_api.services.ticket_match import match_inputs, read_matches
from botocore.config import Config

REGION = "eu-central-1"
FUNCTION_NAME = "ai-consulting-api"
BASE = "/api/v1/consulting/cases"
API_GATEWAY_LIMIT = 30  # seconds; past it the browser has to wait for the saved result

CHANGE_REQUEST = {
    "kind": "change_request",
    "title": "Zählerstand per Foto melden",
    "request": (
        "Kundinnen und Kunden sollen ihren Zählerstand im Kundenportal per Foto melden können, statt ihn von "
        "Hand einzutippen. Das Portal soll den Stand aus dem Foto lesen und zur Bestätigung anzeigen. Grund: "
        "Bei der Ablesung im Herbst sind viele gemeldete Werte falsch, meistens Zahlendreher."
    ),
    "context": (
        "Energieversorger mit rund 18'000 Zählern. Das Kundenportal ist eine Webanwendung mit Login und einem "
        "Formular mit Zählernummer, Stand und Datum. Eine Nachtverarbeitung übergibt die Werte an das "
        "Abrechnungssystem, das unplausible Werte in eine Liste für den Kundendienst schreibt."
    ),
}
CHANGE_ANSWERS = """\
- Pro Herbst sind rund 900 Werte falsch. Eine Korrektur dauert 8 Minuten.
- Fotos dürfen nur bis zur Rechnung gespeichert bleiben. Nur der Kundendienst darf sie sehen.
- Die Meldung von Hand muss weiterhin möglich sein.
- Die Plausibilitätsprüfung im Abrechnungssystem ändern wir nicht."""

PROJECT_REQUEST = """\
Ein Treuhandbüro in der Ostschweiz mit 14 Mitarbeitenden betreut rund 220 KMU-Mandate (Buchhaltung, Lohn, MWST, Steuern). Belege kommen per Post, Mail und als Handyfoto. Drei Sachbearbeitende erfassen sie von Hand in der Buchhaltungssoftware. In den Monaten der MWST-Abrechnung fallen regelmässig Überstunden an, und Kunden warten oft über eine Woche auf Rückfragen.

Ein Softwareanbieter hat eine KI-Lösung für die automatische Belegerfassung offeriert: CHF 28'000 Einführung und CHF 1'200 pro Monat. Er verspricht 70 % weniger Erfassungsaufwand. Die Geschäftsleitung ist interessiert, kann das Angebot aber nicht beurteilen. Zwei langjährige Mitarbeitende sind skeptisch. Unklar ist auch, wo die Kundendaten verarbeitet werden.

Die Geschäftsleitung will bis Ende März entscheiden, ob sie das Angebot annimmt."""

PROJECT_ANSWERS = """\
- Pro Monat fallen rund 6'000 Belege an, etwa 40 % davon auf Papier oder als Foto.
- Die Erfassung dauert im Schnitt 2 bis 3 Minuten pro Beleg. Das ist geschätzt, gemessen wurde es nie.
- Rückfragen entstehen vor allem, weil Belege fehlen oder unleserlich sind.
- Der Anbieter nennt als Beleg für die 70 % nur einen Referenzkunden aus dem Detailhandel.
- Zum Speicherort der Daten gibt es bisher nur die mündliche Aussage «in Europa».
- Das Budget für dieses Jahr liegt bei höchstens CHF 40'000.
- Eine Testphase wurde noch nicht besprochen."""


# (expected language, input): an English case, and a German one so short that it once passed as English.
SINGLE_SKILL_CASES = [
    ("en", "Three clerks enter 6,000 receipts per month by hand. Clients wait more than a week for answers. "
     "A vendor offers an AI solution, but it is unclear where the data is processed."),
    ("de", "Rechnungen werden manuell erfasst, Fehler passieren oft. Kunden warten lange."),
]

# Open tickets and new items on the same subject in different words, and two items nobody has yet.
OPEN_TICKETS = [
    ("#1", "epic", "Zählerstand per Foto melden", "Weniger falsche Werte bei der Herbstablesung."),
    ("#3", "story", "Foto des Zählers im Portal hochladen", "Als Kundin oder Kunde möchte ich ein Foto meines Zählers "
     "hochladen, damit ich den Stand nicht abtippen muss."),
    ("#4", "story", "Erkannten Stand bestätigen oder korrigieren", "Als Kundin oder Kunde möchte ich den erkannten "
     "Stand sehen und korrigieren, damit kein falscher Wert auf der Rechnung landet."),
    ("#8", "story", "Fotos nach Ablauf löschen", "Als Datenschutzverantwortliche möchte ich Fotos nach einer festen "
     "Frist löschen lassen, damit nur gespeichert ist, was wir brauchen."),
]
NEW_ITEMS = [
    ("E1", "epic", "Zählerstand mit der Kamera erfassen", "Weniger Zahlendreher bei der Ablesung im Herbst."),
    ("S1", "story", "Ein Bild für die Zählerstandsmeldung übermitteln", "Als Kundin möchte ich im Kundenportal ein "
     "Bild des Zählers übermitteln, damit ich nichts von Hand eintippen muss."),
    ("S2", "story", "Einen falsch gelesenen Zählerstand korrigieren", "Als Kundin möchte ich den gelesenen Wert "
     "ändern, damit der richtige Stand gemeldet wird."),
    ("S3", "story", "An die Ablesung erinnern", "Als Kundin möchte ich im Herbst eine Erinnerung per Mail erhalten, "
     "damit ich die Meldung nicht vergesse."),
    ("S4", "story", "Fotos nur dem Kundendienst zeigen", "Als Datenschutzverantwortlicher möchte ich den Zugriff auf "
     "Fotos beschränken, damit Unbefugte sie nicht sehen."),
]
EXPECTED_MATCHES = {"E1": "#1", "S1": "#3", "S2": "#4"}


class LiveApi:
    def __init__(self) -> None:
        # One attempt only: a retry would run (and pay for) the step again.
        config = Config(read_timeout=130, retries={"total_max_attempts": 1})
        self._client = boto3.client("lambda", region_name=REGION, config=config)

    def call(self, method: str, path: str, body: dict | None = None, query: str = "") -> str:
        event = {
            "version": "2.0",
            "routeKey": "$default",
            "rawPath": path,
            "rawQueryString": query,
            "headers": {"content-type": "application/json", "host": "quality-check"},
            "requestContext": {
                "http": {"method": method, "path": path, "protocol": "HTTP/1.1", "sourceIp": "127.0.0.1"},
                "stage": "$default",
            },
            "isBase64Encoded": False,
        }
        if body is not None:
            event["body"] = json.dumps(body)
        resp = self._client.invoke(FunctionName=FUNCTION_NAME, Payload=json.dumps(event).encode())
        result = json.loads(resp["Payload"].read())
        if "FunctionError" in resp or result.get("statusCode", 500) >= 300:
            raise SystemExit(f"{method} failed: HTTP {result.get('statusCode', '-')}, details in CloudWatch")
        return result.get("body") or ""


def backlog_checks(case: dict, report: str) -> list[CheckResult]:
    backlog = Backlog.model_validate(case["backlog"])
    stories = list(backlog.stories())
    questions = [c for s in stories for c in s.acceptance_criteria if c.endswith("?")]
    # Finds «damit den Stand nicht abtippen müssen». A rough test: a clause that starts with an object.
    infinitives = [s.benefit for s in stories if re.match(r"(den|einen|dem|die vorgegebene)\b", s.benefit)]
    articles = [s.role for s in stories if re.match(r"(ein|eine|der|die|das)\b", s.role)]
    assumed = [s.id for s in stories if s.assumption]
    return [
        check_language(report, "de"),
        check_method_sources(report, minimum=1),
        CheckResult("criteria", not questions, f"{len(questions)} acceptance criteria are questions"),
        CheckResult("story_sentence", not infinitives, f"benefit is no full clause: {infinitives or 'none'}"),
        CheckResult("role", not articles, f"role with an article: {articles or 'none'}"),
        CheckResult("assumptions", 2 * len(assumed) <= len(stories), f"marked as assumption: {assumed or 'none'}"),
        CheckResult("ready", not case["findings"], f"{len(stories)} stories, open: {case['findings'] or 'none'}"),
        CheckResult("story_count", 3 <= len(stories) <= 12, f"{len(stories)} stories, 3 to 12 expected"),
        check_must_share(backlog_markdown(backlog, "de")),
    ]


def change_request_checks(case: dict) -> list[CheckResult]:
    figures = case["business_case"].replace("’", "'")
    return [
        # 900 x 8 minutes = 7'200 minutes = 120 hours
        CheckResult("effort", bool(re.search(r"\b120\b", figures)), "business case has 120 h per reading"),
        CheckResult("one_epic", len(case["backlog"]["epics"]) == 1, "an increment needs one epic"),
    ]


def project_checks(case: dict) -> list[CheckResult]:
    figures = case["business_case"].replace("’", "'")
    return [
        CheckResult("effort", "200" in figures and "300" in figures, "business case has 200–300 h per month"),
        CheckResult("first_year_cost", "42'400" in figures, "business case has CHF 42'400"),
        # 42'400 / 12 / 60 per hour = 59 h, i.e. 20 to 29 % of today's 200 to 300 h
        CheckResult(
            "break_even",
            all(re.search(rf"\b{p}([.,]\d+)? ?(%|–|-|bis)", figures) for p in ("(19|20)", "(29|30)")),
            "break-even at about 20 to 30 % of today's effort",
        ),
        CheckResult("number_style", "6.000" not in figures and "40.000" not in figures, "Swiss separators kept"),
    ]


def single_skill_checks(api: LiveApi) -> list[CheckResult]:
    results = []
    for lang, text in SINGLE_SKILL_CASES:
        body = {"skill": "consulting.identify-risks", "inputs": {"context": text}}
        response = json.loads(api.call("POST", "/api/v1/consulting/run", body))
        language = check_language(response["artifact"], lang)
        results.append(CheckResult(f"language_{lang}", language.passed, language.detail))
        found = sorted({s["source_uri"].rsplit("/", 1)[-1] for s in response["sources"]})
        results.append(CheckResult(f"retrieval_{lang}", bool(found), f"found: {found}"))
    return results


def match_checks(api: LiveApi) -> list[CheckResult]:
    new = [Ticket(id=i, level=level, parent=None, title=title, intro=text) for i, level, title, text in NEW_ITEMS]
    existing = [OpenTicket(key=k, url="", level=level, title=t, excerpt=text) for k, level, t, text in OPEN_TICKETS]
    body = {"skill": "consulting.match-tickets", "inputs": match_inputs(new, existing), "top_k": 0}
    answer = json.loads(api.call("POST", "/api/v1/consulting/run", body))["artifact"]
    found = read_matches(answer, new, existing)
    for item, match in found.items():
        print(f"match {item} -> {match.ticket.key} {match.relation}: {match.reason}")
    pairs = {item: match.ticket.key for item, match in found.items()}
    missed = [i for i, key in EXPECTED_MATCHES.items() if pairs.get(i) != key]
    wrong = sorted(pairs.keys() - EXPECTED_MATCHES.keys())
    return [
        CheckResult("match_found", not missed, f"overlaps not found: {missed or 'none'}"),
        CheckResult("match_false", not wrong, f"matched without an overlap: {wrong or 'none'}"),
    ]


def run_case(api: LiveApi, new_case: dict, answers: str, slow: list[str]) -> tuple[dict, str]:
    """From the request to the approved backlog, or as far as the Definition of Ready allows."""

    def step(name: str, path: str, body: dict) -> dict:
        start = time.monotonic()
        result = json.loads(api.call("POST", path, body))
        seconds = time.monotonic() - start
        if seconds > API_GATEWAY_LIMIT:
            slow.append(f"{new_case['kind']} {name}")
        print(f"{new_case['kind']:<15} {name:<16} {seconds:5.1f} s", flush=True)
        return result

    case = step("create", BASE, new_case)
    path = f"{BASE}/{case['id']}"
    try:
        step("answers", f"{path}/answers", {"answers": answers})
        case = step("approve-scope", f"{path}/approve-scope", {})
        if not case["findings"]:
            case = step("approve-backlog", f"{path}/approve-backlog", {})
        report = api.call("GET", f"{path}/export", query="format=md")
    finally:
        api.call("DELETE", path)
    return case, report


def main() -> int:
    api = LiveApi()
    slow: list[str] = []
    project = {
        "kind": "new_project", "title": "Belegerfassung im Treuhandbüro", "request": PROJECT_REQUEST, "context": "",
    }
    change_case, change_report = run_case(api, CHANGE_REQUEST, CHANGE_ANSWERS, slow)
    project_case, project_report = run_case(api, project, PROJECT_ANSWERS, slow)

    groups = {
        "change request": backlog_checks(change_case, change_report) + change_request_checks(change_case),
        "new project": backlog_checks(project_case, project_report) + project_checks(project_case),
        "single skills": single_skill_checks(api),
        "open tickets": match_checks(api),
        "all": [CheckResult("duration", not slow, f"over {API_GATEWAY_LIMIT} s: {slow or 'none'}")],
    }
    for group, checks in groups.items():
        print(f"\n{group}")
        for c in checks:
            print(f"{'PASS' if c.passed else 'FAIL'} {c.name:<16} {c.detail}")
            if not c.passed:
                print(f"::warning title=Quality check::{group}, {c.name}: {c.detail}")
    for report in (change_report, project_report):
        print(f"\n{'=' * 80}\n{report}")
    # A finding is a warning, not a failed run: model output varies, and GitHub mails failures.
    # Technical errors still end the run with an error.
    return 0


if __name__ == "__main__":
    sys.exit(main())
