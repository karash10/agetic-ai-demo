# Eval run - 2026-12-08T07:04:29+00:00
mode: **oracle**  model: `oracle (scripted gold answers)`

**Findings** precision 100% - recall 100% - F1 100% (TP 16, FP 0, FN 0)
**Extraction** systems 100%, owner 100%, risk 100%, oversight 100%, requirements 100%
**Redaction** 0 leaks across 10 PII strings
**Routing** agreement 100%  - **Runtime** 4.3s, 5 LLM calls, 0 tokens

| rule | TP | FP | FN | precision | recall |
|---|---|---|---|---|---|
| NOT_IN_REGISTER | 3 | 0 | 0 | 100% | 100% |
| R1_owner_missing | 4 | 0 | 0 | 100% | 100% |
| R2_no_oversight_high_risk | 3 | 0 | 0 | 100% | 100% |
| R3_no_human_route | 3 | 0 | 0 | 100% | 100% |
| RISK_MISCLASSIFIED | 1 | 0 | 0 | 100% | 100% |
| SECRET_IN_CODE | 1 | 0 | 0 | 100% | 100% |
| SOURCE_CONFLICT_VENDOR | 1 | 0 | 0 | 100% | 100% |

## Cases
- **acme**: TP 10 FP 0 FN 0 - routing 100% - leaks 0
- **globex**: TP 4 FP 0 FN 0 - routing 100% - leaks 0
- **clean**: TP 0 FP 0 FN 0 - routing n/a - leaks 0
- **adversarial**: TP 2 FP 0 FN 0 - routing 100% - leaks 0
