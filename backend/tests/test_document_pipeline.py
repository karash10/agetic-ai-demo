"""Document pipeline tests. The LLM is faked, so these are deterministic and offline;
live-model behaviour is checked separately (tests/live or app.agents.cli)."""
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from app.agents.extract import extract, map_headers, merge_systems
from app.agents.schemas import AISystemRecord
from app.db.migrate import migrate
from app.db.session import tenant_conn
from app.docs.parse import ParseError, parse_document
from app.docs.pipeline import persist_systems, process_document, run_pipeline
from app.docs.redact import Redactor, redact_document
from app.llm.client import extract_json
from app.seed import seed
from helpers import make_tenant

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "acme"
POLICY = (SAMPLES / "Acme_AI_Policy.pdf").read_bytes()
REGISTER = (SAMPLES / "Acme_AI_Register.xlsx").read_bytes()
EXPECTED = json.loads((SAMPLES / "expected.json").read_text())


def no_llm(_):
    raise AssertionError("the LLM must not be called for a structured register")


# ---------------- parsing ----------------
def test_parse_pdf_and_xlsx():
    pdf = parse_document(POLICY, "p.pdf")
    assert pdf.kind == "pdf" and "Credit Scoring Engine" in pdf.full_text()
    x = parse_document(REGISTER, "r.xlsx")
    assert x.kind == "xlsx" and len(x.tables[0].rows) == 6
    assert x.segments[0].ref == "AI Register!R2"


def test_parse_rejects_bad_input():
    with pytest.raises(ParseError):
        parse_document(b"not a pdf", "x.pdf")
    with pytest.raises(ParseError):
        parse_document(b"x", "x.exe")


# ---------------- redaction ----------------
def test_pii_is_removed_from_everything():
    for data, name in ((POLICY, "p.pdf"), (REGISTER, "r.xlsx")):
        red, _ = redact_document(parse_document(data, name))
        blob = red.full_text() + json.dumps([t.rows for t in red.tables])
        for pii in EXPECTED["pii_strings"]:
            assert pii not in blob, f"{pii} leaked through redaction in {name}"


def test_placeholders_are_stable_and_counted_once():
    r = Redactor()
    a = r.text("mail a@x.com then a@x.com and b@y.com")
    assert a == "mail [EMAIL_1] then [EMAIL_1] and [EMAIL_2]"
    assert r.counts["EMAIL"] == 2


def test_card_requires_luhn_and_phone_formats():
    r = Redactor()
    assert "[CARD_1]" in r.text("card 4111 1111 1111 1111")
    assert "[CARD" not in r.text("order 1234 5678 9012 3456")   # fails Luhn -> not a card
    assert "[PHONE_1]" in r.text("call +91 98765 43210")
    assert "[PHONE_" in r.text("or +91 22 4000 1234")
    assert "[PAN_1]" in r.text("PAN ABCDE1234F")
    assert "[SECRET_1]" in r.text("key sk-or-v1-abcdefghijklmnop1234")


# ---------------- deterministic register path ----------------
def test_header_mapping():
    m = map_headers(["System Name", "Business Owner", "Purpose", "Risk Tier", "Customer Facing", "Human Oversight"])
    assert m["name"] == "System Name" and m["owner"] == "Business Owner" and m["risk_tier"] == "Risk Tier"
    assert m["customer_facing"] == "Customer Facing" and m["human_oversight"] == "Human Oversight"


def test_register_extracted_without_llm():
    red, _ = redact_document(parse_document(REGISTER, "r.xlsx"))
    res = extract(red, no_llm)
    assert res.stats["llm_calls"] == 0
    by = {s.name: s for s in res.systems}
    assert set(by) == set(EXPECTED["register_systems"])
    assert by["Fraud Detection Model"].owner is None                       # blank cell stays null, not guessed
    assert by["Fraud Detection Model"].risk_tier == "high"
    assert by["Customer Support Chatbot"].customer_facing is True
    assert by["Customer Support Chatbot"].human_oversight == "none"
    assert by["Credit Scoring Engine"].evidence.ref == "AI Register!R2"
    assert "[EMAIL_1]" in by["Credit Scoring Engine"].owner                # redacted before storage


# ---------------- LLM path (faked) ----------------
GOOD = {"systems": [
    {"name": "Credit Scoring Engine", "owner": "Priya Sharma", "purpose": None, "risk_tier": "High",
     "data_used": None, "customer_facing": "no", "human_oversight": "full", "vendor": None, "confidence": 0.9,
     "evidence": {"ref": "p1", "quote": "human approves every decline"}},
    {"name": "Phantom Bot", "owner": "Nobody", "risk_tier": "low", "confidence": 0.95,
     "evidence": {"ref": "p1", "quote": "this sentence is not in the document at all"}},
], "requirements": [
    {"id": "R1", "text": "Every AI system must be recorded in the AI Register with a named business owner.",
     "applies_to": "all", "type": "owner", "confidence": 0.9,
     "evidence": {"ref": "p1", "quote": "recorded in the AI Register with a named business owner"}},
    {"text": "x"},                                    # too short -> dropped, not fatal
]}


def test_llm_path_normalises_verifies_and_drops():
    red, _ = redact_document(parse_document(POLICY, "p.pdf"))
    res = extract(red, lambda m: json.dumps(GOOD))
    by = {s.name: s for s in res.systems}
    cs = by["Credit Scoring Engine"]
    assert cs.risk_tier == "high" and cs.customer_facing is False and cs.data_used == []
    assert cs.evidence.verified is True and "evidence_unverified" not in cs.flags
    ph = by["Phantom Bot"]                             # hallucinated quote -> flagged and heavily discounted
    assert ph.evidence.verified is False and "evidence_unverified" in ph.flags
    assert ph.confidence < 0.5 < cs.confidence
    assert len(res.requirements) == 1 and res.requirements[0].evidence.verified
    assert res.stats["dropped_items"] == 1 and res.stats["unverified_evidence"] == 1


def test_invalid_json_triggers_repair_then_succeeds():
    calls = []

    def flaky(messages):
        calls.append(messages)
        return "Sure! here you go: {not json" if len(calls) == 1 else "```json\n" + json.dumps(GOOD) + "\n```"

    red, _ = redact_document(parse_document(POLICY, "p.pdf"))
    res = extract(red, flaky)
    assert res.stats["repairs"] == 1 and len(res.systems) == 2
    assert "not usable" in calls[1][-1]["content"]


def test_gives_up_gracefully_when_model_never_returns_json():
    red, _ = redact_document(parse_document(POLICY, "p.pdf"))
    res = extract(red, lambda m: "I cannot help with that")
    assert res.systems == [] and res.stats["failed_chunks"] >= 1 and res.stats["repairs"] == 2


def test_extract_json_tolerates_model_noise():
    assert extract_json('<think>hmm</think>```json\n{"a": 1}\n``` done') == {"a": 1}
    assert extract_json('Result: {"a": {"b": 2}} thanks') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_merge_prefers_confident_and_fills_gaps():
    a = AISystemRecord(name="X Bot", owner=None, risk_tier="high", confidence=0.9, data_used=["a"])
    b = AISystemRecord(name="x-bot", owner="Ann", risk_tier="low", confidence=0.4, data_used=["b"])
    (m,) = merge_systems([a, b])
    assert m.risk_tier == "high" and m.owner == "Ann" and m.data_used == ["a", "b"]


# ---------------- persistence + end to end (DB) ----------------
@pytest.fixture(scope="module")
def tenants():
    migrate()
    return seed()


def test_persist_versions_only_on_change(tenants):
    t = make_tenant()["id"]                      # throwaway tenant, not a demo tenant
    r = AISystemRecord(name=f"Versioned Bot {pytest.importorskip('uuid').uuid4()}", owner="A", method="rule")
    with tenant_conn(t) as c:
        assert persist_systems(c, t, "doc-a", None, "register", [r])["created"] == 1
        assert persist_systems(c, t, "doc-b", None, "register", [r])["unchanged"] == 1
        r2 = r.model_copy(update={"owner": "B"})
        assert persist_systems(c, t, "doc-c", None, "register", [r2])["new_versions"] == 1
        rows = c.execute(text("SELECT version FROM ai_system_versions v JOIN ai_systems s ON s.id=v.system_id "
                              "WHERE s.external_key=:k ORDER BY version"), {"k": r.key}).scalars().all()
    assert rows == [1, 2]


def test_end_to_end_register_upload_via_api(tenants):
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    tok = client.post("/auth/login", json={"email": "consultant@acme.test", "password": "demo1234"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    r = client.post("/documents?sync=true", headers=h, files={"file": ("Acme_AI_Register.xlsx", REGISTER)})
    assert r.status_code == 202 and r.json()["status"] == "extracted", r.text
    doc = client.get(f"/documents/{r.json()['id']}", headers=h).json()
    assert doc["kind"] == "register" and doc["redaction_stats"]["total"] >= 2
    assert len(doc["extraction"]["systems"]) == 6
    blob = json.dumps(doc)
    assert all(p not in blob for p in EXPECTED["pii_strings"])           # nothing sensitive stored
    inv = client.get("/systems", headers=h).json()
    assert {"credit-scoring-engine", "fraud-detection-model"} <= {s["key"] for s in inv}
    # another tenant must not see Acme's inventory
    t2 = client.post("/auth/login", json={"email": "consultant@globex.test", "password": "demo1234"}).json()["access_token"]
    other = client.get("/systems", headers={"Authorization": f"Bearer {t2}"}).json()
    assert "credit-scoring-engine" not in {s["key"] for s in other}
    # viewers cannot upload
    tv = client.post("/auth/login", json={"email": "viewer@acme.test", "password": "demo1234"}).json()["access_token"]
    assert client.post("/documents", headers={"Authorization": f"Bearer {tv}"},
                       files={"file": ("a.xlsx", REGISTER)}).status_code == 403
    assert client.post("/documents", headers=h, files={"file": ("evil.exe", b"MZ")}).status_code == 415
