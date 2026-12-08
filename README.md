# Truvan Lite

A small, working version of the platform described in TruvanAI's *Engineering Intern: AI Agents & Full-Stack Platform* role.
A consultant uploads a client's **AI policy** and **AI register**; agents extract the inventory, compare it with the policy
and with what is actually in the code, and route every discrepancy to a **human reviewer**, all inside a multi-tenant,
audited, observable system.

## Architecture

```mermaid
flowchart LR
  UI[Next.js UI<br/>dashboard / documents / systems / review / audit / evals / observability] -->|JWT| API
  SDK[truvan_monitor SDK<br/>client AI apps] -->|X-Truvan-Key| API
  subgraph API[FastAPI]
    direction TB
    DOC[parse -> redact -> extract agent] --> CHK[LangGraph checker<br/>load - classify - rules - route - persist]
    ADP[Adapters: register, GitHub / local code scan, SDK ingest] --> CHK
  end
  API -->|RLS: tenant per transaction| PG[(Postgres 16<br/>RLS, immutable versions,<br/>hash-chained audit log)]
  API -->|OTLP| LGTM[Grafana LGTM<br/>Tempo / Loki / Prometheus]
  API --> LF[Langfuse<br/>generations, scores]
  API --> LS[LangSmith<br/>LangGraph run trees]
  LLM[(Any OpenAI-compatible LLM)] <--> API
```

| Area (from the JD) | Where it lives |
|---|---|
| Multi-tenant data backbone | `backend/app/db/migrations` : RLS via `current_tenant()`, non-superuser app role, immutable `ai_system_versions`, append-only audit log with per-tenant SHA-256 chain (`GET /audit/verify`) |
| Document intelligence | `backend/app/docs`, `agents/extract.py` : PDF/DOCX/XLSX/CSV/TXT; **redaction before any LLM call**; registers mapped by rules (no LLM), prose by LLM with *verified* verbatim evidence, confidence discounts, JSON repair retries |
| AI agents | `agents/graph.py`, `checker.py` : rubric as data, deterministic rules first, LLM judge only for borderline systems, confidence routing |
| Human in the loop | `review/service.py`, `/reviews` : auto-accept / pending / escalated, role-enforced decisions, edits, every action audited |
| Adapters & ingestion | `adapters/code_scan.py` (shadow-AI + hard-coded secret detection, GitHub or local), `/ingest/systems` with hashed API keys |
| Monitoring | `sdk/truvan_monitor` : `@monitor_llm`, OTel GenAI spans, redaction at source |
| Observability | OpenTelemetry traces + logs + metrics -> Grafana LGTM; Langfuse (`@observe`); LangSmith (`@traceable`); `TRACE_CONTENT=false` keeps content out of every backend |
| Evals | `evals/` : labelled cases, precision/recall/F1 per rule, extraction accuracy, PII-leak check, routing agreement |
| Front end | `frontend/` : Next.js App Router, role-aware views |

## Run it

Prereqs: Docker, Python 3.11, Node 20+.

```powershell
docker compose up -d                       # Postgres :5433, Grafana/Tempo/Loki/Prometheus :3001
cd backend; python -m venv .venv; .venv\Scripts\pip install -r requirements.txt
copy ..\.env.example .env                  # fill in LLM_BASE_URL / LLM_API_KEY / LLM_MODEL (+ optional Langfuse / LangSmith keys)
.venv\Scripts\python -m app.db.migrate; .venv\Scripts\python -m app.seed
cd ..; backend\.venv\Scripts\python -m scripts.demo_seed          # demo-ready Acme tenant (add --live for the real model)
backend\.venv\Scripts\python observability\provision_dashboards.py
cd backend; .venv\Scripts\uvicorn app.main:app --port 8000
cd ..\frontend; npm install; npm run dev                          # http://localhost:3000
```

Logins (password `demo1234`): `admin@acme.test`, `consultant@acme.test`, `viewer@acme.test` (read-only), `consultant@globex.test` (another tenant: sees none of Acme's data).

Tests: `cd backend; .venv\Scripts\python -m pytest` (54) and `cd sdk; ..\backend\.venv\Scripts\python -m pytest` (4).
Evals: `backend\.venv\Scripts\python -m evals.run_evals --mode oracle|live [--publish]`.

## Design decisions worth defending

- **Rules before models.** Registers are mapped deterministically; policy rules are plain code over a rubric stored as data. The LLM only reads prose and judges borderline risk. Cheaper, testable, explainable.
- **Never trust a model's quote.** Every extracted claim carries evidence; we check it really appears in the source. Unverifiable claims lose confidence and go to a human.
- **Redact at source.** PII is replaced with stable placeholders before the LLM sees a byte; the eval suite checks both the prompts and the stored data for leaks.
- **Isolation in the database, not the app.** Row-level security plus a role that cannot bypass it; a forgotten `WHERE tenant_id` cannot leak data.
- **Tamper-evident audit.** Append-only trigger + hash chain; the API can prove it has not been edited.
- **Idempotent checks.** Findings have stable fingerprints: re-running does not duplicate, human decisions survive, and findings whose cause disappears are *superseded* (and reopened if it comes back).
- **Two eval modes.** `oracle` replays gold answers, so it proves the plumbing is exact and can gate CI; `live` measures the model.

## Known limits (honest list)

- The free reasoning model I developed against is slow (~1 min per call) and verbose; the demo uses replay mode, `--live` is for showing real behaviour. Capping reasoning effort is the first fix.
- Policy requirements R4 (risk assessment) and R5 (data protection) are extracted but not yet *checked* by a rule.
- Checks run on demand (`POST /checks/run`), not automatically after upload.
- Name redaction is regex-level (no NER), so personal names pass through; Presidio would close that.
- No OCR for scanned PDFs; no OAuth connectors (GitHub public/token scan only).
- Eval tenants (`eval-*`) are left in the database after runs because the audit log cannot be deleted by design.

## What I would do next

1. Reasoning-effort cap and per-task model routing (cheap model for extraction, stronger for judgement); cost tracking per tenant.
2. Rules for R4/R5 and a governance-framework mapping (EU AI Act, NIST AI RMF, ISO 42001) kept as data so a consultant can edit the rubric without code.
3. Learn from reviewers: approved/rejected decisions become few-shot examples and eval cases; surface override rate per rule on the HITL dashboard.
4. Real connectors (Google Workspace / Microsoft Graph via OAuth with refresh + backoff, AWS via assumed role) behind the existing `Adapter` protocol.
5. Presidio-based PII + a "client-side agent" mode that sends only redacted findings and evidence hashes out of the client's environment.
6. Postgres-backed job queue (`SKIP LOCKED`) with a worker container, trace context carried across it; LISTEN/NOTIFY for live UI updates.
7. Evals in CI as a regression gate, plus a larger adversarial set (prompt injection, scanned docs, contradictory registers).
