"""Run the pipeline on a file with the real LLM and print a readable summary (no DB).
Usage:  python -m app.agents.cli ../samples/acme/Acme_AI_Policy.pdf [--json]
"""
import json
import sys
import time
from pathlib import Path

from app.observability.setup import flush_observability, init_observability

init_observability()   # traces, metrics, logs, Langfuse, LangSmith: same wiring as the API

from app.config import settings  # noqa: E402
from app.docs.pipeline import run_pipeline  # noqa: E402


def main() -> None:
    path = Path(sys.argv[1])
    t0 = time.time()
    res, red = run_pipeline(path.read_bytes(), path.name)
    print(f"model={settings.llm_model}  {time.time() - t0:.1f}s  redactions={red['counts']}")
    print(f"stats={ {k: v for k, v in res.stats.items() if k != 'errors'} }")
    if res.stats.get("errors"):
        print("errors:", res.stats["errors"])
    print(f"\nSYSTEMS ({len(res.systems)})")
    for s in res.systems:
        ev = "ok" if s.evidence and s.evidence.verified else "UNVERIFIED"
        print(f"  - {s.name:30} owner={s.owner!s:28.28} risk={s.risk_tier:7} oversight={s.human_oversight:8} "
              f"cust={s.customer_facing!s:5} conf={s.confidence:.2f} evidence={ev} [{s.method}]")
    print(f"\nREQUIREMENTS ({len(res.requirements)})")
    for q in res.requirements:
        print(f"  - {q.id:4} [{q.type}/{q.applies_to}] conf={q.confidence:.2f}  {q.text[:100]}")
    if "--json" in sys.argv:
        print(json.dumps(res.to_json(), indent=2))
    flush_observability()


if __name__ == "__main__":
    main()
