"""Reset the Acme demo tenant to a known, demo-ready state.

    python -m scripts.demo_seed            # replay mode: no LLM needed, fast, identical every time (default)
    python -m scripts.demo_seed --live     # use the real model for policy extraction + risk judge (~minutes on a free model)

What it does (as the DB owner, because it must delete rows the app role may not):
  1. deletes Acme's documents, systems, versions, findings and review items.
     The AUDIT LOG IS NEVER TOUCHED: it is append-only, so earlier demo history stays and the hash chain stays valid.
     (ai_system_versions is immutable via a trigger; the seed disables that one trigger inside the transaction and re-enables it.)
  2. uploads the sample register (rule-based extraction, no LLM) and the sample policy,
  3. scans the three sample repos, 4. runs the checker. Replay mode answers LLM calls with the gold labels the
     eval suite uses ("recorded" answers), so the demo is reproducible without network.
Leaves a review queue full of pending/escalated items ready to approve in the UI.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402

from app.db.session import admin_engine  # noqa: E402


def reset(tid: str) -> None:
    with admin_engine.begin() as c:
        p = {"t": tid}
        c.execute(text("DELETE FROM review_items WHERE tenant_id=:t"), p)
        c.execute(text("DELETE FROM findings WHERE tenant_id=:t"), p)
        c.execute(text("ALTER TABLE ai_system_versions DISABLE TRIGGER versions_block_mutation"))
        c.execute(text("DELETE FROM ai_system_versions WHERE tenant_id=:t"), p)
        c.execute(text("ALTER TABLE ai_system_versions ENABLE TRIGGER versions_block_mutation"))
        c.execute(text("DELETE FROM ai_systems WHERE tenant_id=:t"), p)
        c.execute(text("DELETE FROM documents WHERE tenant_id=:t"), p)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--tenant", default="acme-bank")
    a = ap.parse_args()
    if a.live:
        from app.observability.setup import init_observability
        init_observability()

    from app.adapters.code_scan import CodeScanAdapter
    from app.agents.extract import _default_llm
    from app.agents.graph import run_checks
    from app.db.session import tenant_conn
    from app.docs.pipeline import persist_systems, process_document
    from evals.run_evals import acme_case, make_oracle, upload

    with admin_engine.connect() as c:
        tid = str(c.execute(text("SELECT id FROM tenants WHERE slug=:s"), {"s": a.tenant}).scalar())
        actor = c.execute(text("SELECT id FROM users WHERE tenant_id=:t AND role='admin' ORDER BY email LIMIT 1"),
                          {"t": tid}).scalar()
    actor = str(actor)
    case = acme_case()
    llm = _default_llm if a.live else make_oracle(case)

    reset(tid)
    print("reset done; processing documents ...")
    for kind in ("register", "policy"):
        print(f"  {kind}:", process_document(tid, upload(tid, case[kind]), actor, llm))
    for repo in case["repos"]:
        recs, _ = CodeScanAdapter("local", repo, root=ROOT / "samples/acme/repos" / repo).scan()
        with tenant_conn(tid) as c:
            persist_systems(c, tid, f"scan:{repo}", actor, "code", recs)
    print("  scanned repos:", ", ".join(case["repos"]))
    print("  checks:", run_checks(tid, actor, llm))
    print("\nDemo ready. Log in as consultant@acme.test / demo1234 (client view: viewer@acme.test).")


if __name__ == "__main__":
    main()
