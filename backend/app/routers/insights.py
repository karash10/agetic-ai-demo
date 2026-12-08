"""Read-only endpoints that power the dashboard, system detail, observability and evals pages."""
import json
import urllib.parse
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text

from app.agents.checker import declared_risk
from app.auth import User, current_user
from app.config import settings
from app.db.session import tenant_conn
from app.review.service import load_inventory

router = APIRouter(tags=["insights"])


def _latest_eval() -> dict | None:
    p = Path(settings.evals_dir) / "latest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as c:
        views = load_inventory(c)
        by_risk = {"high": 0, "medium": 0, "low": 0, "unknown": 0}
        coverage = {"register": 0, "document": 0, "code": 0, "sdk": 0}
        for v in views:
            by_risk[declared_risk(v)] = by_risk.get(declared_risk(v), 0) + 1
            for s in v.sources:
                coverage[s] = coverage.get(s, 0) + 1
        has_register = coverage["register"] > 0
        shadow = sum(1 for v in views if has_register and "register" not in v.sources)
        status = {r.status: r.n for r in c.execute(text("SELECT status, count(*) AS n FROM review_items GROUP BY status"))}
        open_sev = {r.severity: r.n for r in c.execute(text(
            "SELECT f.severity, count(*) AS n FROM findings f JOIN review_items ri ON ri.finding_id=f.id "
            "WHERE ri.status IN ('pending','escalated') GROUP BY f.severity"))}
        docs = c.execute(text("""SELECT count(*) AS total, count(*) FILTER (WHERE status='extracted') AS extracted,
                                        count(*) FILTER (WHERE status='failed') AS failed,
                                        coalesce(sum((redaction_stats->>'total')::int), 0) AS redactions
                                 FROM documents""")).mappings().one()
        last_check = c.execute(text("SELECT max(created_at) FROM audit_log WHERE action='check.run'")).scalar()
        chain = c.execute(text("SELECT * FROM audit_verify()")).mappings().one()
        recent = c.execute(text("""SELECT id, action, entity_type, entity_id, reason, created_at, actor_id FROM audit_log
                                   ORDER BY id DESC LIMIT 8""")).mappings().all()
    ev = _latest_eval()
    return {
        "systems": {"total": len(views), "by_risk": by_risk, "coverage": coverage, "shadow_ai": shadow},
        "reviews": {"by_status": status, "open_by_severity": open_sev,
                    "open": status.get("pending", 0) + status.get("escalated", 0),
                    "escalated": status.get("escalated", 0)},
        "documents": dict(docs),
        "last_check_at": last_check,
        "audit_chain": {"ok": chain["ok"], "checked": chain["checked"], "first_bad_id": chain["first_bad_id"]},
        "recent_activity": [dict(r) for r in recent],
        "eval": ({"run_at": ev["run_at"], "mode": ev["mode"], "f1": ev["summary"]["findings"]["f1"],
                  "precision": ev["summary"]["findings"]["precision"], "recall": ev["summary"]["findings"]["recall"]}
                 if ev else None),
    }


@router.get("/systems/{system_id}")
def system_detail(system_id: str, user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as c:
        s = c.execute(text("SELECT id, external_key, current_version, created_at FROM ai_systems WHERE id=:i"),
                      {"i": system_id}).mappings().first()
        if not s:
            raise HTTPException(404, "System not found")
        versions = c.execute(text("""SELECT version, source, source_ref, confidence, data, created_at
                                     FROM ai_system_versions WHERE system_id=:i ORDER BY created_at DESC, version DESC"""),
                             {"i": system_id}).mappings().all()
        findings = c.execute(text("""SELECT ri.id AS review_id, ri.status, f.rule_id, f.severity, f.confidence, f.message
                                     FROM findings f JOIN review_items ri ON ri.finding_id=f.id
                                     WHERE f.system_id=:i ORDER BY f.created_at DESC"""), {"i": system_id}).mappings().all()
    return {"system": dict(s), "versions": [dict(v) for v in versions], "findings": [dict(f) for f in findings]}


@router.get("/evals/latest")
def evals_latest(user: User = Depends(current_user)):
    return _latest_eval() or {"available": False, "hint": "Run: python -m evals.run_evals --mode oracle"}


@router.get("/evals/history")
def evals_history(user: User = Depends(current_user)):
    d = Path(settings.evals_dir)
    out = []
    for p in sorted(d.glob("run_*.json"), reverse=True)[:20] if d.is_dir() else []:
        j = json.loads(p.read_text(encoding="utf-8"))
        out.append({"file": p.name, "run_at": j["run_at"], "mode": j["mode"], "model": j.get("model"),
                    **j["summary"]["findings"]})
    return out


# ---------------------------------------------------------------- observability

_lf_project: str | None = None


def _langfuse_project() -> str | None:
    global _lf_project
    if _lf_project is None and settings.langfuse_public_key:
        try:
            r = httpx.get(settings.langfuse_host.rstrip("/") + "/api/public/projects", timeout=5,
                          auth=(settings.langfuse_public_key, settings.langfuse_secret_key))
            _lf_project = r.json()["data"][0]["id"] if r.status_code == 200 else None
        except Exception:  # noqa: BLE001
            return None
    return _lf_project


def _prom(q: str):
    try:
        r = httpx.get(f"{settings.grafana_url}/api/datasources/proxy/uid/prometheus/api/v1/query", timeout=4,
                      params={"query": q}, auth=(settings.grafana_user, settings.grafana_password))
        res = r.json()["data"]["result"]
        return [(x["metric"], float(x["value"][1])) for x in res]
    except Exception:  # noqa: BLE001
        return None


def _grafana_trace(trace_id: str) -> str:
    left = {"datasource": "tempo", "queries": [{"refId": "A", "queryType": "traceql", "query": trace_id}],
            "range": {"from": "now-24h", "to": "now"}}
    return f"{settings.grafana_url}/explore?orgId=1&left={urllib.parse.quote(json.dumps(left))}"


@router.get("/observability/summary")
def observability(user: User = Depends(current_user)):
    lf, ls = bool(settings.langfuse_public_key), bool(settings.langsmith_api_key)
    pid = _langfuse_project() if lf else None
    metrics = {}
    for key, q in {"llm_calls": "sum(llm_requests_total)", "tokens": "sum(llm_tokens_total)",
                   "json_repairs": "sum(json_repair_retries_total)", "redactions": "sum(redactions_total)",
                   "docs_processed": "sum(documents_processed_total)",
                   "avg_llm_latency_s": "sum(llm_latency_seconds_sum)/sum(llm_latency_seconds_count)"}.items():
        r = _prom(q)
        metrics[key] = round(r[0][1], 2) if r else None
    with tenant_conn(user.tenant_id) as c:
        rows = c.execute(text("""SELECT 'check' AS kind, f.trace_id, max(f.created_at) AS at, count(*) AS n
                                 FROM findings f WHERE f.trace_id IS NOT NULL GROUP BY f.trace_id
                                 UNION ALL SELECT 'document', d.trace_id, d.created_at, 1 FROM documents d
                                 WHERE d.trace_id IS NOT NULL ORDER BY at DESC LIMIT 12""")).mappings().all()
    traces = [{"kind": r["kind"], "trace_id": r["trace_id"], "at": r["at"], "count": r["n"],
               "grafana_url": _grafana_trace(r["trace_id"]),
               "langfuse_url": f"{settings.langfuse_host.rstrip('/')}/project/{pid}/traces/{r['trace_id']}" if pid else None}
              for r in rows]
    return {
        "status": {"opentelemetry": bool(settings.otel_exporter_otlp_endpoint), "langfuse": lf, "langsmith": ls,
                   "trace_content": settings.trace_content},
        "links": {"grafana": settings.grafana_url, "langfuse": (f"{settings.langfuse_host.rstrip('/')}/project/{pid}"
                                                                 if pid else settings.langfuse_host) if lf else None,
                  "langsmith": f"https://smith.langchain.com" if ls else None,
                  "langsmith_project": settings.langsmith_project if ls else None},
        "metrics": metrics, "recent_traces": traces,
    }
