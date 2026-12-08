"""Provision Grafana dashboards through its HTTP API (idempotent).  python observability/provision_dashboards.py
Datasource uids in grafana/otel-lgtm: prometheus, tempo, loki. Grafana: http://localhost:3001 (admin/admin)."""
import json
import os
import sys

import httpx

GRAFANA = os.getenv("GRAFANA_URL", "http://localhost:3001")
AUTH = (os.getenv("GRAFANA_USER", "admin"), os.getenv("GRAFANA_PASSWORD", "admin"))
PROM, LOKI, TEMPO = {"type": "prometheus", "uid": "prometheus"}, {"type": "loki", "uid": "loki"}, {"type": "tempo", "uid": "tempo"}
_id = 0


def ts(title, exprs, x, y, w=12, h=8, unit="short", ds=PROM):
    global _id
    _id += 1
    return {"id": _id, "type": "timeseries", "title": title, "datasource": ds, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
            "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": l, "datasource": ds} for i, (e, l) in enumerate(exprs)]}


def stat(title, expr, x, y, w=6, h=4, unit="short", ds=PROM):
    global _id
    _id += 1
    return {"id": _id, "type": "stat", "title": title, "datasource": ds, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "fieldConfig": {"defaults": {"unit": unit}, "overrides": []}, "targets": [{"refId": "A", "expr": expr, "datasource": ds}]}


def logs(title, expr, x, y, w=24, h=10):
    global _id
    _id += 1
    return {"id": _id, "type": "logs", "title": title, "datasource": LOKI, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [{"refId": "A", "expr": expr, "datasource": LOKI}], "options": {"showTime": True, "wrapLogMessage": True}}


def traces(title, query, x, y, w=24, h=10):
    global _id
    _id += 1
    return {"id": _id, "type": "table", "title": title, "datasource": TEMPO, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [{"refId": "A", "queryType": "traceql", "query": query, "datasource": TEMPO, "limit": 20}]}


def text(title, md, x, y, w=24, h=6):
    global _id
    _id += 1
    return {"id": _id, "type": "text", "title": title, "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "options": {"mode": "markdown", "content": md}}


SRV = 'http_server_duration_milliseconds'
DASHBOARDS = {
    "aigov-api": ("AI Governance - API health (RED)", [
        stat("Requests / s", f'sum(rate({SRV}_count[5m]))', 0, 0, unit="reqps"),
        stat("5xx error ratio", f'sum(rate({SRV}_count{{http_status_code=~"5.."}}[5m])) / sum(rate({SRV}_count[5m]))', 6, 0, unit="percentunit"),
        stat("p95 latency", f'histogram_quantile(0.95, sum(rate({SRV}_bucket[5m])) by (le))', 12, 0, unit="ms"),
        stat("Documents processed", 'sum(documents_processed_total)', 18, 0),
        ts("Rate by route", [(f'sum(rate({SRV}_count[5m])) by (http_target)', "{{http_target}}")], 0, 4, unit="reqps"),
        ts("p95 latency by route", [(f'histogram_quantile(0.95, sum(rate({SRV}_bucket[5m])) by (le, http_target))', "{{http_target}}")], 12, 4, unit="ms"),
        ts("Errors by status", [(f'sum(rate({SRV}_count{{http_status_code=~"4..|5.."}}[5m])) by (http_status_code)', "{{http_status_code}}")], 0, 12),
        ts("Doc parse failures / JSON repairs", [('sum(rate(doc_parse_failures_total[5m]))', "parse failures"),
                                                  ('sum(rate(json_repair_retries_total[5m]))', "json repairs")], 12, 12),
    ]),
    "aigov-llm": ("AI Governance - Agents & LLM", [
        stat("LLM calls", 'sum(llm_requests_total)', 0, 0),
        stat("Tokens (in+out)", 'sum(llm_tokens_total)', 6, 0),
        stat("p95 LLM latency (alert > 20s)", 'histogram_quantile(0.95, sum(rate(llm_latency_seconds_bucket[15m])) by (le))', 12, 0, unit="s"),
        stat("JSON repair rate (alert > 10%)", 'sum(increase(json_repair_retries_total[1h])) / clamp_min(sum(increase(llm_requests_total[1h])), 1)', 18, 0, unit="percentunit"),
        ts("LLM calls by model / outcome", [('sum(rate(llm_requests_total[5m])) by (model, outcome)', "{{model}} {{outcome}}")], 0, 4),
        ts("Tokens by direction", [('sum(rate(llm_tokens_total[5m])) by (direction)', "{{direction}}")], 12, 4),
        ts("LLM latency p50 / p95", [('histogram_quantile(0.5, sum(rate(llm_latency_seconds_bucket[10m])) by (le))', "p50"),
                                      ('histogram_quantile(0.95, sum(rate(llm_latency_seconds_bucket[10m])) by (le))', "p95")], 0, 12, unit="s"),
        ts("Redactions at source by kind", [('sum(increase(redactions_total[1h])) by (kind)', "{{kind}}")], 12, 12),
        traces("Recent agent traces (Tempo)", '{ name =~ "agent.*" }', 0, 20),
    ]),
    "aigov-hitl": ("AI Governance - Human in the loop", [
        logs("Routing & decisions (Loki)", '{service_name=~".+"} |~ "check_persisted|review_decided|review.routed"', 0, 0),
        ts("Check runs / h", [('sum(count_over_time({service_name=~".+"} |= "check_persisted" [1h]))', "check runs")], 0, 10, ds=LOKI),
        text("Reading this", "Each `check_persisted` log line carries `new={'escalated': n, 'pending': n, 'auto_accepted': n}`: the auto-vs-human split. "
                              "The review queue itself, with time-to-decision, lives in the app (/review, /dashboard) because it is Postgres state, not telemetry.", 12, 10, h=8),
    ]),
    "aigov-evals": ("AI Governance - Eval trend", [
        text("Eval trend", "Eval runs write `evals/results/run_<ts>_<mode>.json`; the app's **/evals** page charts precision / recall / F1 over time from `GET /evals/history`, "
                            "and `run_evals --publish` pushes the same scores to Langfuse (as `eval_precision`, `eval_recall`, `eval_f1`, `eval_pii_leaks`) "
                            "and the case list to a LangSmith dataset. Grafana would need a JSON datasource plugin to plot files, so it points there instead.", 0, 0, h=6),
        ts("LLM latency during eval runs", [('histogram_quantile(0.95, sum(rate(llm_latency_seconds_bucket[10m])) by (le))', "p95")], 0, 6, unit="s"),
    ]),
}

ALERTS = [("p95 LLM latency above 20s", 'histogram_quantile(0.95, sum(rate(llm_latency_seconds_bucket[10m])) by (le))', 20),
          ("JSON repair rate above 10%", 'sum(increase(json_repair_retries_total[1h])) / clamp_min(sum(increase(llm_requests_total[1h])), 1)', 0.1)]


def main() -> int:
    c = httpx.Client(base_url=GRAFANA, auth=AUTH, timeout=20)
    folder = c.post("/api/folders", json={"title": "AI Governance"})
    uid = folder.json().get("uid") if folder.status_code == 200 else next(f["uid"] for f in c.get("/api/folders").json() if f["title"] == "AI Governance")
    for k, (title, panels) in DASHBOARDS.items():
        r = c.post("/api/dashboards/db", json={"overwrite": True, "folderUid": uid, "dashboard": {
            "uid": k, "title": title, "tags": ["aigov"], "timezone": "browser", "schemaVersion": 39,
            "time": {"from": "now-3h", "to": "now"}, "refresh": "30s", "panels": panels}})
        print(k, r.status_code, r.json().get("url", r.text[:200]))
    for title, expr, thr in ALERTS:
        rule = {"title": title, "ruleGroup": "aigov", "folderUID": uid, "noDataState": "OK", "execErrState": "OK", "for": "5m",
                "condition": "C", "orgID": 1, "labels": {"app": "aigov"}, "annotations": {"summary": title},
                "data": [
                    {"refId": "A", "relativeTimeRange": {"from": 900, "to": 0}, "datasourceUid": "prometheus", "model": {"expr": expr, "refId": "A", "instant": True}},
                    {"refId": "B", "datasourceUid": "__expr__", "model": {"type": "reduce", "expression": "A", "reducer": "last", "refId": "B"}},
                    {"refId": "C", "datasourceUid": "__expr__", "model": {"type": "threshold", "expression": "B", "refId": "C",
                                                                           "conditions": [{"evaluator": {"type": "gt", "params": [thr]}}]}}]}
        r = c.post("/api/v1/provisioning/alert-rules", json=rule, headers={"X-Disable-Provenance": "true"})
        print("alert", title, r.status_code, "" if r.status_code < 300 else r.text[:150])
    return 0


if __name__ == "__main__":
    sys.exit(main())
