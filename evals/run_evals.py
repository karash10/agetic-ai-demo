"""Eval harness: runs the REAL pipeline (parse -> redact -> extract -> persist -> check -> route) on labelled cases
in throwaway tenants and scores it against gold labels.

    python -m evals.run_evals --mode oracle     # deterministic: a scripted "perfect LLM". Tests everything except the model.
    python -m evals.run_evals --mode live       # the real model from backend/.env. Tests the model too.
    python -m evals.run_evals --cases globex,clean --publish

Why two modes: oracle proves the plumbing (parsing, redaction, rules, routing, DB) is exactly right and gives a
fast CI regression gate; live measures how much of the score is the model's doing.
Each run writes evals/results/run_<ts>.json + latest.json + latest.md.
"""
import argparse
import hashlib
import json
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402

from app.agents.schemas import key_of  # noqa: E402
from app.auth import hash_password  # noqa: E402
from app.config import settings  # noqa: E402
from app.db.session import admin_engine, tenant_conn  # noqa: E402

DATASET = Path(__file__).parent / "dataset"
RESULTS = Path(settings.evals_dir)


# ------------------------------------------------------------------------------------------------ cases
def acme_case() -> dict:
    exp = json.loads((ROOT / "samples/acme/expected.json").read_text(encoding="utf-8"))
    sysmap = {f["system"]: key_of(f["system"]) for f in exp["findings"] + exp["code_scan_findings"]}
    fid = {f["id"]: (f["rule"], key_of(f["system"])) for f in exp["findings"] + exp["code_scan_findings"]}
    return dict(
        name="acme", description="Main demo: policy PDF + register XLSX + 3 repos (code scan, shadow AI, secret).",
        policy=ROOT / "samples/acme/Acme_AI_Policy.pdf", register=ROOT / "samples/acme/Acme_AI_Register.xlsx",
        repos=sorted(p.name for p in (ROOT / "samples/acme/repos").iterdir() if p.is_dir()),
        findings=[{"rule": r, "system": s} for r, s in fid.values()],
        expected_routing={f"{fid[k][0]}|{fid[k][1]}": v for k, v in exp["expected_routing"].items()},
        pii_strings=exp["pii_strings"], register_systems=exp["register_systems"],
        policy_facts={
            "Credit Scoring Engine": {"owner": ["Retail Credit"], "risk_tier": ["high"], "human_oversight": ["full", "partial"], "customer_facing": None},
            "Customer Support Chatbot": {"owner": ["Digital Channels"], "risk_tier": ["medium"], "human_oversight": ["partial", "full"], "customer_facing": True},
            "Fraud Detection Model": {"owner": ["Payments"], "risk_tier": ["high"], "human_oversight": ["full", "partial"], "customer_facing": None},
            "Document Summariser": {"owner": ["Operations"], "risk_tier": ["low"], "human_oversight": ["unknown", "none", "partial"], "customer_facing": False},
            "Collections Voice Bot": {"owner": ["Recoveries"], "risk_tier": ["medium"], "human_oversight": ["unknown", "none"], "customer_facing": True},
        },
        requirements=[
            {"type": "owner", "quote": "must be recorded in the AI Register with a named business owner"},
            {"type": "human_oversight", "quote": "must have human oversight"},
            {"type": "human_escalation", "quote": "must provide the customer a clear route to a human agent"},
            {"type": "risk_assessment", "quote": "must complete a documented risk assessment before go-live"},
            {"type": "data_protection", "quote": "must be redacted before it is shared with any external vendor"},
        ],
    )


def dataset_case(name: str) -> dict:
    d = DATASET / name
    g = json.loads((d / "gold.json").read_text(encoding="utf-8"))
    return dict(name=name, description=g["description"], policy=d / "policy.pdf", register=d / "register.xlsx", repos=[],
                findings=g["findings"], expected_routing=g["expected_routing"], pii_strings=g["pii_strings"],
                register_systems=g["register_systems"], policy_facts=g["policy_facts"], requirements=g["requirements"],
                high_risk_systems=g.get("high_risk_systems", []))


def load_cases(names: list[str]) -> list[dict]:
    out = []
    for n in names:
        out.append(acme_case() if n == "acme" else dataset_case(n))
    return out


# ------------------------------------------------------------------------------------------------ oracle LLM
def _nrm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\"'“”‘’]", "", s or "")).strip().lower()


def make_oracle(case: dict):
    misclassified = {f["system"] for f in case["findings"] if f["rule"] == "RISK_MISCLASSIFIED"}
    misclassified = {key_of(s) for s in misclassified}

    def llm(messages: list[dict]) -> str:
        sys_prompt, user = messages[0]["content"], messages[-1]["content"]
        if sys_prompt.startswith("You are a governance risk classifier"):
            rec = json.loads(user)
            high = key_of(rec.get("name", "")) in misclassified
            return json.dumps({"high_risk": high, "confidence": 0.9, "reason": "oracle verdict from gold labels",
                               "quote": str(rec.get("name", ""))[:60]})
        marks = list(re.finditer(r"^\[([^\]\n]+)\] ", user, flags=re.M))   # a segment can span several lines
        lines = [(m.group(1), _nrm(user[m.end():(marks[i + 1].start() if i + 1 < len(marks) else len(user))]))
                 for i, m in enumerate(marks)]
        systems, reqs = [], []
        for name, f in case["policy_facts"].items():
            for ref, line in lines:
                i = line.lower().find(name.lower())
                if i >= 0:
                    quote = _nrm(line[i:i + 160])
                    systems.append({"name": name, "owner": f["owner"][0], "risk_tier": f["risk_tier"][0],
                                    "human_oversight": f["human_oversight"][0], "customer_facing": f.get("customer_facing"),
                                    "confidence": 0.95, "evidence": {"ref": ref, "quote": quote}})
                    break
        for n, rq in enumerate(case["requirements"], 1):
            q = _nrm(rq["quote"])
            for ref, line in lines:
                if q in _nrm(line):
                    applies = {"human_oversight": "high", "human_escalation": "customer_facing"}.get(rq["type"], "all")
                    reqs.append({"id": f"R{n}", "text": q, "applies_to": applies, "type": rq["type"],
                                 "confidence": 0.95, "evidence": {"ref": ref, "quote": q}})
                    break
        return json.dumps({"systems": systems, "requirements": reqs})

    return llm


class Recorder:
    """Wraps an LLM callable; remembers every message sent (for the PII-leak check) and counts calls."""

    def __init__(self, inner):
        self.inner, self.sent, self.calls = inner, [], 0

    def __call__(self, messages):
        self.calls += 1
        self.sent.append(json.dumps(messages, ensure_ascii=False))
        return self.inner(messages)


# ------------------------------------------------------------------------------------------------ run one case
def make_tenant(label: str) -> str:
    tid = str(uuid.uuid4())
    slug = f"eval-{label}-{uuid.uuid4().hex[:6]}"
    with admin_engine.begin() as c:
        c.execute(text("INSERT INTO tenants(id, slug, name) VALUES (:i, :s, :n)"), {"i": tid, "s": slug, "n": slug})
        c.execute(text("INSERT INTO users(tenant_id, email, password_hash, role) VALUES (:t, :e, :p, 'admin')"),
                  {"t": tid, "e": f"eval@{slug}.test", "p": hash_password(uuid.uuid4().hex)})
    return tid


def upload(tid: str, path: Path) -> str:
    data = path.read_bytes()
    with tenant_conn(tid) as c:
        doc_id = str(c.execute(text("""INSERT INTO documents(tenant_id, filename, sha256, size_bytes)
                                       VALUES (:t, :f, :h, :n) RETURNING id"""),
                               {"t": tid, "f": path.name, "h": hashlib.sha256(data).hexdigest(), "n": len(data)}).scalar())
        folder = Path(settings.upload_dir) / tid
        folder.mkdir(parents=True, exist_ok=True)
        stored = folder / f"{doc_id}{path.suffix.lower()}"
        stored.write_bytes(data)
        c.execute(text("UPDATE documents SET stored_path=:p WHERE id=:i"), {"p": str(stored), "i": doc_id})
    return doc_id


def run_case(case: dict, llm, tag: str) -> dict:
    from app.adapters.code_scan import CodeScanAdapter
    from app.agents.graph import run_checks
    from app.docs.pipeline import persist_systems, process_document

    tid = make_tenant(f"{tag}-{case['name']}")
    statuses = {}
    for kind in ("register", "policy"):
        statuses[kind] = process_document(tid, upload(tid, case[kind]), None, llm)
    for repo in case["repos"]:
        recs, _ = CodeScanAdapter("local", repo, root=ROOT / "samples/acme/repos" / repo).scan()
        with tenant_conn(tid) as c:
            persist_systems(c, tid, f"scan:{repo}", None, "code", recs)
    run_checks(tid, None, llm)

    with tenant_conn(tid) as c:
        rows = c.execute(text("""SELECT f.rule_id, s.external_key AS key, ri.status FROM findings f
                                 JOIN ai_systems s ON s.id = f.system_id JOIN review_items ri ON ri.finding_id = f.id
                                 WHERE ri.status <> 'superseded'""")).all()
        vers = c.execute(text("""SELECT s.external_key AS key, v.source, v.data FROM ai_system_versions v
                                 JOIN ai_systems s ON s.id = v.system_id ORDER BY v.version""")).all()
        docs = c.execute(text("SELECT extraction, redaction_stats FROM documents")).all()
        evidence = c.execute(text("SELECT message, evidence FROM findings")).all()

    # ---- findings
    got = {(r.rule_id, r.key): r.status for r in rows}
    gold = {(f["rule"], key_of(f["system"])) for f in case["findings"]}
    tp, fp, fn = gold & got.keys(), got.keys() - gold, gold - got.keys()

    # ---- extraction vs gold facts
    by_src: dict[tuple, dict] = {}
    for v in vers:
        by_src[(v.key, v.source)] = v.data
    n_sys = hit_sys = o_n = o_ok = r_n = r_ok = h_n = h_ok = 0
    for name, f in case["policy_facts"].items():
        n_sys += 1
        d = by_src.get((key_of(name), "document"))
        if not d:
            continue
        hit_sys += 1
        o_n += 1; o_ok += any(_nrm(x) in _nrm(d.get("owner") or "") and d.get("owner") for x in f["owner"])
        r_n += 1; r_ok += d.get("risk_tier") in f["risk_tier"]
        h_n += 1; h_ok += d.get("human_oversight") in f["human_oversight"]
    for name in case["register_systems"]:
        n_sys += 1
        hit_sys += (key_of(name), "register") in by_src
    ext_reqs = [q for d in docs for q in ((d.extraction or {}).get("requirements") or [])]
    q_ok = sum(1 for g in case["requirements"]
               if any(q.get("type") == g["type"] or _nrm(g["quote"]) in _nrm(q.get("text", "")) for q in ext_reqs))

    # ---- redaction leaks: did any PII string reach the LLM or get stored?
    artifacts = json.dumps([[d.extraction, d.redaction_stats] for d in docs], default=str) + \
        json.dumps([v.data for v in vers], default=str) + json.dumps([[e.message, e.evidence] for e in evidence], default=str)
    sent = " ".join(getattr(llm, "sent", []))
    leaks = [{"value": p, "where": w} for p in case["pii_strings"]
             for w, blob in (("llm_prompt", sent), ("stored", artifacts)) if p in blob]

    # ---- routing agreement
    exp = case["expected_routing"]
    routed = [(k, v) for k, v in exp.items() if tuple(k.split("|")) in got]
    agree = sum(1 for k, v in routed if got[tuple(k.split("|"))] == v)

    return dict(
        name=case["name"], description=case["description"], tenant=tid, statuses=statuses,
        findings=dict(tp=len(tp), fp=len(fp), fn=len(fn),
                      misses=[{"rule": r, "system": s} for r, s in sorted(fn)],
                      false_positives=[{"rule": r, "system": s, "status": got[(r, s)]} for r, s in sorted(fp)]),
        extraction=dict(system_recall=_ratio(hit_sys, n_sys), owner_accuracy=_ratio(o_ok, o_n),
                        risk_accuracy=_ratio(r_ok, r_n), oversight_accuracy=_ratio(h_ok, h_n),
                        requirements_recall=_ratio(q_ok, len(case["requirements"])),
                        _n=dict(sys=(hit_sys, n_sys), owner=(o_ok, o_n), risk=(r_ok, r_n), over=(h_ok, h_n),
                                req=(q_ok, len(case["requirements"])))),
        redaction=dict(pii_checked=len(case["pii_strings"]), leaks=leaks),
        routing_agreement=_ratio(agree, len(routed)) if routed else None, _routing=(agree, len(routed)),
        _tp=sorted(tp), _fp=sorted(fp), _fn=sorted(fn),
    )


def _ratio(a, b):
    return round(a / b, 4) if b else None


# ------------------------------------------------------------------------------------------------ aggregate
def aggregate(cases: list[dict], mode: str, seconds: float, llm_calls: int, tokens: int) -> dict:
    tp = sum(c["findings"]["tp"] for c in cases)
    fp = sum(c["findings"]["fp"] for c in cases)
    fn = sum(c["findings"]["fn"] for c in cases)
    p, r = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = round(2 * p * r / (p + r), 4) if p and r else (0.0 if tp + fp + fn else 1.0)
    if tp + fp == 0:
        p = 1.0 if fn == 0 else 0.0
    if tp + fn == 0:
        r = 1.0

    def agg(key):
        a = sum(c["extraction"]["_n"][key][0] for c in cases)
        b = sum(c["extraction"]["_n"][key][1] for c in cases)
        return _ratio(a, b)

    rt = [c["_routing"] for c in cases]
    by_rule: dict[str, Counter] = defaultdict(Counter)
    for c in cases:
        for rule, _ in c["_tp"]: by_rule[rule]["tp"] += 1
        for rule, _ in c["_fp"]: by_rule[rule]["fp"] += 1
        for rule, _ in c["_fn"]: by_rule[rule]["fn"] += 1
    rules = [dict(rule=k, tp=v["tp"], fp=v["fp"], fn=v["fn"],
                  precision=_ratio(v["tp"], v["tp"] + v["fp"]) if v["tp"] + v["fp"] else None,
                  recall=_ratio(v["tp"], v["tp"] + v["fn"]) if v["tp"] + v["fn"] else None)
             for k, v in sorted(by_rule.items())]
    clean = []
    for c in cases:
        c = {k: v for k, v in c.items() if not k.startswith("_")}
        c["extraction"] = {k: v for k, v in c["extraction"].items() if not k.startswith("_")}
        clean.append(c)
    return dict(
        run_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), mode=mode,
        model=("oracle (scripted gold answers)" if mode == "oracle" else settings.llm_model),
        summary=dict(findings=dict(precision=p, recall=r, f1=f1, tp=tp, fp=fp, fn=fn),
                     extraction=dict(system_recall=agg("sys"), owner_accuracy=agg("owner"), risk_accuracy=agg("risk"),
                                     oversight_accuracy=agg("over"), requirements_recall=agg("req")),
                     redaction=dict(pii_checked=sum(c["redaction"]["pii_checked"] for c in cases),
                                    leaks=sum(len(c["redaction"]["leaks"]) for c in cases)),
                     routing=dict(agreement=_ratio(sum(a for a, _ in rt), sum(b for _, b in rt))),
                     runtime=dict(seconds=round(seconds, 1), llm_calls=llm_calls, tokens=tokens)),
        by_rule=rules, cases=clean)


def markdown(res: dict) -> str:
    s = res["summary"]
    f = s["findings"]
    pct = lambda x: "n/a" if x is None else f"{x:.0%}"  # noqa: E731
    out = [f"# Eval run - {res['run_at']}", f"mode: **{res['mode']}**  model: `{res['model']}`", "",
           f"**Findings** precision {pct(f['precision'])} - recall {pct(f['recall'])} - F1 {pct(f['f1'])} "
           f"(TP {f['tp']}, FP {f['fp']}, FN {f['fn']})",
           f"**Extraction** systems {pct(s['extraction']['system_recall'])}, owner {pct(s['extraction']['owner_accuracy'])}, "
           f"risk {pct(s['extraction']['risk_accuracy'])}, oversight {pct(s['extraction']['oversight_accuracy'])}, "
           f"requirements {pct(s['extraction']['requirements_recall'])}",
           f"**Redaction** {s['redaction']['leaks']} leaks across {s['redaction']['pii_checked']} PII strings",
           f"**Routing** agreement {pct(s['routing']['agreement'])}  - "
           f"**Runtime** {s['runtime']['seconds']}s, {s['runtime']['llm_calls']} LLM calls, {s['runtime']['tokens']} tokens", "",
           "| rule | TP | FP | FN | precision | recall |", "|---|---|---|---|---|---|"]
    out += [f"| {r['rule']} | {r['tp']} | {r['fp']} | {r['fn']} | {pct(r['precision'])} | {pct(r['recall'])} |" for r in res["by_rule"]]
    out += ["", "## Cases"]
    for c in res["cases"]:
        fi = c["findings"]
        out.append(f"- **{c['name']}**: TP {fi['tp']} FP {fi['fp']} FN {fi['fn']} - routing {pct(c['routing_agreement'])} "
                   f"- leaks {len(c['redaction']['leaks'])}")
        out += [f"    - missed: {m['rule']} / {m['system']}" for m in fi["misses"]]
        out += [f"    - false positive: {m['rule']} / {m['system']}" for m in fi["false_positives"]]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------ publish
def publish(res: dict) -> None:
    """Push scores to Langfuse and the case list to LangSmith. Both optional and failure-tolerant."""
    s = res["summary"]
    if settings.langfuse_public_key and settings.langfuse_secret_key:
        try:
            from langfuse import Langfuse
            lf = Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
                          host=settings.langfuse_host)
            with lf.start_as_current_span(name=f"eval_run:{res['mode']}") as span:
                for k, v in (("eval_precision", s["findings"]["precision"]), ("eval_recall", s["findings"]["recall"]),
                             ("eval_f1", s["findings"]["f1"]), ("eval_pii_leaks", s["redaction"]["leaks"])):
                    if v is not None:
                        span.score_trace(name=k, value=float(v))
            lf.flush()
            print("langfuse: scores pushed")
        except Exception as e:  # noqa: BLE001
            print("langfuse: skipped:", e)
    if settings.langsmith_api_key:
        try:
            from langsmith import Client
            cl = Client(api_key=settings.langsmith_api_key)
            name = "aigov-lite-evals"
            ds = cl.read_dataset(dataset_name=name) if cl.has_dataset(dataset_name=name) else cl.create_dataset(
                name, description="AI Governance governance-check eval cases")
            cl.create_examples(dataset_id=ds.id, examples=[
                {"inputs": {"case": c["name"], "description": c["description"]},
                 "outputs": {"tp": c["findings"]["tp"], "fp": c["findings"]["fp"], "fn": c["findings"]["fn"]}}
                for c in res["cases"]])
            print("langsmith: dataset updated")
        except Exception as e:  # noqa: BLE001
            print("langsmith: skipped:", e)


# ------------------------------------------------------------------------------------------------ main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["oracle", "live"], default="oracle")
    ap.add_argument("--cases", default="acme,globex,clean,adversarial")
    ap.add_argument("--publish", action="store_true")
    a = ap.parse_args()
    if not (DATASET / "globex" / "gold.json").exists():
        from evals import dataset_gen
        dataset_gen.main()

    if a.mode == "live":
        from app.observability.setup import init_observability
        init_observability()
    from app.llm.client import USAGE

    cases = load_cases([c.strip() for c in a.cases.split(",") if c.strip()])
    tag = datetime.now().strftime("%m%d%H%M%S")
    t0, results, calls = time.time(), [], 0
    u0 = dict(USAGE)
    for case in cases:
        if a.mode == "oracle":
            llm = Recorder(make_oracle(case))
        else:
            from app.agents.extract import _default_llm
            llm = Recorder(_default_llm)
        print(f"[{case['name']}] running ...", flush=True)
        r = run_case(case, llm, tag)
        calls += llm.calls
        results.append(r)
        fi = r["findings"]
        print(f"[{case['name']}] TP {fi['tp']} FP {fi['fp']} FN {fi['fn']}  leaks {len(r['redaction']['leaks'])}", flush=True)
    tokens = (USAGE["input_tokens"] - u0["input_tokens"]) + (USAGE["output_tokens"] - u0["output_tokens"])
    res = aggregate(results, a.mode, time.time() - t0, calls, tokens)

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    body = json.dumps(res, indent=2)
    (RESULTS / f"run_{stamp}_{a.mode}.json").write_text(body, encoding="utf-8")
    (RESULTS / "latest.json").write_text(body, encoding="utf-8")
    (RESULTS / "latest.md").write_text(markdown(res), encoding="utf-8")
    print("\n" + markdown(res))
    if a.publish:
        publish(res)
    if a.mode == "live":
        from app.observability.setup import flush_observability
        flush_observability()
    s = res["summary"]
    sys.exit(0 if s["findings"]["fn"] == 0 and s["findings"]["fp"] == 0 and s["redaction"]["leaks"] == 0 else 1)


if __name__ == "__main__":
    main()
