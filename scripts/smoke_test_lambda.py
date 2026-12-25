#!/usr/bin/env python3
"""
Smoke test of the deployed Lambda: the app starts, the database answers, and one framework
question gets an answer with sources (embedding + chat model, costs well under a cent).

Invokes the function directly with an API Gateway event. The JWT check sits in API Gateway,
so no login is needed; the caller needs lambda:InvokeFunction.

    uv run python scripts/smoke_test_lambda.py

Prints only pass/fail and the HTTP status: this repository is public, and so are its workflow logs.
"""

import json
import sys

import boto3
from botocore.config import Config

REGION = "eu-central-1"
FUNCTION_NAME = "ai-consulting-api"
QUESTION = "What is a functional requirement?"


def query_event(question: str) -> dict:
    path = "/api/v1/consulting/query"
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"content-type": "application/json", "host": "smoke-test"},
        "requestContext": {
            "http": {"method": "POST", "path": path, "protocol": "HTTP/1.1", "sourceIp": "127.0.0.1"},
            "stage": "$default",
        },
        "body": json.dumps({"question": question}),
        "isBase64Encoded": False,
    }


def check_health(result: dict) -> bool:
    return result.get("status") == "ok"


def check_database(result: dict) -> bool:
    return result.get("documents_by_app", {}).get("consulting", 0) > 0


def check_answer(result: dict) -> bool:
    if result.get("statusCode") != 200:
        return False
    body = json.loads(result["body"])
    return bool(body.get("answer", "").strip()) and bool(body.get("sources"))


def main() -> int:
    # One attempt only: a retry after a read timeout would call the LLM again.
    client = boto3.client(
        "lambda", region_name=REGION, config=Config(read_timeout=130, retries={"total_max_attempts": 1})
    )
    checks = [
        ("app starts", {"action": "health"}, check_health),
        ("database", {"action": "status"}, check_database),
        ("framework question", query_event(QUESTION), check_answer),
    ]
    for name, payload, passed in checks:
        resp = client.invoke(FunctionName=FUNCTION_NAME, Payload=json.dumps(payload).encode())
        result = json.loads(resp["Payload"].read())
        ok = "FunctionError" not in resp and passed(result)
        reason = resp.get("FunctionError") or f"HTTP {result.get('statusCode', '-')}"
        print(f"{name}: {'ok' if ok else f'FAILED ({reason}, details in CloudWatch)'}")
        if not ok:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
