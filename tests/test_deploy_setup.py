"""OIDC deploy role, workflows and Lambda smoke test: who may deploy, what the role may do."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from aiplatform.storage import database
from apps.consulting_api import lambda_handler
from apps.consulting_api.main import app
from mangum import Mangum
from scripts import setup_github_oidc as oidc
from scripts import smoke_test_lambda as smoke

ACCOUNT = "123456789012"
WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def _distribution(origin: str) -> MagicMock:
    cloudfront = MagicMock()
    cloudfront.get_paginator.return_value.paginate.return_value = [{"DistributionList": {"Items": [
        {"Id": "OTHER", "Aliases": {"Quantity": 0}, "Origins": {"Items": []}},
        {"Id": "UI", "Aliases": {"Items": [oidc.UI_DOMAIN]}, "Origins": {"Items": [{"DomainName": origin}]}},
    ]}}]
    return cloudfront


def test_trust_is_limited_to_main_of_this_repository():
    condition = oidc.trust_policy(ACCOUNT)["Statement"][0]["Condition"]
    assert condition == {"StringEquals": {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        "token.actions.githubusercontent.com:sub":
            "repo:Lu13aws/ai-consulting-accelerator-project:ref:refs/heads/main",
    }}


def test_deploy_role_cannot_change_iam_secrets_or_configuration():
    statements = oidc.deploy_policy(ACCOUNT, "api1", "DIST")["Statement"]
    actions = {a for s in statements for a in ([s["Action"]] if isinstance(s["Action"], str) else s["Action"])}
    assert not any(a.startswith(("iam:", "secretsmanager:", "kms:")) or "*" in a for a in actions)
    assert "lambda:UpdateFunctionConfiguration" not in actions
    unscoped = {s["Action"] for s in statements if s["Resource"] == "*"}
    assert unscoped == {"ecr:GetAuthorizationToken", "cloudfront:ListDistributions"}


def test_find_distribution_accepts_the_website_endpoint_origin():
    origin = f"{oidc.UI_BUCKET}.s3-website.eu-central-1.amazonaws.com"
    assert oidc.find_distribution(_distribution(origin)) == "UI"
    with pytest.raises(SystemExit):
        oidc.find_distribution(_distribution("other-bucket.s3.amazonaws.com"))


@pytest.mark.parametrize("name", ["deploy-api.yml", "deploy-ui.yml", "quality-check.yml"])
def test_deploys_are_manual_and_use_no_stored_keys(name):
    workflow = (WORKFLOWS / name).read_text()
    assert "workflow_dispatch:" in workflow
    assert "push:" not in workflow and "pull_request" not in workflow
    assert "AWS_ACCESS_KEY_ID" not in workflow


def test_smoke_event_reaches_the_query_route():
    # An empty question is rejected by the route's own validation, before database and LLM.
    result = Mangum(app, lifespan="off")(smoke.query_event(""), MagicMock())
    assert result["statusCode"] == 422
    assert "question" in result["body"]


def test_smoke_answer_needs_text_and_sources():
    def response(status, **body):
        return {"statusCode": status, "body": json.dumps(body)}

    assert smoke.check_answer(response(200, answer="A.", sources=[{"chunk_id": "1"}]))
    assert not smoke.check_answer(response(200, answer="A.", sources=[]))
    assert not smoke.check_answer(response(200, answer=" ", sources=[{"chunk_id": "1"}]))
    assert not smoke.check_answer(response(500, detail="error"))


@pytest.mark.parametrize("fails", [False, True])
def test_maintenance_action_leaves_no_connections_for_the_next_request(monkeypatch, fails):
    engine = MagicMock(dispose=AsyncMock())
    monkeypatch.setattr(database, "engine", engine)

    async def action():
        assert engine.dispose.await_args_list == [call(close=False)]
        if fails:
            raise ValueError
        return "done"

    if fails:
        with pytest.raises(ValueError):
            lambda_handler._run_action(action())
    else:
        assert lambda_handler._run_action(action()) == "done"
    assert engine.dispose.await_args_list == [call(close=False), call()]
