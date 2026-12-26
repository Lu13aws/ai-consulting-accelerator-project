# Record of Processing Activities (ROPA)

**Regulation:** GDPR Art. 30 / Swiss DSG
**System:** AI Consulting Accelerator — private single-admin demo (consulting.bridging-data.com)
**Last updated:** July 2026; retention, storage and counts re-checked against the code and the AWS account on 2026-09-26 (see `CLAIMS_VERIFICATION.md`)

> This ROPA reflects a **portfolio demo**. By design it processes **no third-party personal data**:
> the corpus is public industry standards and the owner's own internal knowledge, and the only account
> is the single admin. Personal data would only enter if a user pastes it into a free-text input;
> before any real client engagement data is stored, the isolated engagement DB (gap G1) must be in
> place and a proper controller/processor agreement established.

---

## Controller Details

| Field | Value |
|---|---|
| Controller | bridging-data.com (sole operator) |
| Contact | <OWNER_EMAIL> |
| Hosting region | AWS eu-central-1 (Frankfurt) |
| Role | Controller for the demo; would become Processor if operated for a client (needs a DPA) |

---

## Processing Activity 1 — Framework Q&A (RAG)
| Field | Detail |
|---|---|
| Purpose | Answer questions grounded in indexed industry frameworks, with citations |
| Legal basis | Legitimate interest (own portfolio demo over public standards) |
| Data categories | Public framework text (IREB/BABOK/BPMN/… — no personal data); the user's free-text question |
| Data subjects | None by design (the admin is the only user) |
| Storage | `ai-platform-db-v2`, `app_name="consulting"` (documents/chunks/embeddings) — encrypted, VPC-private |
| Retention | Framework corpus permanent (re-ingested only on new standard versions); queries not persisted |
| Recipients / processors | OpenAI (query + chunks sent for embedding/inference) |

## Processing Activity 2 — Structuring Skills
| Field | Detail |
|---|---|
| Purpose | Turn free-text business context into framework-aligned drafts (21 named skills) |
| Legal basis | Legitimate interest (demo) |
| Data categories | User-entered business situation text (may contain personal data **if the user includes it**) |
| Data subjects | Whoever the user chooses to describe (admin-controlled; test data only today) |
| Storage | Not persisted for one-shot skills — request/response only; result returned to the browser |
| Retention | None (transient) |
| Recipients / processors | OpenAI (prompt sent for inference) |

## Processing Activity 3 — Engagements (multi-round discovery)
| Field | Detail |
|---|---|
| Purpose | Stateful discovery → analysis: initial input, rounds, requirements, assessment, downstream artifacts |
| Legal basis | Legitimate interest (demo); a real client engagement would require a DPA |
| Data categories | User-entered situation + answer text (free text — potentially personal/confidential if included) |
| Data subjects | Admin's test scenarios today; potentially client stakeholders if real data were entered |
| Storage | `consulting_engagements` table (JSONB `turns`/`extras`). **Currently in the shared `db-v2` — not isolated (gap G1); `CONSULTING_ENGAGEMENT_DB_URL` is not set in production (checked 2026-09-26).** Encrypted at rest, VPC-private |
| Retention | Kept until deleted via the lifecycle **delete** (GDPR Art. 17 erasure); no automated retention rule |
| Recipients / processors | OpenAI (round content sent for inference) |

## Processing Activity 3b — Cases (change request or new project to backlog)
| Field | Detail |
|---|---|
| Purpose | Request, answers, analysis, backlog, the record of created tickets, and open tickets of the target system that overlap |
| Legal basis | Legitimate interest (demo, invented cases only) |
| Data categories | User-entered free text; no access keys (GitHub/Jira tokens are used for the request and not stored) |
| Data subjects | None intended; whoever the user describes |
| Storage | `consulting_cases` table, same database as the engagements (**shared, gap G1**) |
| Retention | Kept until deleted in the UI; tickets already created stay in the target system |
| Recipients / processors | OpenAI (inference, for the comparison also title and first 300 characters of up to 300 open tickets); GitHub or Atlassian only when the user starts a comparison or handover |

## Processing Activity 4 — Organizational Memory (skills & projects)
| Field | Detail |
|---|---|
| Purpose | Retrieve relevant existing internal knowledge as cited references (never invents) |
| Legal basis | Legitimate interest (own internal, non-confidential knowledge) |
| Data categories | Own toolkit skills + own project READMEs; may mention the owner's email as author metadata |
| Data subjects | The owner only |
| Storage | `ai-platform-db-v2`, `app_name="skills"` / `"projects"` — encrypted, VPC-private |
| Retention | Permanent; refreshed by re-ingest (SHA-256 dedup); no client data ever mixed in |
| Recipients / processors | OpenAI (embeddings + a one-line description generation) |

## Processing Activity 5 — Administrator account
| Field | Detail |
|---|---|
| Purpose | Sign-in of the single administrator (Cognito user pool, JWT) |
| Legal basis | Legitimate interest (access control of the own demo) |
| Data categories | E-mail address and user ID of the administrator |
| Data subjects | The owner only |
| Storage | Amazon Cognito, eu-central-1; self-registration is disabled, one account |
| Retention | Until the account is deleted by the owner |
| Recipients / processors | AWS only (not sent to OpenAI) |

## Processing Activity 6 — Usage figures of the model calls
| Field | Detail |
|---|---|
| Purpose | Show cost, duration and errors per step on the monitoring page of the AI platform |
| Legal basis | Legitimate interest (cost control of the own demo) |
| Data categories | Time, step, model, token counts, duration, error class. No prompt, answer, case or user |
| Data subjects | None |
| Storage | `chat_request_metrics` in `ai-platform-db-v2` — encrypted, VPC-private; the monitoring page shows totals only |
| Retention | 12 months, deleted by the CleanupAgent of the platform |
| Recipients / processors | AWS only |

---

## Sub-Processors

| Processor | Purpose | Location | Notes |
|---|---|---|---|
| OpenAI | Embeddings (`text-embedding-3-small`) + LLM inference (`gpt-6-luna`) | US | Receives query/prompt/chunk content at request time; API usage not used for training per OpenAI API terms |
| Amazon Web Services | Hosting (Lambda, API Gateway, RDS, S3, CloudFront, Cognito, Route 53, ECR, CloudWatch) | eu-central-1 (Frankfurt); CloudFront edge locations and Route 53 are global, the CloudFront certificate is in us-east-1 | Application data at rest stays in eu-central-1; encrypted |

---

## Data Subject Rights

| Right | Support |
|---|---|
| Erasure (Art. 17) | Engagement **delete** (cascades the record); framework/OM corpus is non-personal |
| Access (Art. 15) | Engagement list/detail + report export (md/docx/pdf) |
| Portability (Art. 20) | Report export covers engagement content |
| Object (Art. 21) | Not implemented — single-admin context |
| Rectification (Art. 16) | Re-run/edit the engagement input; SHA-256 dedup re-indexes changed source docs |

---

## Review Schedule

Review this ROPA when: a new processing activity or data source is added, a new sub-processor is
introduced, or **before** real client engagement data is first stored (which also requires closing
gap G1 — an isolated engagement DB — and a controller/processor agreement).
