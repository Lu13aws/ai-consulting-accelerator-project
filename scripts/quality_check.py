#!/usr/bin/env python3
"""
Quality check of the LIVE engagement flow with one fixed, invented case (a fiduciary office
deciding on an AI offer): discovery, one answer round, conclusion, all downstream steps.

Prints the duration of every step, rule-based checks and the full report, then deletes the
engagement again. Complements scripts/eval.py, which tests single skills on a local setup.

    uv run python scripts/quality_check.py     # needs lambda:InvokeFunction, costs a few cents

Run it before and after a prompt or model change. The case is invented, so its report may
appear in the public workflow log. Never put a real client's text here.
"""

import json
import re
import sys
import time

import boto3
from apps.consulting_api.services.eval_checks import (
    CheckResult,
    check_language,
    check_method_sources,
    check_must_share,
    check_raci,
)
from botocore.config import Config

REGION = "eu-central-1"
FUNCTION_NAME = "ai-consulting-api"
BASE = "/api/v1/consulting/engagements"
API_GATEWAY_LIMIT = 30  # seconds; a slower step fails in the browser

SITUATION = """\
Ein Treuhandbüro in der Ostschweiz mit 14 Mitarbeitenden betreut rund 220 KMU-Mandate (Buchhaltung, Lohn, MWST, Steuern). Belege kommen per Post, Mail und als Handyfoto. Drei Sachbearbeitende erfassen sie von Hand in der Buchhaltungssoftware. In den Monaten der MWST-Abrechnung fallen regelmässig Überstunden an, und Kunden warten oft über eine Woche auf Rückfragen.

Ein Softwareanbieter hat eine KI-Lösung für die automatische Belegerfassung offeriert: CHF 28'000 Einführung und CHF 1'200 pro Monat. Er verspricht 70 % weniger Erfassungsaufwand. Die Geschäftsleitung ist interessiert, kann das Angebot aber nicht beurteilen. Zwei langjährige Mitarbeitende sind skeptisch. Unklar ist auch, wo die Kundendaten verarbeitet werden.

Die Geschäftsleitung will bis Ende März entscheiden, ob sie das Angebot annimmt."""

ANSWERS = """\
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


def run_checks(engagement: dict, report: str) -> list[CheckResult]:
    case = engagement["extras"].get("business_case", "")
    first_year, effort = "42'400" in case.replace("’", "'"), "200" in case and "300" in case
    return [
        check_language(report, "de"),
        CheckResult("effort", effort, "business case has 200–300 h per month"),
        CheckResult("first_year_cost", first_year, "business case has CHF 42'400"),
        # 42'400 / 12 / 60 per hour = 59 h, i.e. 20 to 29 % of today's 200 to 300 h
        CheckResult(
            "break_even",
            all(re.search(rf"\b{p}([.,]\d+)? ?(%|–|-|bis)", case) for p in ("(19|20)", "(29|30)")),
            "break-even at about 20 to 30 % of today's effort",
        ),
        CheckResult("number_style", "6.000" not in report and "40.000" not in report, "Swiss separators kept"),
        check_method_sources(report),
        check_raci(engagement["extras"]["stakeholders"]),
        check_must_share(engagement["extras"]["roadmap"]),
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


def main() -> int:
    api = LiveApi()
    slow = []

    def step(name: str, path: str, body: dict) -> dict:
        start = time.monotonic()
        result = json.loads(api.call("POST", path, body))
        seconds = time.monotonic() - start
        if seconds > API_GATEWAY_LIMIT:
            slow.append(name)
        print(f"{name:<14} {seconds:5.1f} s", flush=True)
        return result

    engagement = step("create", BASE, {"input": SITUATION})
    path = f"{BASE}/{engagement['id']}"
    try:
        step("answer", f"{path}/answer", {"answers": ANSWERS})
        step("conclude", f"{path}/conclude", {})
        for tool in ("knowledge", "roadmap", "stakeholders"):
            engagement = step(tool, f"{path}/generate", {"tool": tool})
        report = api.call("GET", f"{path}/report", query="format=md")
    finally:
        api.call("DELETE", path)

    checks = run_checks(engagement, report)
    checks += single_skill_checks(api)
    checks.append(CheckResult("duration", not slow, f"over {API_GATEWAY_LIMIT} s: {slow or 'none'}"))
    print()
    for c in checks:
        print(f"{'PASS' if c.passed else 'FAIL'} {c.name:<16} {c.detail}")
        if not c.passed:
            print(f"::warning title=Quality check::{c.name}: {c.detail}")
    print(f"\n{'=' * 80}\n{report}")
    # A finding is a warning, not a failed run: model output varies, and GitHub mails failures.
    # Technical errors still end the run with an error.
    return 0


if __name__ == "__main__":
    sys.exit(main())
