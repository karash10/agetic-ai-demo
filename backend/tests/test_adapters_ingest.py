"""Code-scan adapter, GitHub client resilience, cross-source reconciliation, and the SDK ingest path."""
import base64
import json
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.adapters.code_scan import CodeScanAdapter
from app.agents.graph import run_checks
from app.db.migrate import migrate
from app.db.session import tenant_conn
from app.docs.pipeline import persist_systems
from app.main import app
from helpers import make_tenant
from test_checker_review import EXPECTED, fake_llm, findings_of, ingest, login

REPOS = Path(__file__).resolve().parents[2] / "samples" / "acme" / "repos"
client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _m():
    migrate()


def scan_local(name):
    recs, stats = CodeScanAdapter("local", name, root=REPOS / name).scan()
    return (recs[0] if recs else None), stats


# ------------------------------------------------------------------ the scanner
def test_scan_detects_provider_owner_models_and_purpose():
    r, stats = scan_local("document-summariser")
    assert r.name == "Document Summariser" and r.vendor == "OpenAI" and r.owner == "acme/operations"
    assert r.purpose.startswith("Summarises internal documents")
    assert "gpt-4o-mini" in r.extras["models"] and "langchain" in r.extras["frameworks"]
    assert r.evidence.verified and stats["providers"] == ["openai"] and stats["secrets_suspected"] == 0


def test_scan_finds_js_provider_and_flags_secret_without_storing_it():
    r, stats = scan_local("resume-screener")
    assert r.vendor == "Anthropic" and r.owner is None and "hardcoded_secret_suspected" in r.flags
    assert r.extras["secret_location"] == "src/screen.ts:4"
    blob = r.model_dump_json()
    assert "FAKEFAKE" not in blob and "sk-ant" not in blob            # location only, never the value
    assert "claude-sonnet" in r.extras["models"]


def test_non_ai_repo_yields_no_record(tmp_path):
    (tmp_path / "app.py").write_text("import json\nprint('hi')\n")
    recs, stats = CodeScanAdapter("local", "plain", root=tmp_path).scan()
    assert recs == [] and stats["ai_usage_found"] is False


# ------------------------------------------------------------------ GitHub client: rate limits + retries
def github_transport(calls):
    files = {"requirements.txt": "anthropic>=0.30\n", "README.md": "# Bot\n\nAnswers HR questions.\n",
             "bot.py": "import anthropic\nMODEL = 'claude-3-5-sonnet'\n"}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        p = req.url.path
        if p == "/repos/acme/hr-bot" and calls.count(p) == 1:
            return httpx.Response(403, headers={"x-ratelimit-remaining": "0", "retry-after": "2"})
        if p == "/repos/acme/hr-bot":
            return httpx.Response(200, json={"default_branch": "main"})
        if p.endswith("/git/trees/main"):
            return httpx.Response(200, json={"tree": [{"type": "blob", "path": n, "size": len(c)} for n, c in files.items()]
                                                    + [{"type": "blob", "path": "node_modules/x/index.js", "size": 5}]})
        for n, c in files.items():
            if p.endswith("/contents/" + n):
                return httpx.Response(200, text=c)
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def test_github_scan_survives_rate_limit_and_skips_vendored_dirs():
    calls, waits = [], []
    adapter = CodeScanAdapter("github", "acme/hr-bot", transport=github_transport(calls), sleep=waits.append)
    recs, stats = adapter.scan()
    assert recs and recs[0].vendor == "Anthropic" and recs[0].purpose == "Answers HR questions."
    assert stats["rate_limit_retries"] == 1 and waits == [2.0]        # honoured Retry-After, then succeeded
    assert not any("node_modules" in c for c in calls)


def test_github_failure_is_reported_not_raised():
    t = httpx.MockTransport(lambda req: httpx.Response(404))
    recs, stats = CodeScanAdapter("github", "acme/missing", transport=t).scan()
    assert recs == [] and any("404" in e for e in stats["errors"])


def test_github_gives_up_after_bounded_retries():
    waits = []
    t = httpx.MockTransport(lambda req: httpx.Response(503))
    recs, stats = CodeScanAdapter("github", "a/b", transport=t, sleep=waits.append).scan()
    assert recs == [] and len(waits) == 3 and stats["errors"]          # 4 attempts, bounded, then a clean error


# ------------------------------------------------------------------ reconciliation across sources
def ingest_repos(tenant_id):
    with tenant_conn(tenant_id) as c:
        for name in ("document-summariser", "marketing-copy-assistant", "resume-screener"):
            recs, _ = CodeScanAdapter("local", name, root=REPOS / name).scan()
            persist_systems(c, tenant_id, f"scan:{name}", None, "code", recs)


def test_reconciliation_matches_gold_including_code_findings():
    t = make_tenant()
    ingest(t["id"])
    ingest_repos(t["id"])
    run_checks(t["id"], None, fake_llm)
    key = lambda s: s.lower().replace(" ", "-")
    gold = {(f["rule"], key(f["system"])) for f in EXPECTED["findings"] + EXPECTED["code_scan_findings"]}
    got = {(r.rule_id, r.external_key) for r in findings_of(t["id"])}
    assert got == gold, f"fp={got - gold} fn={gold - got}"
    assert "marketing-copy-assistant" not in {k for _, k in got}      # vendor matches, so it must stay clean


def test_secret_finding_is_escalated_and_vendor_conflict_needs_a_human():
    t = make_tenant()
    ingest(t["id"])
    ingest_repos(t["id"])
    run_checks(t["id"], None, fake_llm)
    st = {(r.rule_id, r.external_key): r.status for r in findings_of(t["id"])}
    assert st[("SECRET_IN_CODE", "resume-screener")] == "escalated"
    assert st[("SOURCE_CONFLICT_VENDOR", "document-summariser")] == "pending"


# ------------------------------------------------------------------ scan API
def test_scan_endpoint_local_and_guards():
    t = make_tenant()
    h = login(t["users"]["consultant"])
    r = client.post("/connectors/scan", headers=h, json={"type": "local", "target": "resume-screener"})
    assert r.status_code == 200 and r.json()["systems"][0]["name"] == "Resume Screener"
    assert r.json()["saved"]["created"] == 1
    inv = {s["key"]: s for s in client.get("/systems", headers=h).json()}
    assert "code" in inv["resume-screener"]["sources"]
    assert client.post("/connectors/scan", headers=h, json={"type": "local", "target": "../../backend"}).status_code == 400
    assert client.post("/connectors/scan", headers=h, json={"type": "local", "target": ".."}).status_code == 400
    assert client.post("/connectors/scan", headers=h, json={"type": "github", "target": "not a repo; rm -rf"}).status_code == 422
    hv = login(t["users"]["viewer"])
    assert client.post("/connectors/scan", headers=hv, json={"type": "local", "target": "resume-screener"}).status_code == 403
    names = {c["id"] for c in client.get("/connectors", headers=h).json()}
    assert {"github", "local", "sdk"} <= names


# ------------------------------------------------------------------ SDK ingest + API keys
def test_api_key_lifecycle_and_sdk_report():
    t = make_tenant()
    admin, consultant = login(t["users"]["admin"]), login(t["users"]["consultant"])
    assert client.post("/ingest/keys", headers=consultant, json={"name": "x"}).status_code == 403   # admin only
    k = client.post("/ingest/keys", headers=admin, json={"name": "support-bot"}).json()
    assert k["key"].startswith("tvk_")
    with tenant_conn(t["id"]) as c:                                    # only a hash is stored
        row = c.execute(text("SELECT key_hash, prefix FROM api_keys")).one()
        assert row.key_hash != k["key"] and k["key"] not in row.key_hash and row.prefix == k["key"][:8]
    listed = client.get("/ingest/keys", headers=admin).json()
    assert listed[0]["name"] == "support-bot" and "key" not in listed[0] and "key_hash" not in listed[0]

    ik = {"X-Truvan-Key": k["key"]}
    body = {"name": "Support Bot", "owner": "CX Team", "vendor": "OpenAI", "models": ["gpt-4o-mini"],
            "usage": {"calls": 42, "input_tokens": 1000, "output_tokens": 500, "errors": 1}}
    r = client.post("/ingest/systems", headers=ik, json=body)
    assert r.status_code == 200 and r.json()["created"] == 1
    inv = {s["key"]: s for s in client.get("/systems", headers=consultant).json()}
    sdk = inv["support-bot"]["sources"]["sdk"]["data"]
    assert sdk["extras"]["calls"] == "42" and sdk["evidence"]["quote"].startswith("42 calls observed")
    assert client.post("/ingest/systems", headers=ik, json=body).json()["unchanged"] == 1      # idempotent

    assert client.post("/ingest/systems", json=body).status_code == 401
    assert client.post("/ingest/systems", headers={"X-Truvan-Key": "tvk_nope"}, json=body).status_code == 401
    assert client.post("/ingest/systems", headers=ik, json={"name": ""}).status_code == 422
    assert client.delete(f"/ingest/keys/{k['id']}", headers=admin).status_code == 200
    assert client.post("/ingest/systems", headers=ik, json=body).status_code == 401           # revoked
    with tenant_conn(t["id"]) as c:
        acts = {a for (a,) in c.execute(text("SELECT action FROM audit_log"))}
        assert {"apikey.create", "apikey.revoke", "sdk.report"} <= acts


def test_runtime_telemetry_exposes_shadow_ai():
    """An AI app seen only in telemetry, absent from the register, becomes a finding."""
    t = make_tenant()
    ingest(t["id"], policy=True)
    admin = login(t["users"]["admin"])
    key = client.post("/ingest/keys", headers=admin, json={"name": "k"}).json()["key"]
    client.post("/ingest/systems", headers={"X-Truvan-Key": key},
                json={"name": "Hidden Helper", "vendor": "OpenAI", "usage": {"calls": 9}})
    run_checks(t["id"], None, fake_llm)
    rows = {(r.rule_id, r.external_key) for r in findings_of(t["id"])}
    assert ("NOT_IN_REGISTER", "hidden-helper") in rows
    with tenant_conn(t["id"]) as c:
        msg = c.execute(text("SELECT message FROM findings WHERE rule_id='NOT_IN_REGISTER' AND message LIKE 'Hidden%'")).scalar()
    assert "runtime telemetry" in msg


# ------------------------------------------------------------------ insights endpoints used by the UI
def test_dashboard_and_system_detail_endpoints():
    t = make_tenant()
    ingest(t["id"])
    ingest_repos(t["id"])
    run_checks(t["id"], None, fake_llm)
    h = login(t["users"]["viewer"])
    d = client.get("/dashboard", headers=h).json()
    assert d["systems"]["total"] == 8 and d["systems"]["shadow_ai"] == 2          # Collections Voice Bot + Resume Screener
    # 10 findings: 6 need a human (4 escalated + 2 pending... plus the vendor conflict), and the two
    # structured-evidence code findings (shadow AI, missing owner) are auto-accepted without a human.
    assert d["systems"]["coverage"]["code"] == 3 and d["reviews"]["by_status"].get("auto_accepted") == 2
    assert d["reviews"]["open"] == 8 and d["reviews"]["escalated"] == 5
    assert d["audit_chain"]["ok"] is True and d["documents"]["extracted"] == 2
    inv = {s["key"]: s for s in client.get("/systems", headers=h).json()}
    detail = client.get(f"/systems/{inv['document-summariser']['id']}", headers=h).json()
    assert {v["source"] for v in detail["versions"]} == {"register", "document", "code"}
    assert any(f["rule_id"] == "SOURCE_CONFLICT_VENDOR" for f in detail["findings"])
    assert client.get("/systems/00000000-0000-0000-0000-000000000000", headers=h).status_code == 404
    assert client.get("/evals/latest", headers=h).status_code == 200
    o = client.get("/observability/summary", headers=h).json()
    assert {"status", "links", "metrics", "recent_traces"} <= set(o)
