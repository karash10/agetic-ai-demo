# 5-minute demo script

Prep (once): `docker compose up -d`, API on :8000, `npm run dev` on :3000, `python -m scripts.demo_seed`. Have Grafana (:3001, admin/admin) and Langfuse open in tabs.

| Time | Do | Say |
|---|---|---|
| 0:00 | Log in as **consultant@acme.test**. Dashboard. | "Acme Bank gave us an AI policy and a spreadsheet register. This is the state after we ran AI Governance over them and three code repos." |
| 0:45 | **Documents**: the two uploads; open the policy's redaction stats. | "PII is redacted *before* the model sees anything: emails, phones, card numbers with a Luhn check, Aadhaar/PAN. The register was parsed by rules, zero LLM calls." |
| 1:30 | **Systems** -> Loan Pre-Approval Assistant -> version history. | "Each source is an immutable version: register, policy, code scan. Versions are never edited, only added." |
| 2:00 | **Review**: open the escalated *R2 no oversight on a high-risk system* item. | "Rules ran first. The one judgement call, is this assistant high-risk, went to the LLM with a quote. Confidence and evidence decide routing: high severity always goes to a senior." Approve one, reject one with a reason. |
| 3:00 | Switch to **viewer@acme.test**. Try to approve. | "Client viewers can read but the API refuses decisions, enforced server-side, not just hidden in the UI." |
| 3:20 | **Audit** -> Verify chain. | "Append-only with a hash chain; any edit breaks verification." Mention RLS: log in as globex, empty. |
| 3:45 | **Observability** page -> Grafana trace -> Langfuse generation tree. | "One check run is one trace: graph nodes, rules, LLM calls, tokens. Same instrumentation also feeds Loki logs, Prometheus metrics, Langfuse and LangSmith. With TRACE_CONTENT off no document text leaves the app." |
| 4:15 | **Evals** page. | "16 expected findings over 4 cases including a clean org and a prompt-injection policy. Precision/recall per rule, plus a PII-leak check. Oracle mode proves the plumbing; live mode measures the model." |
| 4:45 | Close with "what I'd do next" (README). | Reasoning cap + model routing, R4/R5 rules, learning from reviewer decisions, OAuth connectors. |

Backup if the network or model is slow: everything above runs on the seeded data. Live extraction: `python -m app.agents.cli ../samples/acme/Acme_AI_Policy.pdf`.
SDK party trick: `python sdk/examples/chatbot.py --key <key from POST /ingest/keys>` makes "Warehouse Support Bot" appear in Systems.
