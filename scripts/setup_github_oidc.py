#!/usr/bin/env python3
"""
Let GitHub Actions deploy the consulting API and UI without stored AWS keys (OIDC).

GitHub gets a short-lived token per workflow run and exchanges it for temporary credentials
of the role below. Needs only Python and boto3, so it runs in AWS CloudShell with an admin login:

    python3 setup_github_oidc.py --dry-run   # print what would be created
    python3 setup_github_oidc.py             # create or update

Re-running is safe: an existing provider, role and policy are updated, not duplicated.

What this creates:
  - IAM OIDC provider token.actions.githubusercontent.com (shared, only if missing)
  - IAM role ai-consulting-github-deploy
      trust  : only workflows of this repository running on branch main
      rights : push to the ECR repo ai-consulting-api, update the code of and invoke the Lambda
               ai-consulting-api, write the UI bucket, invalidate its CloudFront distribution,
               read the API endpoint and Cognito client id (UI build settings).
               No IAM, no Secrets Manager, no function configuration changes.
  - Inline policy read-app-secrets on the role the Lambda already runs with:
      aiplatform reads the secret ai-platform/app-secrets on every cold start. Without this
      right a newly built image fails at import. The image live before does not need it.

Used by .github/workflows/deploy-api.yml and deploy-ui.yml (role ARN as repository secret
AWS_DEPLOY_ROLE_ARN).

Undo:
    aws iam delete-role-policy --role-name ai-consulting-github-deploy --policy-name deploy-consulting
    aws iam delete-role --role-name ai-consulting-github-deploy
    aws iam delete-role-policy --role-name ai-consulting-lambda-role --policy-name read-app-secrets
      (the last one only after going back to an image that does not read the secret)
"""

import argparse
import json

import boto3

REGION = "eu-central-1"
GITHUB_REPO = "Lu13aws/ai-consulting-accelerator-project"
BRANCH = "main"
PROVIDER_HOST = "token.actions.githubusercontent.com"
# AWS validates GitHub's certificate itself today; the API still accepts a thumbprint list.
PROVIDER_THUMBPRINT = "6938fd4d98bab03faadb97b34396831e3780aea1"

ROLE_NAME = "ai-consulting-github-deploy"
POLICY_NAME = "deploy-consulting"
FUNCTION_NAME = "ai-consulting-api"
ECR_REPO = "ai-consulting-api"
API_NAME = "ai-consulting-api"
UI_BUCKET = "ai-consulting-ui"
UI_DOMAIN = "consulting.bridging-data.com"
APP_SECRET_NAME = "ai-platform/app-secrets"
RUNTIME_POLICY_NAME = "read-app-secrets"


def trust_policy(account_id: str) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Federated": f"arn:aws:iam::{account_id}:oidc-provider/{PROVIDER_HOST}"},
            "Action": "sts:AssumeRoleWithWebIdentity",
            "Condition": {
                "StringEquals": {
                    f"{PROVIDER_HOST}:aud": "sts.amazonaws.com",
                    f"{PROVIDER_HOST}:sub": f"repo:{GITHUB_REPO}:ref:refs/heads/{BRANCH}",
                },
            },
        }],
    }


def deploy_policy(account_id: str, api_id: str, distribution_id: str) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Sid": "EcrLogin", "Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
            {
                "Sid": "EcrPush",
                "Effect": "Allow",
                "Action": [
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:BatchGetImage",
                    "ecr:CompleteLayerUpload",
                    "ecr:DescribeImages",
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:InitiateLayerUpload",
                    "ecr:PutImage",
                    "ecr:UploadLayerPart",
                ],
                "Resource": f"arn:aws:ecr:{REGION}:{account_id}:repository/{ECR_REPO}",
            },
            {
                "Sid": "LambdaCode",
                "Effect": "Allow",
                "Action": [
                    "lambda:GetFunction",
                    "lambda:GetFunctionConfiguration",
                    "lambda:InvokeFunction",
                    "lambda:UpdateFunctionCode",
                ],
                "Resource": f"arn:aws:lambda:{REGION}:{account_id}:function:{FUNCTION_NAME}",
            },
            {
                "Sid": "ReadUiBuildSettings",
                "Effect": "Allow",
                "Action": "apigateway:GET",
                "Resource": [
                    f"arn:aws:apigateway:{REGION}::/apis",
                    f"arn:aws:apigateway:{REGION}::/apis/{api_id}/authorizers",
                ],
            },
            # Finds the distribution by its domain; AWS does not scope this action.
            {"Sid": "FindDistribution", "Effect": "Allow", "Action": "cloudfront:ListDistributions", "Resource": "*"},
            {
                "Sid": "InvalidateCache",
                "Effect": "Allow",
                "Action": "cloudfront:CreateInvalidation",
                "Resource": f"arn:aws:cloudfront::{account_id}:distribution/{distribution_id}",
            },
            {
                "Sid": "ListBucket",
                "Effect": "Allow",
                "Action": "s3:ListBucket",
                "Resource": f"arn:aws:s3:::{UI_BUCKET}",
            },
            {
                "Sid": "WriteObjects",
                "Effect": "Allow",
                "Action": ["s3:PutObject", "s3:DeleteObject"],
                "Resource": f"arn:aws:s3:::{UI_BUCKET}/*",
            },
        ],
    }


def runtime_secret_policy(secret_arn: str) -> dict:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": "secretsmanager:GetSecretValue", "Resource": secret_arn}
        ],
    }


def find_api(apigw) -> str:
    ids = [a["ApiId"] for a in apigw.get_apis(MaxResults="100")["Items"] if a["Name"] == API_NAME]
    if len(ids) != 1:
        raise SystemExit(f"ERROR: expected one API named {API_NAME}, found {len(ids)}")
    return ids[0]


def find_distribution(cloudfront) -> str:
    """Id of the distribution serving UI_DOMAIN; stops if it does not read from UI_BUCKET."""
    for page in cloudfront.get_paginator("list_distributions").paginate():
        for dist in page["DistributionList"].get("Items", []):
            if UI_DOMAIN not in dist["Aliases"].get("Items", []):
                continue
            origins = [o["DomainName"] for o in dist["Origins"]["Items"]]
            if not any(o.startswith(f"{UI_BUCKET}.s3") for o in origins):
                raise SystemExit(f"ERROR: {UI_DOMAIN} is not served from the bucket {UI_BUCKET}")
            return dist["Id"]
    raise SystemExit(f"ERROR: no CloudFront distribution with the alias {UI_DOMAIN}")


def ensure_provider(iam, account_id: str) -> None:
    arn = f"arn:aws:iam::{account_id}:oidc-provider/{PROVIDER_HOST}"
    try:
        iam.get_open_id_connect_provider(OpenIDConnectProviderArn=arn)
        print("  [ok] OIDC provider exists")
    except iam.exceptions.NoSuchEntityException:
        iam.create_open_id_connect_provider(
            Url=f"https://{PROVIDER_HOST}",
            ClientIDList=["sts.amazonaws.com"],
            ThumbprintList=[PROVIDER_THUMBPRINT],
        )
        print("  [ok] OIDC provider created")


def ensure_role(iam, trust: dict, policy: dict) -> str:
    try:
        role = iam.get_role(RoleName=ROLE_NAME)["Role"]
        iam.update_assume_role_policy(RoleName=ROLE_NAME, PolicyDocument=json.dumps(trust))
        print(f"  [ok] role '{ROLE_NAME}' exists, trust policy updated")
    except iam.exceptions.NoSuchEntityException:
        role = iam.create_role(
            RoleName=ROLE_NAME,
            AssumeRolePolicyDocument=json.dumps(trust),
            Description=f"GitHub Actions deploy from {GITHUB_REPO}@{BRANCH} (OIDC, no stored keys)",
            MaxSessionDuration=3600,
        )["Role"]
        print(f"  [ok] role '{ROLE_NAME}' created")
    iam.put_role_policy(RoleName=ROLE_NAME, PolicyName=POLICY_NAME, PolicyDocument=json.dumps(policy))
    print(f"  [ok] inline policy '{POLICY_NAME}' set")
    return role["Arn"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print the policies, change nothing")
    args = parser.parse_args()

    # Look everything up first, so a wrong account or a missing resource stops before any change.
    account_id = boto3.client("sts").get_caller_identity()["Account"]
    config = boto3.client("lambda", region_name=REGION).get_function_configuration(FunctionName=FUNCTION_NAME)
    runtime_role = config["Role"].rsplit("/", 1)[-1]
    model = config.get("Environment", {}).get("Variables", {}).get("OPENAI_CHAT_MODEL", "not set")
    secret_arn = boto3.client("secretsmanager", region_name=REGION).describe_secret(
        SecretId=APP_SECRET_NAME
    )["ARN"]
    api_id = find_api(boto3.client("apigatewayv2", region_name=REGION))
    distribution_id = find_distribution(boto3.client("cloudfront"))

    trust = trust_policy(account_id)
    policy = deploy_policy(account_id, api_id, distribution_id)
    runtime_policy = runtime_secret_policy(secret_arn)
    print(f"Lambda {FUNCTION_NAME}: last change {config['LastModified']}, OPENAI_CHAT_MODEL = {model}")

    if args.dry_run:
        for title, document in (
            (f"Role {ROLE_NAME}, trust policy", trust),
            (f"Role {ROLE_NAME}, policy {POLICY_NAME}", policy),
            (f"Role {runtime_role}, policy {RUNTIME_POLICY_NAME}", runtime_policy),
        ):
            print(f"\n{title}:\n" + json.dumps(document, indent=2))
        print("\n[dry run] nothing changed")
        return

    iam = boto3.client("iam")
    ensure_provider(iam, account_id)
    role_arn = ensure_role(iam, trust, policy)
    iam.put_role_policy(
        RoleName=runtime_role, PolicyName=RUNTIME_POLICY_NAME, PolicyDocument=json.dumps(runtime_policy)
    )
    print(f"  [ok] '{runtime_role}' may read the secret {APP_SECRET_NAME}")
    print(f"""
Done. Save this value as repository secret AWS_DEPLOY_ROLE_ARN:

{role_arn}

https://github.com/{GITHUB_REPO}/settings/secrets/actions/new
""")


if __name__ == "__main__":
    main()
