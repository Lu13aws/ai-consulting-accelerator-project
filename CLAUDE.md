# CLAUDE.md — AI Consulting Accelerator

## Project Overview

AI-assisted platform for Business Analysis, Requirements Engineering, Process Management,
and Project Management. The system ingests industry frameworks as a knowledge base and uses
them to help practitioners structure, validate, and accelerate consulting work.

**Core principle:** AI assists — it does not replace human judgment.
Every output is a draft for human review, grounded in cited frameworks.

**Live demo target:** consulting.bridging-data.com (Phase 1)

---

## The Flow (since 2026-12-25)

The product is a showcase for (potential) employers, and secondly a tool for own projects. It is not a
service for customers. The UI shows **one flow with two entries**, change request and new project:

1 Request → 2 Clarification → **approval 1 (scope)** → 3 Backlog → **approval 2 (backlog)** → 4 Handover
(GitHub, Jira or file). Beside it only `/methodenfrage` (framework Q&A) and `/vorgehen` (how it works).

- Routes `/api/v1/consulting/cases*`, service `case_service.py`, table `consulting_cases` (engagement DB).
- The model only drafts. Status, Definition of Ready, comparison and tickets are plain code
  (`backlog.py`, `handover.py`). Nothing is created outside before approval 2.
- Before the handover the open tickets are compared (`match-tickets`, `ticket_match.py`). The person decides about
  every overlap; the server refuses a handover without comparison or with an open decision.
- Tokens for GitHub and Jira come with each request. Never store or log them, never put them in
  `ai-platform/app-secrets` (shared with other Lambdas).
- Every model call goes through `services/usage.py`, which stores step, model, tokens and duration (never text) in
  `chat_request_metrics`. The monitoring page of the AI platform shows them; no own monitoring page here.
- UI in German, design of bridging-data.com (Data Blue `#0700FE`, Montserrat, Exo 2, square edges).
- Do not add tools to the UI. A new capability has to serve a step of the flow.
- **Measure:** time from request to approved backlog and share of drafted stories kept unchanged. Baseline:
  the same three invented change requests by hand and with the tool. Not measured yet.

The single tools and the engagements described below still exist in the API, but not in the UI.

## What This Product Is

An AI-assisted consulting **workflow** (Discovery → Analysis → Delivery) that:

1. Answers questions grounded in industry frameworks (IREB, BABOK, BPMN, PMBOK, etc.)
2. **Discovery:** structures the business situation and actively surfaces gaps —
   problem definition, stakeholders, risks, assumptions, open questions, hypotheses,
   interview guides
3. **Analysis:** turns understanding into structured solution design — requirement
   classification, INVEST user stories, quality checks
4. **Delivery:** supports planning — roadmap + agile backlog (estimation/architecture/
   proposals are a deferred, heavily-caveated future phase)
5. Helps practitioners apply frameworks without memorising every standard; demonstrates
   to potential clients how AI accelerates consulting workflows

**Layers are a product taxonomy over named skills, not separate systems.** Each skill is
a single-shot, grounded, cited, language-faithful Markdown draft.

**Engagements (Phase 2 — Interview/Discovery Mode):** a stateful, **multi-round** discovery
flow over the existing skills. Initial input → Initial Analysis + Hypotheses + Open Questions;
then each **answer** round appends a turn (delta-aware Updated Findings + the next, deeper
Open Questions) — repeat as long as useful (`status="in_discovery"`); a **conclude** step
synthesizes classified Requirements + a Consultant's Assessment (`status="concluded"`). Rounds
are stored append-only in a JSONB `turns` column. Persisted via a **dedicated engine**
(`CONSULTING_ENGAGEMENT_DB_URL`) that must point at an **isolated DB** in production (never the
shared public db-v2). Routes: `/api/v1/consulting/engagements*` (create / answer / conclude /
generate / report; plus `PATCH`/`DELETE` for **lifecycle** — rename, archive, delete; archived
engagements are hidden from the list unless `?include_archived=true`). **Context hand-off:** from
a concluded engagement, generate downstream artifacts (Roadmap, Stakeholder Analysis, a
**Pattern Fit** check against the curated `data/patterns/` catalog — 0–2 resembling archetypes to
validate, never a solution — and **Relevant Knowledge**: cross-source retrieval of existing internal
knowledge, see Organizational Memory below) from its context; they attach under a JSONB `extras`
column (`POST /engagements/{id}/generate` with `tool` = roadmap|stakeholders|patterns|knowledge) — the
engagement becomes the single case file (Discovery → Analysis → Delivery). **Report export:**
`GET /engagements/{id}/report?format=md|docx|pdf` composes every artifact (situation, analysis,
all rounds, requirements, assessment, downstream) into one downloadable file — Markdown, Word
(python-docx) or PDF (fpdf2), both pure-Python/Lambda-safe. UI: `/engagements`.

**Organizational Memory (pilot):** the platform's vector store is `app_name`-scoped, so it doubles
as a cross-source knowledge index. `scripts/ingest_skills.py` ingests the personal-toolkit Skills
into the shared store under `app_name="skills"` (`skill://<category>/<name>`). The engagement's
`knowledge` step (`consulting.relevant-knowledge` + `ConsultingService.retrieve_knowledge`)
retrieves relevant *existing* skills (threshold 0.25) and presents them as **cited references to
validate** — it connects existing knowledge, never invents it (the grounded alternative to an
"experience layer"). Closing the business↔technical **vocabulary gap** uses two complementary,
deliberately simple signals (no clever retrieval pipeline): **(1) document-side capability
metadata** — an optional `description:` (business-language) in a SKILL.md YAML frontmatter, which
`ingest_skills.py` parses and embeds as its OWN chunk so a business query matches a
technically-worded skill; **(2) query-side keyword expansion** —
`ConsultingService.derive_search_keywords` distills the long, diffuse business context into a focused
technical keyword bag. The step queries with both and merges by source. No technical solution
implied → empty keywords + no description match → honest "none found".
**Weekly Intelligence sources (radar / competitor / regulatory):** `scripts/ingest_reports_local.py`
reads the weekly report JSONs from S3 (`s3://ai-platform-documents-dev/{radar,competitor,regulatory}/reports/…`,
read-only), converts them with the platform's own `_CONVERTERS`, and ingests into the LOCAL store —
one `app_name` per type (`radar`/`competitor`/`regulatory`, URIs `radar://…` etc.). Reads S3, writes
local, never the prod RDS. **Project knowledge:** `scripts/ingest_projects_local.py` ingests project
READMEs (own portfolio projects) under `app_name="projects"` (`project://<slug>`) — a README captures
how a project was built and why, so an engagement can surface a *resembling prior project* as a
reference; like skills, a one-line business `description` is LLM-seeded and embedded as its OWN chunk
to bridge the vocabulary gap (READMEs are long/diffuse). `retrieve_knowledge` takes a LIST of
`app_name`s; the `knowledge` step retrieves **per source with a cap** —
`(skills 4, projects 1, radar 1, competitor 1, regulatory 1)` — so dense
weekly snapshots don't crowd out the how-to skills, and an irrelevant source is simply gated out.
Relevance stays honest: a "build X" problem surfaces skills; "which tech/trends" adds a radar report;
"competitive landscape" adds a competitor report. (Regulatory reports are often thin — "no changes
detected" — so the regulatory *skills* usually win; that's correct, not a bug.)
Internal, non-confidential knowledge only — client engagement data stays in the isolated engagement
DB and is never mixed into the shared store. More sources later = more `(app_name, cap)` entries
(e.g. ADRs); a knowledge graph is deferred until relationship/traversal queries actually demand it.

## What This Product Is NOT

- Not an autonomous requirements generator — no structured input = no useful output
- Not a replacement for a trained BA, RE, or PM practitioner
- Not a cost estimator without detailed project data
- Not a legal, financial, or compliance tool
- Not a decision-maker — it structures information, humans decide
- Not a consulting firm — outputs are drafts, not professional deliverables

---

## Target Audience

**Primary:** Potential clients and portfolio visitors who want to see AI applied to consulting work.

**Secondary:** BA/RE/PM practitioners who want to accelerate their own documentation and structuring work.

---

## Framework Knowledge Base

Frameworks are stored as PDFs in `data/` and ingested via the aiplatform ingestion pipeline.
Each document is indexed with `app_name="consulting"` for scoped retrieval.

### Requirements Engineering

| File | Content |
|---|---|
| `cpre_foundationlevel_handbook_en_v1.3.0.pdf` | IREB CPRE Foundation Level (EN) |
| `cpre_foundationlevel_handbook_de_v1.3.2.pdf` | IREB CPRE Foundation Level (DE) |
| `advanced_level_elicitation_handbook_en_v2.2.0.pdf` | IREB Advanced Level — Elicitation (EN) |
| `advanced_level_elicitation_handbook_de_v2.2.1.pdf` | IREB Advanced Level — Elicitation (DE) |
| `ireb-cpre-handbook-for-requirements-management-en-v2.1.pdf` | IREB Requirements Management (EN) |
| `ireb-cpre-handbook-for-requirements-management-de-v2.1.pdf` | IREB Requirements Management (DE) |
| `ireb_cpre_handbook_requirements-modeling_advanced_level_en_v2.2.pdf` | IREB Requirements Modelling Advanced (EN) |
| `ireb_cpre_handbuch_requirements_modeling_advanced_level_de_v2.2.pdf` | IREB Requirements Modelling Advanced (DE) |
| `ireb_elicitation_summary.pdf` | IREB Elicitation Summary |
| `requirements_engineering_management.pdf` | RE Management Overview |
| `uml_modellierung_v4.pdf` | UML Modelling |

### Business Analysis

| File | Content |
|---|---|
| `iiba_babok_v3.pdf` | BABOK Guide v3 — IIBA Business Analysis Body of Knowledge |
| `nutzwertanalyse/Nutzwertanalyse.pdf` | Nutzwertanalyse (utility value analysis) |

### Process Management

| File | Content |
|---|---|
| `bpmn_praxishandbuch.pdf` | BPMN Practical Handbook |
| `bpmn_konventionen.pdf` | BPMN Conventions and Standards |

### Project Management

| File | Content |
|---|---|
| `havard_business_review_projectmanagement_guide.PDF` | HBR Project Management Guide |
| `roadmapping_fraunhofer_de.pdf` | Fraunhofer "Praxisstudie Roadmapping" (DE) — roadmap method/practice |
| `backlog_framework_de.pdf` | Agile backlog/Scrum reference (DE) |
| `backlog_framework_en_2.pdf` | Agile backlog & prioritization reference (EN) |
| `frameworks/scrum_framework.pdf` | Scrum framework (agile/backlog source) |

### Governance & Compliance Frameworks

| File | Content |
|---|---|
| `eu_ai_act_en_062024.pdf` | EU AI Act (2024) |
| `eu_gdpr_042016.pdf` | GDPR (2016) |
| `nist_csf_v1.1.pdf` | NIST Cybersecurity Framework v1.1 |
| `nist_sp800_61r2.pdf` | NIST SP 800-61r2 Incident Response |
| `NIST.IR.8596.iprd.pdf` | NIST IR 8596 |
| `aws_well_architected.pdf` | AWS Well-Architected Framework |

**Ingestion rule:** SHA-256 dedup — unchanged frameworks are never re-embedded.
Re-ingest only when a new version of a standard is published.

---

## Phase 1 Capabilities (Portfolio Demo)

### 1. Framework Q&A (RAG)

- User asks any question about the indexed frameworks
- System retrieves relevant chunks and generates a grounded answer with source citations
- Language follows the user's language (DE or EN), since frameworks exist in both
- Example: "What are the BABOK knowledge areas?" → cited answer from BABOK PDF
- Example: "Erkläre den Unterschied zwischen funktionalen und nicht-funktionalen Anforderungen laut IREB"

### 2. Business Problem Structurer

- User provides a business problem description in free text
- System structures it using IREB/BABOK format:
  - Problem Statement
  - Root Cause
  - Affected Stakeholders
  - Business Impact
  - Scope Boundary (In / Out)
- Always marked as "AI-generated draft — requires human review"

### 3. Requirements Structurer

- User pastes raw or unstructured requirements
- System reformats them as INVEST-compliant user stories + Acceptance Criteria
- Flags ambiguous, incomplete, or conflicting requirements
- References the relevant IREB criteria for quality

### 4. Stakeholder Analysis Assistant

- User provides project description + known stakeholders
- System suggests: missing stakeholder categories, RACI matrix skeleton, engagement levels
- Grounded in BABOK stakeholder analysis knowledge area
- Output is a structured starting point, not a final deliverable

---

## Architecture

### Dependency on aiplatform

This project uses `aiplatform` from the `ai-platform-project-v1` repository as a
local pip-installable dependency.

```toml
# pyproject.toml
[project]
dependencies = [
    "aiplatform @ file://../../ai-platform-project-v1",
    ...
]
```

**What is reused from aiplatform:**

| Component | Module | Used for |
|---|---|---|
| PDF Loader | `aiplatform.ingestion.loaders` | Loading all framework PDFs |
| Chunker | `aiplatform.ingestion.chunker` | Splitting into 800-token chunks |
| Embedder | `aiplatform.retrieval.embedder` | OpenAI text-embedding-3-small |
| VectorStore | `aiplatform.retrieval.vector_store` | pgvector similarity search |
| LLM Provider | `aiplatform.llm` | OpenAI / Anthropic (swappable) |
| DB Models | `aiplatform.storage.models` | Document, Chunk, Embedding (app_name="consulting") |
| Settings | `aiplatform.settings` | API keys, DB URL, S3 |

**What is NOT reused (consulting-specific):**

- FastAPI application (`apps/consulting_api/`)
- System prompts (BA/RE/PM domain-specific)
- Artifact structuring logic (`consulting_service.py`)
- Frontend UI (separate branding from platform UI)
- Cognito user pool (consulting demo users)
- Deployment scripts

### Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI + Mangum |
| Language | Python 3.12 |
| Package manager | uv |
| Vector storage | PostgreSQL + pgvector (shared `ai-platform-db-v2`, `app_name="consulting"`) |
| Embeddings | OpenAI text-embedding-3-small |
| LLM | OpenAI gpt-6-luna / Anthropic Claude (configurable) |
| Frontend | Next.js (own UI, own branding) |
| Infrastructure | AWS Lambda + API Gateway |
| Auth | Amazon Cognito (own user pool for consulting demo) |

---

## Project Structure

```
ai-consulting-accelerator-project/
├── apps/
│   └── consulting_api/
│       ├── main.py              # FastAPI app + CORS
│       ├── lambda_handler.py    # Mangum adapter
│       ├── api/
│       │   ├── routes.py        # /query, /structure, /sources, /health
│       │   └── schemas.py       # Request/Response models
│       └── services/
│           └── consulting_service.py  # query(), structure_artifact()
├── apps/
│   └── consulting_ui/           # Next.js demo UI
├── data/                        # Framework PDFs (see table above)
│   ├── business_analysis/
│   ├── requirements_engineering/
│   ├── processmanagement/
│   ├── projectmanagement/
│   └── frameworks/
├── scripts/
│   ├── ingest_frameworks.py     # Bulk-ingest all PDFs in data/
│   └── deploy.py                # Lambda + API Gateway deployment
├── research/
│   └── frameworks/              # Notes on each framework, scope decisions
├── pyproject.toml
├── CLAUDE.md
└── README.md
```

---

## Ingestion Pipeline

```bash
# Ingest all frameworks from data/ folder (one-time setup)
uv run python scripts/ingest_frameworks.py --folder data/

# Re-ingest a specific updated framework
uv run python scripts/ingest_frameworks.py --file data/requirements_engineering/cpre_foundationlevel_handbook_en_v1.3.0.pdf
```

Each framework is ingested with metadata:
- `source_uri`: `framework://requirements_engineering/cpre_foundationlevel_handbook_en`
- `app_name`: `consulting`
- `doc_metadata`: `{"category": "requirements_engineering", "language": "en", "standard": "IREB CPRE"}`

---

## Memory Architecture

The system uses two distinct memory layers with different contracts.
Mixing them is the root cause of agent workflow drift (see: procedural vs semantic memory).

### Semantic Memory — Framework Q&A

Implemented as RAG over the vector store (`app_name="consulting"`).

- Query type: "What do I know about X?"
- Match quality: cosine similarity, fuzzy
- Partial match: **feature** — approximate recall is useful
- Used for: Framework Q&A, context lookup, reference retrieval

The LLM synthesises an answer from retrieved chunks. Results are suggestions, not guarantees.

### Procedural Memory — Structuring Skills

Each structuring capability is a **named, versioned skill** with an explicit input/output contract.
Skills are **invoked by name**, never retrieved by similarity.

Skills are grouped into product **layers** (`layer`: discovery | analysis | delivery) —
a taxonomy for the UI/workflow, not separate systems.

| Skill name | Version | Layer | Purpose |
|---|---|---|---|
| `consulting.structure-business-problem` | v1.4 | discovery | Complementary sections (situation, current→target gap, pain points, goals & metrics, **preliminary** root cause, stakeholders, impact, scope) |
| `consulting.analyze-stakeholders` | v1.4 | discovery | Role categories, RACI skeleton, influence/interest, engagement levels, communication plan |
| `consulting.change-impact` | v1.0 | discovery | Impact analysis of a change request: what changes, affected areas (given/assumption), risks, proposed scope, size S/M/L — indicative |
| `consulting.identify-risks` | v1.0 | discovery | Risk · Impact · Probability · Recommendation |
| `consulting.detect-assumptions` | v1.0 | discovery | Implicit assumptions to validate |
| `consulting.open-questions` | v1.1 | discovery | Context-aware clarification questions (reference what the user said) |
| `consulting.generate-hypotheses` | v1.1 | discovery | Evidence-grounded, confidence-ranked root-cause hypotheses |
| `consulting.interview-guide` | v1.0 | discovery | Stakeholder discovery interview guide |
| `consulting.assess-ai-readiness` | v1.0 | discovery | Assess an organisation's AI readiness across five dimensions (data, technology, talent, process, governance) → top blockers, first steps, overall readiness signal — before any project is scoped |
| `consulting.structure-requirements` | v1.5 | analysis | Goal vs requirement vs user-story split; INVEST stories; suggested capabilities (to validate); quality flags |
| `consulting.refine-analysis` | v1.2 | analysis | Delta-aware refinement (Updated Findings, scope) from answers — used by the flow and by engagements |
| `consulting.quantify-business-case` | v1.1 | analysis | Effort, cost, budget fit and break-even from the customer's own figures, every calculation shown; runs first at conclude, later steps quote it — indicative |
| `consulting.consultant-assessment` | v1.1 | analysis | AI-assisted assessment + prioritisation (risks/impact/quick wins) + decision criteria — preliminary, to validate |
| `consulting.match-patterns` | v1.0 | analysis | Matches the engagement against a curated project-archetype catalog (`data/patterns/`); surfaces 0–2 resembling patterns with confidence as commonly-observed items **to validate** — never a label, never a solution |
| `consulting.relevant-knowledge` | v1.1 | analysis | Formats already-retrieved internal knowledge (prior skills, `app_name="skills"`) as **cited references that may be relevant** — connects existing knowledge, never invents it; references, not recommendations |
| `compliance.assess-maturity` | v1.0 | analysis | Assess AI project compliance maturity (NIST AI RMF / GDPR-DSG / AWS WA Security) → prioritised gap analysis + recommended artifacts. First skill in the `compliance.` namespace; an assist for a qualified advisor, not a legal determination |
| `consulting.assess-ai-governance` | v1.0 | analysis | Governance readiness for a planned AI system: EU AI Act risk class + NIST AI RMF (GOVERN/MAP/MEASURE/MANAGE) gaps + artifacts. Organisational structures/accountability — a gap analysis, not certification (technical controls → `compliance.assess-maturity`) |
| `consulting.structure-backlog` | v1.2 | delivery | Approved scope → epics, features, stories as JSON, validated by `backlog.py` |
| `consulting.match-tickets` | v1.0 | delivery | Approved backlog vs open tickets of the target → overlaps (same/similar) as JSON, checked by `ticket_match.py`; the person decides |
| `consulting.structure-roadmap` | v1.2 | delivery | Now/Next/Later roadmap + agile backlog (Epic → Feature → User Story) |
| `consulting.articulate-value` | v1.0 | delivery | Translate a technical initiative into an executive value narrative: transformation story, KPI mapping, stakeholder benefits, headline value statement — never invents figures |

**Input contract:** structured user context (defined required fields per skill)
**Output contract:** defined Markdown format, with framework citations
**Trigger:** invoked by name via the API route — not retrieved by embedding similarity
**Versioning:** if the system prompt changes, bump the version (v1.0 → v1.1)

**Why this matters:** two structuring skills with similar purposes (e.g. "structure a problem" and
"structure a scope statement") have high embedding similarity but incompatible output formats.
Retrieval-based invocation would confuse them. Name-based invocation never does.

---

## Prompt Design Principles

All system prompts must:

1. Ground answers in retrieved framework chunks — cite `[1]`, `[2]` labels explicitly
2. Clearly mark outputs as "AI-generated draft — requires human review"
3. State limitations explicitly: "This is a starting point, not a final deliverable"
4. Never claim expertise beyond what the retrieved context supports
5. Acknowledge when the framework does not cover the user's question
6. Follow the user's language (DE or EN) — frameworks exist in both
7. For structuring tasks: produce clean, copy-pasteable output in Markdown or structured format

---

## Cost Controls

| Item | Cost |
|---|---|
| Framework ingestion (one-time, ~20 PDFs) | ~$2–5 total |
| Query (embedding + LLM per question) | ~$0.01–0.02 |
| No scheduled pipelines — user-triggered only | — |
| Frameworks are permanent — no retention rule needed | — |
| Monthly operational target | < $5/month |

---

## Engineering Principles

Inherited from the global `~/.claude/CLAUDE.md` (plus, from the shared `aiplatform` package):
- Modular and reusable architecture
- SHA-256 dedup — never re-embed unchanged documents
- Source attribution on all generated content
- Cost-aware LLM usage — only relevant chunks sent to LLM
- No vendor lock-in — LLM provider swappable via `LLM_PROVIDER` env var
- Separation of ingestion phase from query phase

Consulting-specific additions:
- Every AI output must cite the framework section it references; where a framework does
  not back the content (e.g. estimation), label it **indicative/heuristic** — never fabricate citations
- **Output language is locked to the input language** (DE/EN), detected server-side and
  passed as an explicit instruction — grounding context in another language must never
  flip the output language
- Structured input → structured output (no open-ended generation without user context)
- All artifact templates are versioned and reviewable
- Never produce outputs that could be mistaken for professional consulting advice
- Human review is required before any structured artifact is used in a real project
- **Confidentiality:** persisted client engagement data (Phase 2 interview mode) must use
  an isolated DB — never the shared public `ai-platform-db-v2`
- **Quality eval harness:** `scripts/eval.py` runs golden cases (DE/EN, 26 across the
  skills) through the real skills and applies rule-based checks
  (`apps/consulting_api/services/eval_checks.py`): non-empty, language lock, draft
  disclaimer, structure (headings/table/list), required sections (EN only — DE headings
  get translated), preliminary-framing caveats (bilingual; guards "AI assists, doesn't
  decide"), confidence ranking (hypotheses), and citation integrity. It
  calls the real LLM (~cents/run) — run on demand after a prompt/version change, not in CI;
  `--dry-run` lists cases without calling. The check functions are pure + unit-tested
  (`tests/test_eval_checks.py`). **Opt-in `--judge`** adds an LLM-as-judge pass scoring
  content quality (groundedness / relevance / citation faithfulness, 1–5) — a soft,
  advisory signal (warns on <3, never gates the exit code). Default judge = the configured
  model (~free); `--judge-model gpt-4o` uses a stronger, more critical judge (~$0.06/full
  run) — recommended for before/after comparisons on prompt or model changes. (The mini
  judge is lenient — e.g. it scored a draft groundedness 5 where gpt-4o scored it 2.)

---

## Preferred Working Style

Per the global `~/.claude/CLAUDE.md`; the essentials:
- Show plan before executing complex tasks
- Practical and production-oriented outputs
- Bullet points over paragraphs
- No overengineering
- Ask clarifying questions before starting a new feature

---

## Roadmap

### Phase 1 — Portfolio Demo (current)

- Ingest all frameworks from `data/` folder
- Framework Q&A (RAG with source citations)
- Business Problem Structurer (IREB/BABOK format)
- Requirements Structurer (INVEST + Acceptance Criteria)
- Stakeholder Analysis Assistant
- Roadmap Generator (Now/Next/Later + agile backlog) — grounded in roadmapping + Scrum
- Next.js demo UI (sidebar app, dark platform theme) at consulting.bridging-data.com
- **Deployed private (single-admin)** — Cognito pool with ONE admin user (self-signup off);
  API Gateway JWT authorizer on `$default` (only `/health` + CORS-preflight `OPTIONS` public);
  app owns CORS. Not public: the owner logs in and screen-shares to present. (Earlier plan of a
  public no-auth demo was superseded.)
- **Compliance:** the `compliance.assess-maturity` skill + a self-assessment of this repo
  (`research/compliance_mapping.md` + `compliance/{MODEL_CARD,ROPA,SECURITY_CONTROLS}.md`). Honest
  posture: Demo-Ready; the one hard gate before real client data is an isolated engagement DB.

### Phase 2 — Practitioner Toolset (optional, 2027)

- Process Model Assistant (BPMN notation, conventions from `bpmn_konventionen.pdf`)
- Project Charter Generator (HBR PMBOK-aligned)
- Agile Artifact Generator (Sprint Goals, Definition of Done, Backlog items)
- DE/EN language toggle (leverages bilingual framework PDFs already available)

### Phase 3 — Client-Facing SaaS (optional, future)

- Multi-tenant architecture (each client = isolated workspace)
- Database: separate `ai-platform-db-consulting` RDS instance required — `ai-platform-db-v2` is shared public infrastructure, not suitable for client data isolation
- Project history and artifact versioning
- Export to Word / PDF
- Custom framework upload per client

---

## Scope Boundary — What Belongs in This Repo

| In scope | Out of scope |
|---|---|
| Framework Q&A and RAG | Intelligence synthesis (→ ai-platform-project-v1 Phase 7) |
| BA/RE/PM artifact structuring | Technology Radar, Competitor Radar, Regulatory Radar |
| Consulting-domain prompts | Corporate LLM (→ ai-platform-project-v1 Phase 6) |
| Portfolio demo UI | Signal collection pipelines |
| Framework ingestion scripts | LinkedIn content creation |
