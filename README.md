# AI Consulting Accelerator

[![Tests](https://github.com/Lu13aws/ai-consulting-accelerator-project/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Lu13aws/ai-consulting-accelerator-project/actions/workflows/tests.yml)

> **Personal portfolio project.** Built and operated by one person on a personal AWS account as a hands-on reference for AI-assisted business analysis and requirements engineering. The compliance documents in [`/compliance`](compliance/) and [`research/compliance_mapping.md`](research/compliance_mapping.md) (NIST AI RMF, GDPR/DSG and AWS Well-Architected mappings, including coverage percentages) are **self-assessments**, not audits or certifications. Resource identifiers such as `<AWS_ACCOUNT_ID>` or `<API_ID>` are placeholders; replace them with your own values (see `.env.example` and [DEPLOY.md](DEPLOY.md)).
>
> **In 60 seconds:** a change request or a new project goes in, a reviewed backlog comes out. The AI clarifies what is affected and what is missing and drafts epics, features and user stories. A person approves the scope and then the backlog. Only after that are tickets created in GitHub or Jira. It runs as a **private single-admin deployment** (Cognito, no public sign-up), not as a public demo. It depends on the sibling repository [ai-platform-project-v1](https://github.com/Lu13aws/ai-platform-project-v1) (path dependency `../ai-platform-project-v1`), so both repositories must be cloned next to each other.

## One Flow, Two Approvals

| Step | Who | What happens |
|---|---|---|
| 1. Request | Person | Describes the change or the new project in free text |
| 2. Clarification | AI drafts | Impact analysis (change request) or problem definition (new project), open questions, and a business case from the figures given. Answers are worked in, as often as needed |
| **Approval 1** | **Person** | **Confirms what is in scope and what is not** |
| 3. Backlog | AI drafts, code checks | Epics, features and stories with acceptance criteria, priority, dependencies and the origin of each story. Fixed rules check the Definition of Ready |
| **Approval 2** | **Person** | **Edits, removes and approves. With open findings the server refuses** |
| 4. Handover | Code | GitHub issues linked as sub-issues, Jira epics and stories, or a file (CSV, Word, PDF, Markdown) |

What makes it more than a prompt:

- **The model never acts.** It returns drafts. Status changes, checks and tickets are plain, tested code.
- **No silent duplicates.** Before the handover the model compares the backlog with the open tickets of the target. For every overlap the person decides: use the existing ticket, extend it with a comment, or create a new one.
- **The handover can be repeated.** It records each created ticket, continues after an error or timeout and creates no ticket twice.
- **Access keys are not stored.** The GitHub or Jira token comes with the request and is neither saved nor logged on the server.
- **Usage is counted, content is not.** Each model call leaves its step, model, token count and duration on the monitoring page of the AI platform.
- **It measures itself.** After the approval the app shows the time from request to approval and how many drafted stories were kept unchanged.

Beside the flow there is one more page: questions about methods, answered from the indexed handbooks
(IREB, BABOK, BPMN, Scrum and others) with citations.

> Every output is an **AI-generated draft for human review**. Use invented cases only: cases are stored in
> the shared database (gap G1). See [CLAUDE.md](CLAUDE.md) for scope, principles and roadmap, and
> [DEPLOY.md](DEPLOY.md) for the deployment runbook.

### Setting up the ticket systems

**GitHub:** create a fine-grained personal access token for one repository with *Issues: Read and write*.
Every ticket gets the label `accelerator`. To collect them on a board, add an auto-add workflow with the
filter `is:issue label:accelerator` to a GitHub Project.

**Jira Cloud:** create an API token for the account. The project needs the issue types Epic and Story. A
feature becomes a label, because Jira has no level between epic and story by default.

---

## Project Structure

```
ai-consulting-accelerator-project/
├── apps/
│   ├── consulting_api/             # FastAPI backend
│   │   ├── main.py                 # app, CORS, idempotent schema bootstrap
│   │   ├── lambda_handler.py       # Mangum adapter + one-off {"action":"ingest"}
│   │   ├── api/
│   │   │   ├── routes.py           # generic /api/v1 routes (query, structure, skills, sources)
│   │   │   ├── consulting_routes.py# UI-facing /api/v1/consulting/* alias routes
│   │   │   ├── case_routes.py      # /api/v1/consulting/cases* (the flow: create/answers/approve/handover/export)
│   │   │   ├── engagement_routes.py# /api/v1/consulting/engagements* (create/answer/conclude/generate/report/lifecycle)
│   │   │   └── schemas.py          # Pydantic request/response models
│   │   ├── services/
│   │   │   ├── case_service.py     # the flow and its two approvals
│   │   │   ├── backlog.py          # backlog model, Definition of Ready, tickets, exports (no LLM)
│   │   │   ├── handover.py         # GitHub and Jira clients, resumable
│   │   │   ├── ticket_match.py     # Overlaps with open tickets: model input, checked output
│   │   │   ├── consulting_service.py  # query(), structure_artifact(), retrieve_knowledge(), derive_search_keywords()
│   │   │   ├── skills.py           # named/versioned structuring skill registry (by layer)
│   │   │   ├── patterns.py         # curated project-archetype catalog loader (Pattern Library)
│   │   │   ├── engagement_service.py  # multi-round discovery + hand-off + Organizational Memory step
│   │   │   ├── report_render.py    # engagement report → Markdown / Word (python-docx) / PDF (fpdf2)
│   │   │   └── eval_checks.py      # pure rule-based quality checks + judge-reply parsing
│   │   └── storage/
│   │       ├── engagement_db.py    # dedicated engine (CONSULTING_ENGAGEMENT_DB_URL — isolated DB)
│   │       ├── case_models.py      # Case ORM (rounds, draft, approved backlog, handover)
│   │       └── engagement_models.py# Engagement ORM (turns/extras JSONB, archived, assessment)
│   └── consulting_ui/              # Next.js UI in German, brand of bridging-data.com, static export
│       └── src/{app,components,lib}   # pages: / (request), /vorhaben (flow), /methodenfrage, /vorgehen
├── scripts/
│   ├── ingest_frameworks.py        # bulk .pdf/.html ingestion (dedup, language/category metadata)
│   ├── ingest_skills.py            # toolkit SKILL.md → store under app_name="skills" (Organizational Memory)
│   ├── ingest_reports_local.py     # S3 radar/competitor/regulatory reports → local store (app_name per type)
│   ├── ingest_projects_local.py    # project READMEs → app_name="projects" (LLM-seeded business description)
│   ├── refresh_memory.py           # one-command idempotent refresh of all memory sources
│   ├── eval.py                     # quality eval harness (golden cases + rule checks + opt-in LLM judge)
│   ├── deploy.py                   # Lambda container + API Gateway HTTP API (VPC, JWT)
│   ├── deploy_frontend.py          # build + ship UI to S3 + CloudFront
│   └── setup_consulting_cognito.py # (optional) Cognito demo pool
├── data/                           # framework PDFs (by category) + patterns/ (curated project archetypes)
├── compliance/                     # self-assessment docs: MODEL_CARD, ROPA, SECURITY_CONTROLS
├── research/                       # framework notes + compliance_mapping.md (NIST AI RMF / GDPR-DSG / AWS WA)
├── tests/                          # pytest: skills, ingestion helpers, API
├── infra/                          # vpc_config.json + deploy.env (both gitignored)
├── CLAUDE.md  DEPLOY.md  README.md
└── pyproject.toml                  # aiplatform installed editable via [tool.uv.sources]
```

---

## Architecture

| Layer | Technology |
|---|---|
| Backend API | FastAPI + Mangum (Python 3.12, `uv`) |
| Vector store | PostgreSQL + pgvector — local Docker for dev; shared `ai-platform-db-v2` (VPC-private) in prod |
| Embeddings | OpenAI `text-embedding-3-small` (1536-dim) |
| LLM | OpenAI `gpt-6-luna` (provider swappable via `aiplatform`) |
| Frontend | Next.js (App Router, TypeScript, Tailwind v4, lucide-react), static export |
| Reused platform code | `aiplatform`: loaders, chunker, embedder, vector store, LLM providers, ORM models, settings |
| Deployment (live, private single-admin) | Lambda container + API Gateway HTTP API (VPC, Cognito JWT) at consulting.bridging-data.com; S3 + CloudFront UI |

Documents from all apps share one schema (`documents` / `chunks` / `embeddings`), scoped by
`app_name`. Framework Q&A uses `app_name="consulting"`; the **Organizational Memory** (below)
reuses the same store under additional, independently-ingested `app_name`s (`skills`, `projects`,
`radar`, `competitor`, `regulatory`) — a cross-source index without any new infrastructure.

---

## Final Data Flow

**Ingestion (one-time / on framework updates):**

```
data/*.pdf  (and *.html)
→ scripts/ingest_frameworks.py        (recursive walk, SHA-256 dedup)
→ aiplatform PDF / HTML loader
→ Chunker                              (800-token chunks)
→ OpenAI text-embedding-3-small
→ pgvector: documents / chunks / embeddings   (app_name="consulting")
```

**Framework Q&A (RAG):**

```
User question  (UI /methodenfrage)
→ POST /api/v1/consulting/query
→ embed question (OpenAI)
→ pgvector cosine search               (scoped to app_name="consulting")
→ grounded prompt + retrieved chunks
→ LLM (gpt-6-luna)
→ cited answer + source panel
```

**Structuring & Discovery skills:**

```
User input  (API; the flow calls the skills it needs)
→ POST /api/v1/consulting/{structure/*, run, stakeholders}
→ named skill (skills registry) + server-side language detect (DE/EN lock)
→ retrieve framework passages          (the skill's method question in the input language)
→ LLM → structured Markdown artifact + sources + draft disclaimer
```

**The flow (`/vorhaben`):**

```
POST /cases                        change-impact or structure-business-problem, plus open-questions
→ POST /cases/{id}/answers         refine-analysis + open-questions + quantify-business-case (repeatable)
→ POST /cases/{id}/approve-scope   approval 1, then structure-backlog (JSON, validated)
→ PUT  /cases/{id}/backlog         edits by the person, checked against the Definition of Ready
→ POST /cases/{id}/approve-backlog approval 2, refused while findings are open
→ POST /cases/{id}/compare-tickets  reads up to 300 open tickets, then match-tickets proposes overlaps
→ POST /cases/{id}/handover        GitHub or Jira, refused while an overlap is undecided; up to 18 s per call,
                                   continues where it stopped
→ GET  /cases/{id}/export          csv | md | docx | pdf
```

API Gateway ends a request after 30 seconds while the Lambda finishes and saves the step. The UI then
looks for the saved result instead of reporting an error.

**Engagements (earlier flow, API only since 2026-12-25):**

```
Initial situation
→ POST /engagements                    create: analysis + hypotheses + open questions
→ POST /engagements/{id}/answer        repeatable round: Updated Findings (delta) + next, deeper questions
                                       (append-only JSONB `turns`; status=in_discovery)
→ POST /engagements/{id}/conclude      synthesis: classified requirements + consultant assessment
                                       (status=concluded)
→ POST /engagements/{id}/generate      hand-off: Roadmap / Stakeholder Analysis from the engagement
                                       context, attached under JSONB `extras` (one case file)
→ GET  /engagements/{id}/report        export everything as one file (?format=md|docx|pdf)
→ PATCH / DELETE /engagements/{id}     lifecycle: rename, archive (hidden by default), delete

Persisted via a DEDICATED engine (CONSULTING_ENGAGEMENT_DB_URL). In production that variable is **not set yet**,
so engagements currently live in the shared `db-v2` (gap G1); an isolated DB is required before any real
client data.
```

**Organizational Memory (cross-source references — "connect existing knowledge, never invent"):**

```
Sources → ingested into the shared store, one app_name each (internal, non-confidential only):
  scripts/ingest_skills.py          toolkit SKILL.md            → app_name="skills"
  scripts/ingest_projects_local.py  project READMEs             → app_name="projects"
  scripts/ingest_reports_local.py   S3 weekly reports (read-only) → "radar" / "competitor" / "regulatory"

Engagement "knowledge" step (consulting.relevant-knowledge):
  business context
  → derive_search_keywords()             distil business → technical keyword bag (bridge the vocabulary gap)
  → retrieve_knowledge([skills, projects, radar, competitor, regulatory], threshold 0.25)   per-source caps (4/1/1/1/1)
  → cited references to VALIDATE (skill:// , radar:// …) — never recommendations, "none found" if nothing fits
```

---

## Capabilities

The UI shows one flow. Behind it, and through the API, each capability is a named, versioned **skill** (single-shot, grounded, cited, language-faithful).

**21 skills** across three layers, invoked by name (not similarity):

| Layer | Tool | Endpoint |
|---|---|---|
| — | Framework Q&A (RAG) | `POST /api/v1/consulting/query` |
| Discovery | **Change impact** (affected areas, risks, proposed scope) | via cases / `run` |
| Discovery | Business Problem structurer | `POST /api/v1/consulting/structure/problem` |
| Discovery | Stakeholder analysis (RACI, influence/interest, comms) | `POST /api/v1/consulting/stakeholders` |
| Discovery | Risks · Assumptions · Open Questions · Hypotheses · Interview Guide | `POST /api/v1/consulting/run` (`{skill, inputs}`) |
| Discovery | **AI Readiness** (org readiness across data · tech · talent · process · governance) | `POST /run` (`consulting.assess-ai-readiness`) |
| Analysis | Requirements (classification + INVEST stories + quality flags) | `POST /api/v1/consulting/structure/requirements` |
| Analysis | Refine analysis (delta) · Consultant assessment (preliminary) | via engagements / `run` |
| Analysis | **Business case** (effort, cost, budget fit, break-even — from the customer's own figures, indicative) | via engagements `conclude` / `run` |
| Analysis | **Match patterns** (resembling project archetypes, to validate) · **Relevant knowledge** (cross-source references) | via engagements `generate` |
| Analysis | **Compliance maturity** (NIST AI RMF / GDPR-DSG / AWS WA Security + prioritized gap analysis) | `POST /api/v1/consulting/run` (`compliance.assess-maturity`) |
| Analysis | **AI Governance** (EU AI Act risk class + NIST AI RMF gaps — organisational, not technical) | `POST /run` (`consulting.assess-ai-governance`) |
| Delivery | **Structure backlog** (epics, features, stories as validated JSON) | via cases |
| Delivery | Roadmap + agile backlog | `POST /api/v1/consulting/structure/roadmap` |
| Delivery | **Value Articulation** (technical initiative → executive value narrative) | `POST /run` (`consulting.articulate-value`) |
| — | List skills (with layer) | `GET /api/v1/consulting/skills` |

**Engagements** tie the layers into one stateful case file: multi-round discovery →
conclude (synthesis) → generate downstream artifacts (Roadmap · Stakeholder Analysis ·
**Pattern Fit** · **Relevant Knowledge**) → export (`md`/`docx`/`pdf`) →
lifecycle (rename/archive/delete). See the Engagements + Organizational-Memory data-flow
blocks above; endpoints under `POST/GET/PATCH/DELETE /api/v1/consulting/engagements*`
(`generate` `tool` = roadmap | stakeholders | patterns | knowledge).

Since 2026-12-25 the UI no longer offers the single tools and the engagements. Their API routes and
stored data are unchanged.

**Compliance.** The platform both *offers* a compliance-maturity skill and *documents its own*
posture: `research/compliance_mapping.md` (evidence-based NIST AI RMF / GDPR-DSG / AWS WA Security
assessment) plus `compliance/{MODEL_CARD, ROPA, SECURITY_CONTROLS}.md`; `compliance/CLAIMS_VERIFICATION.md` records how each
statement was checked against the code and the AWS account. Honest posture — Demo-Ready;
the single hard gate before real client data is an isolated engagement DB (gap **G1**).

---

## Environment Setup

**Prerequisites:** Python 3.12, [`uv`](https://docs.astral.sh/uv/), Docker (local DB),
Node.js 20+ (UI), an OpenAI API key.

**1. Install dependencies** (resolves the editable `aiplatform` sibling dependency):

```bash
uv sync
```

**2. Local database.** `ai-platform-db-v2` is VPC-private and **not reachable from a
laptop** — use a local Docker pgvector for development:

```bash
# in the sibling platform repo (image: pgvector/pgvector:pg16, exposes localhost:5432)
cd ../ai-platform-project-v1 && docker compose up -d postgres
```

> The `documents` / `chunks` / `embeddings` tables are created automatically on first API
> startup (`main.py` runs an idempotent `Base.metadata.create_all`). The Docker volume
> persists data between runs.

**3. Configure `.env`** (copy `.env.example`, fill values — names only here):

```
APP_ENV, DATABASE_URL (postgresql+asyncpg://…), ALEMBIC_DATABASE_URL,
LLM_PROVIDER, OPENAI_API_KEY, OPENAI_CHAT_MODEL, OPENAI_EMBEDDING_MODEL,
MAX_CHUNKS_PER_DOC,
CONSULTING_ENGAGEMENT_DB_URL   # engagement persistence; falls back to DATABASE_URL (shared db-v2) when unset, which is the case in prod today (gap G1)
```

UI env (`apps/consulting_ui/.env.local`): `NEXT_PUBLIC_API_URL` (defaults to
`http://localhost:8000`).

**4. Run:**

```bash
# API
uv run uvicorn apps.consulting_api.main:app --port 8000          # http://localhost:8000/docs

# UI (separate terminal)
cd apps/consulting_ui && npm install && npm run dev               # http://localhost:3000

# tests / lint
uv run pytest -q
uv run ruff check apps/ scripts/ tests/

# quality eval harness (runs the real skills — costs ~cents; see below)
uv run python scripts/eval.py --dry-run                 # list golden cases, no LLM calls
uv run python scripts/eval.py                            # rule-based checks
uv run python scripts/eval.py --judge --judge-model gpt-4o   # + LLM content judge (advisory)
```

---

## Framework Ingestion

Ingests `.pdf` and `.html`/`.htm` files from `data/` into pgvector. SHA-256 dedup means
unchanged files are skipped and never re-embedded.

```bash
uv run python scripts/ingest_frameworks.py --dry-run             # preview only, no API/DB
uv run python scripts/ingest_frameworks.py --folder data/        # bulk
uv run python scripts/ingest_frameworks.py --file <path.pdf>     # single file / re-ingest
uv run python scripts/ingest_frameworks.py --limit 1             # cost control while testing
```

Each document is stored with `source_uri = framework://<category>/<stem>`,
`app_name="consulting"`, and `doc_metadata = {category, language, filename}`.
Full bulk ingest of the framework set costs roughly **$2–5** in embeddings (one time).

> Saved web pages (e.g. SAFe) only ingest if a complete `.html` file exists; asset-only
> `*_files/` folders are skipped.

---

## Quality Eval Harness

`scripts/eval.py` runs golden cases (DE + EN, **26** across the skills — incl. the newer
AI-readiness / value-articulation / AI-governance skills, each with an EN + DE case) through
the **real** skills and scores each output. It calls the LLM, so run it on demand (e.g. after a
prompt/version change), not in CI. Filter with `--only <ids>`; list with `--dry-run`.

**Rule-based checks** (`eval_checks.py` — pure, unit-tested): non-empty · language lock
(output language == input language) · disclaimer (the shared draft marker **or** a skill-specific
*"AI-generated … (review/validation/draft)"* notice) · structure (`##` or standalone `**bold**`
headers, a table, or a bulleted/numbered list) · required sections (EN — DE headings get
translated) · preliminary-framing caveats (bilingual; guards "AI assists, does not decide") ·
confidence ranking (hypotheses) · citation integrity (no `[n]` without a matching source).

**Opt-in `--judge`** adds an LLM-as-judge pass scoring **groundedness / relevance /
citation faithfulness** (1–5) — a soft, advisory signal (warns on <3, never gates the exit
code). Default judge = the configured model (~free); `--judge-model gpt-4o` is a stronger,
more critical judge (~$0.06/full run) for before/after comparisons. (The cheap judge is
lenient — it scored a draft groundedness 5 where gpt-4o scored it 2.)

---

## Organizational Memory & Pattern Library

Two features that surface *prior, internal* knowledge during an engagement — both grounded,
cited, framed as **references/hypotheses to validate**, never recommendations.

**Pattern Library** (`data/patterns/*.md`, skill `consulting.match-patterns`): a small, curated
set of project archetypes (Corporate Knowledge Hub, Enterprise Search, AI Document Processing) —
each with typical goals/stakeholders/risks/assumptions/**pitfalls**. On a concluded engagement it
names 0–2 *resembling* archetypes (with confidence) and lists commonly-observed items to validate.
Deliberately discovery-scoped (no architecture/tech) so it stays on the "assists, not prescribes"
side; surfaced late (after understanding) to avoid anchoring.

**Organizational Memory** (cross-source retrieval, skill `consulting.relevant-knowledge`): indexes
other internal sources into the same pgvector store under their own `app_name`, then retrieves the
relevant ones during an engagement as cited references:

- `scripts/ingest_skills.py` → toolkit `SKILL.md` under `app_name="skills"` (`skill://…`)
- `scripts/ingest_reports_local.py` → weekly reports read **read-only from S3**, ingested **locally**
  under `app_name` = `radar` / `competitor` / `regulatory` (`radar://…`) — never the prod RDS
- `scripts/ingest_projects_local.py` → project READMEs under `app_name="projects"` (`project://<slug>`) —
  surfaces a *resembling prior project* as a reference (one-line business `description` LLM-seeded as its own chunk)

**Closing the business↔technical vocabulary gap** (the key finding) uses two complementary, simple
signals — *no clever retrieval pipeline*:
1. **Capability metadata** — an optional one-line, business-language `description:` in a `SKILL.md`
   YAML frontmatter, embedded as its OWN chunk so a business query matches a technically-worded skill.
2. **Query-side keyword expansion** — `derive_search_keywords()` distils the long, diffuse business
   context into a focused technical keyword bag.

`retrieve_knowledge()` queries the sources **per-source with caps** (≈ skills 4, radar/competitor/
regulatory 1 each) so dense weekly reports don't crowd out the how-to skills; the 0.25 similarity
threshold gates irrelevant sources out (honest "no relevant prior knowledge found", no fabrication).

> **Confidentiality:** only internal, non-confidential knowledge enters the shared store. Client
> engagement data stays in the isolated engagement DB and is never mixed in. Adding a source later
> = one more `(app_name, cap)` entry; a knowledge graph is deferred until traversal queries demand it.

**Keeping it fresh.** All ingests are idempotent (SHA-256 dedup), so re-running only re-embeds
new/changed content. `scripts/refresh_memory.py` re-runs all sources in one command (skills,
reports `--latest`, projects). Real weekly automation is a deploy/prod concern — the platform
already runs the radar pipelines on a schedule and auto-indexes them; locally, run the refresh on
demand (or point Windows Task Scheduler at it). Retrieval is **embed-once**: each query text is
embedded a single time and run as one multi-`app_name` search, then capped per source.

---

## Data Source

Industry frameworks stored as PDFs under `data/`, grouped by category:

- **Requirements Engineering** — IREB CPRE Foundation/Advanced (DE/EN), Requirements
  Management, UML, RE management overview
- **Business Analysis** — BABOK v3, Nutzwertanalyse
- **Process Management** — BPMN handbook + conventions
- **Project Management** — HBR PM guide, Scrum, Fraunhofer roadmapping study, backlog refs
- **Governance** — EU AI Act, GDPR, NIST CSF / SP 800-61r2 / IR 8596, AWS Well-Architected

Frameworks are permanent reference material — re-ingest only when a new version of a
standard is published.

---

## Challenges & Fixes

### Shared RDS unreachable from local dev

**Symptom:** `getaddrinfo failed` when the ingestion/API tried to reach `ai-platform-db-v2`.

**Root cause:** the RDS instance is `PubliclyAccessible: false` (private VPC subnets) — its
endpoint has no public DNS record. The CLAUDE.md label "public RDS" was inaccurate.

**Fix:** local development uses a Docker pgvector container; production ingestion runs from
**inside the VPC** (a one-off Lambda `{"action":"ingest"}` after deploy).

### Cross-lingual output drift in structuring skills

**Symptom:** German input sometimes produced English output (and one English input produced
Spanish headings) in the structuring/discovery skills.

**Root cause:** the model was left to self-detect language; German grounding chunks and
English template category lists in the prompt biased the output to the wrong language.

**Fix:** detect the input language server-side (`de`/`en`), pass an explicit
`"Write the entire response in <language>."` instruction, and check the output: if it comes back in
the wrong language, the service asks once more. The search question is in the input language, so it
prefers handbooks in that language without excluding standards that exist only in the other one.

### Structuring skills hardly cited the frameworks

**Symptom:** engagement reports of about 5,500 words had 0 to 4 citations, all from one BPMN
handbook. English input got no sources at all. The quality check still passed.

**Root cause:** the search text contained the whole client description, so it found passages about a
similar business (receipts, invoices) instead of the method. Most hits were then removed by a language
filter. The check only objected to labels without a source list, never to a report without labels.

**Fix:** each skill has a `method_question` (DE/EN) that is searched on its own, the prompt asks for
citations of methods only, and `check_method_sources` fails when fewer than two documents are cited.

### UI rendered white with faint text

**Symptom:** after a theme change the app showed a white background with barely-readable text.

**Root cause:** a stale dev server / `.next` cache kept serving old CSS, and the original
theme depended on the browser `prefers-color-scheme`.

**Fix:** force dark via explicit classes (not media-query dependent), clear `.next`, restart
the dev server, hard-refresh the browser.

### Lambda image must bundle a sibling-repo dependency

**Symptom:** `aiplatform` is an editable local path dependency — not present in the Docker
build context.

**Root cause:** the consulting repo consumes `aiplatform` from `../ai-platform-project-v1`.

**Fix:** `scripts/deploy.py` stages a build context that copies the `aiplatform` source plus a
generated `requirements.lambda.txt` (third-party deps only); the Dockerfile pip-installs the
third-party deps and copies `aiplatform` onto the Lambda task root (mirrors the platform's
own Lambda build).

### Large PDFs exceeded the per-document chunk cap

**Symptom:** three large PDFs failed ingestion (`exceeding the limit of 500`).

**Root cause:** `MAX_CHUNKS_PER_DOC=500` (an aiplatform cost-control cap).

**Fix:** raised to `1000` via `.env` (covers the largest framework PDFs).

---

## Lessons Learned

- A "public" shared RDS in a private VPC is unreachable from a laptop — verify
  `PubliclyAccessible` before assuming local access; keep a local Docker DB for dev.
- LLM output language is fragile: never rely on the model to infer it — detect it
  deterministically, instruct it explicitly and check the output.
- Search for the knowledge a step needs, not with everything the user wrote.
- A check must fail when there is nothing to check.
- Browser/`.next` CSS caching masks theme changes — when "it still looks wrong", restart the
  dev server and hard-refresh before debugging the code.
- Most "agents" in a consulting product are really **skills** (single-shot structured output)
  — a named/versioned registry beats premature multi-agent infrastructure.
- Bump a skill's version whenever its prompt changes; treat prompts as versioned contracts.
- Store stored-document language at ingestion is unreliable from filenames — detect from
  content when it matters.

---

## Future Improvements

### Done since the MVP
- ✅ **Interview / Discovery mode (Phase 2)** — stateful, multi-round engagements (turns →
  conclude), context hand-off to Roadmap/Stakeholders, one-file report export (md/docx/pdf),
  lifecycle (rename/archive/delete), persisted via a dedicated engine.
- ✅ **Quality eval harness** — golden cases + rule checks + opt-in LLM-as-judge.
- ✅ **Pattern Library + Organizational Memory** — resembling-archetype matching, and cross-source
  references from skills + radar/competitor/regulatory (local; capability metadata + keyword bridge).

### Organizational Memory — next
- **Freshness/automation** of the report ingest (currently a manual `ingest_reports_local.py` run)
- A real **multi-`app_name` filter** in `VectorStore.search` (one query instead of N per source)
- **ADRs / project docs** as a further source (scattered across repos — needs a format/location decision)
- Capability `description` on more skills; a knowledge graph only if traversal queries demand it

### Delivery layer (Phase 3, high-caution)
- Architecture recommendation (grounded in AWS Well-Architected), effort/cost estimation and
  proposal generation — only with explicit confidence levels and "requires validation"

### Quality & ops
- **Deploy** the public demo (Lambda + API Gateway + S3/CloudFront) and a custom domain
- A **real isolated DB** for engagements in prod (the dedicated engine + env seam exist;
  it currently falls back to `DATABASE_URL` locally) + auth for confidential use
  (Cognito JWT scaffolding already exists)
- Expand the eval harness: more golden cases, an `engagement`-flow case (covers
  `refine-analysis`), and periodic `gpt-4o` judge baselines
- Content-based language tagging at ingestion (replace the filename heuristic)

---

## Project Progress

### 20260625

- Project scaffold: `pyproject.toml` wiring `aiplatform` as an editable `uv` source; structure, `.env`, `.gitignore`.
- Framework ingestion pipeline (`scripts/ingest_frameworks.py`); ingested the framework set (~5,380 chunks) into local pgvector.
- Consulting API: Framework Q&A (RAG + citations) and the first structuring skills (business problem, requirements, stakeholders, roadmap).
- pytest suite; Next.js demo UI (Q&A + structuring) with Cognito-gated auth.
- Deployment artifacts: `lambda_handler`, `Dockerfile.lambda`, `deploy.py`, `deploy_frontend.py`, `DEPLOY.md`; image build validated locally via the Lambda RIE.

### 20260626

**Rebuild UI as a platform-style app**
- Replaced the single-page UI with a dark sidebar app (Next.js, Tailwind, lucide-react) matching `platform.bridging-data.com`; removed auth for the public Phase-1 demo.

**Phase 1.5 — Discovery & Analysis depth**

**Observation**
The MVP behaved as a one-shot structuring tool; testing surfaced the need to investigate,
challenge assumptions and drive discovery.

**Solution**
Added a `layer` taxonomy (discovery/analysis/delivery); enriched the existing skills
(business-problem v1.3, requirements v1.3 with classification, stakeholders v1.2); added five
discovery skills (risks, assumptions, open-questions, hypotheses, interview-guide); a generic
`/api/v1/consulting/run` route; a Discovery UI page; locked output language server-side.

**Result**
Nine skills across three layers; 38 tests green; cross-lingual output drift fixed.

**Phase 2 — Engagements (stateful discovery) + quality**
- Stateful engagements: kickoff → **multi-round** answer loop (append-only `turns`, each round
  = delta-aware Updated Findings + next, deeper open questions) → **conclude** (classified
  requirements + a preliminary consultant assessment). Persisted via a dedicated engine
  (`CONSULTING_ENGAGEMENT_DB_URL`) — meant to be an isolated DB; not configured in production yet, so it falls back to the shared `db-v2` (gap G1).
- Added skills `refine-analysis` (delta) and `consultant-assessment` (preliminary); hardened
  prompts (hypotheses ranked by confidence, context-aware questions, goal/requirement/story split).
- **Context hand-off:** generate Roadmap / Stakeholder Analysis from an engagement's context,
  attached under JSONB `extras` — the engagement becomes one Discovery→Analysis→Delivery case file.
- **Report export:** `GET /engagements/{id}/report?format=md|docx|pdf` composes every artifact
  into one downloadable file (Word via python-docx, PDF via fpdf2 — both pure-Python/Lambda-safe).
- **Lifecycle:** rename / archive (hidden by default) / delete; fixed a CORS gap (PATCH/DELETE
  were blocked by the browser preflight).
- **Quality eval harness** (`scripts/eval.py`): 16 golden cases (DE/EN) × rule-based checks
  (language lock, disclaimer, structure, sections, preliminary-framing, confidence, citations)
  + opt-in LLM-as-judge (groundedness/relevance/citations; `--judge-model gpt-4o`).

**Result**
11 skills; the full Discovery → Analysis → Delivery workflow as a single engagement case file;
66 tests green; quality measurable on demand.

### 20260627

**Pattern Library + Organizational Memory**

**Observation**
Two senior-consultant behaviours were missing: recognising that a problem *resembles* prior project
types, and *connecting* it to existing internal knowledge — without inventing claims (no "experience
layer") and without anchoring early or prescribing solutions.

**Solution**
- **Pattern Library:** curated archetypes (`data/patterns/`) + `consulting.match-patterns` — 0–2
  resembling patterns to validate, discovery-scoped, surfaced late.
- **Organizational Memory:** `consulting.relevant-knowledge` + `retrieve_knowledge()` over additional
  `app_name`s. `ingest_skills.py` indexes all 66 toolkit skills; `ingest_reports_local.py` reads radar/
  competitor/regulatory reports read-only from S3 into the local store. Multi-`app_name` retrieval with
  per-source caps.
- **Vocabulary bridge (key finding):** business problems and technical skills embed in different
  regions, so retrieval gave false negatives. Fixed *deterministically* with capability metadata
  (one-line business `description:` frontmatter embedded as its own chunk) **plus** query-side
  `derive_search_keywords()` — complementary, no clever pipeline.

**Result**
13 skills; engagements now surface resembling patterns + cited references from skills and the three
radar sources (relevance-gated, "none found" when nothing fits); 70 tests green. All local —
deploy/freshness deferred.

### 20260628

**Organizational Memory — fifth source, leaner retrieval, freshness + layer-based UI**
- **Project knowledge** as a fifth source (`scripts/ingest_projects_local.py` → `app_name="projects"`):
  7 project READMEs, each with an LLM-seeded one-line business `description` embedded as its own chunk.
  A fitting engagement now surfaces a *resembling prior project* as a cited reference (e.g. a real-time
  problem → `project://maritime`).
- **Embed-once + multi-`app_name` retrieval:** `VectorStore.search` accepts an `app_name` list
  (`= ANY(...)`) and returns `app_name`; `retrieve_knowledge` embeds each query once and caps per
  source `(skills 4, projects/radar/competitor/regulatory 1)` — ~10 embeds/run → 2.
- **Freshness:** `scripts/refresh_memory.py` (one idempotent command for all sources); project ingest
  made truly idempotent (hash on README content, dedup before the LLM call). Scheduling = a deploy concern.
- **Layer-based UI:** sidebar reorganised to Dashboard · Framework Q&A · Discovery · Analysis · Delivery ·
  Engagements; the Structurer/Stakeholders pages folded into three layer pages via a shared `ToolTabs`.
- **Strategy:** critically reviewed and **recommended against** a separate Build-Agent platform (worse
  than Claude Code; value is templating, not an agent) — deploy the existing products next instead.

**Result**
5 Organizational-Memory sources, deterministic cross-source references, idempotent refresh, layer-based
navigation; 70 tests green. Still local — deploy is the next step.

### 20260701

**Deployed private (single-admin) + compliance**
- **Live:** private deploy at consulting.bridging-data.com — Cognito single-admin (no self-signup),
  API Gateway JWT authorizer, Lambda-in-VPC → shared `db-v2`, S3 + CloudFront, custom domain (wildcard
  ACM). 23/26 frameworks ingested (3 oversized PDFs skipped), 66 skills + 4 projects (3 of 7 project READMEs collide with platform copies; Organizational
  Memory) live.
- **Deploy hardening (found via end-to-end verification):** app owns CORS + a no-auth `OPTIONS`
  preflight route (the API-GW authorizer had blocked preflight → 401); warm-container asyncio fix
  (dispose the pool + run maintenance on a dedicated loop, so `asyncio.run` doesn't leave later Mangum
  requests without an event loop); per-file framework ingest to isolate oversized PDFs; engagement
  schema bootstrap DSN (`ssl`→`sslmode`).
- **Compliance skill** `compliance.assess-maturity` (14th skill, Analysis layer): NIST AI RMF /
  GDPR-DSG / AWS WA Security maturity + prioritized gap analysis; surfaced as a Dashboard tile + Analysis tab.
- **Self-assessment docs:** `research/compliance_mapping.md` (transparent ✅/⚠️/❌ scoring — NIST 78 % /
  GDPR 64 % / AWS WA 67 %) + `compliance/{MODEL_CARD, ROPA, SECURITY_CONTROLS}.md`. Honest posture:
  Demo-Ready; the single hard gate before real client data is an isolated engagement DB (gap G1).

**Result**
14 skills; live private demo verified end-to-end (auth, Q&A + citations, engagements, OM, export);
compliance posture documented; 72 tests green.

### 20260702

**Three advisory skills + eval coverage**
- Added `consulting.assess-ai-readiness` (discovery), `consulting.assess-ai-governance` (analysis) and
  `consulting.articulate-value` (delivery) — same `StructuringSkill` pattern; surfaced as Dashboard
  tiles + Discovery/Analysis/Delivery tabs; deployed (API + frontend).
- **Eval harness extended to 24 cases** (each new skill EN + DE, live-verified 6/6). Two harness checks
  generalised to fit the newer skills: `check_disclaimer` now accepts a skill-specific *"AI-generated
  … (review/validation/draft)"* notice (not only the shared marker); `check_structure` now counts a
  standalone `**bold**` header line and numbered lists as structure.

**Result**
17 skills; 3 new tools live in the UI; eval harness 24 cases (6/6 new pass live); 78 tests green.

---

### 20261225

**One flow instead of 17 tools**
- **Why:** the app had grown to 17 tools without one clear result, and the engagement report still had to
  be typed into a ticket system by hand.
- **What:** one flow for change requests and new projects with two approvals and a direct handover to
  GitHub or Jira. New skills `change-impact` and `structure-backlog`, `refine-analysis` v1.1 with a scope
  section, UI rebuilt in German in the brand of bridging-data.com.
- **Trade-off:** the old tools stay in the API until the new flow has proven itself, then they can go.
- **First live run:** both invented cases reached an approved backlog, no step took longer than 12 s. The
  stories read badly in German («damit den Stand nicht eintippen müssen»), criteria were questions and more
  than half were Must. `structure-backlog` v1.1 fixed this in the second run, the quality check now looks for it.
  That run cited no handbook, so `refine-analysis` v1.2 has a section that names how to confirm open points.
- **Handover:** the code created an invented backlog as 8 linked issues in a real private GitHub repository,
  continued after an interruption without duplicates, and a project board picked the issues up by label.
- **Not yet tested:** handover to a real Jira site.

**Comparison with open tickets**
- **Why:** a second run of the same case created every ticket again. The app only knew its own case.
- **What:** new skill `match-tickets`. The model proposes pairs, code accepts only pairs that can exist and
  always reports an equal title, the server refuses a handover with an undecided overlap.
- **Trade-off:** titles and the first 300 characters of open tickets go to the model provider. The person
  sees this before the comparison. Closed tickets are not read, and only the 300 changed last.

---

## Scripts

| Script | Purpose | Usage |
|---|---|---|
| `scripts/ingest_frameworks.py` | Ingest `data/` PDFs/HTML into pgvector (dedup, metadata) | `uv run python scripts/ingest_frameworks.py --folder data/` |
| `scripts/ingest_skills.py` | Ingest toolkit `SKILL.md` (parses `description` frontmatter) → `app_name="skills"` | `uv run python scripts/ingest_skills.py` |
| `scripts/ingest_reports_local.py` | Read radar/competitor/regulatory reports from S3 (read-only) → local store, `app_name` per type | `uv run python scripts/ingest_reports_local.py [--type radar] [--latest]` |
| `scripts/ingest_projects_local.py` | Ingest project READMEs → `app_name="projects"` (`project://<slug>`, LLM-seeded business description) | `uv run python scripts/ingest_projects_local.py` |
| `scripts/refresh_memory.py` | One-command refresh of all local memory sources (idempotent; only new/changed content re-embeds) | `uv run python scripts/refresh_memory.py` |
| `scripts/eval.py` | Quality eval: golden cases → rule checks (+ opt-in LLM judge). Calls the real LLM (~cents) | `uv run python scripts/eval.py [--judge --judge-model gpt-4o]` |
| `scripts/deploy.py` | Build/push Lambda image; provision Lambda + API Gateway (VPC, JWT). `--build-only` validates the image with no AWS | `uv run python scripts/deploy.py` |
| `scripts/deploy_frontend.py` | Build the static UI and ship to S3 + CloudFront | `uv run python scripts/deploy_frontend.py` |
| `scripts/setup_consulting_cognito.py` | (Optional) create the Cognito demo pool | `uv run python scripts/setup_consulting_cognito.py` |

> **Warnings:** `deploy.py` / `deploy_frontend.py` create real, billable AWS resources and
> require Docker + an authenticated AWS CLI + `infra/vpc_config.json`. `ingest_frameworks.py`
> makes OpenAI embedding calls (cost). See [DEPLOY.md](DEPLOY.md) for the full sequence.
