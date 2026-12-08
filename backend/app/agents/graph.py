"""The checking agent as a LangGraph graph (visible as a run tree in LangSmith, and as spans in Langfuse/Tempo):

   load -> classify -> rules -> route -> persist -> END          (load -> END when there is nothing to check)

  load      read the tenant's unified inventory + policy requirements (tenant-scoped, RLS)
  classify  keyword rubric picks candidates; the LLM judge decides ONLY those (a rule beats a model elsewhere)
  rules     deterministic findings
  route     auto-accept / human review / escalate, by confidence, severity, conflicts, evidence
  persist   findings + review items + audit log, de-duplicated and idempotent
"""
from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.agents import checker
from app.db.audit import write_audit
from app.db.session import tenant_conn
from app.observability.logging import log
from app.observability.trace import trace_context, traced
from app.review import service


class CheckState(TypedDict, total=False):
    views: list
    requirements: list
    judgements: dict
    drafts: list
    routed: list
    summary: dict


def build_graph(tenant_id: str, actor_id: str | None, llm):
    @traced("check.load", "tool", capture=False)
    def load(state: CheckState) -> CheckState:
        with tenant_conn(tenant_id) as c:
            views, reqs = service.load_inventory(c), service.load_requirements(c)
        log.info("check_loaded", systems=len(views), requirements=len(reqs))
        return {"views": views, "requirements": reqs, "judgements": {}}

    @traced("check.classify", "agent", capture=False)
    def classify(state: CheckState) -> CheckState:
        cands = checker.risk_candidates(state["views"])
        by_id = {v.system_id: v for v in state["views"]}
        judgements = {sid: checker.judge_risk(by_id[sid], hits, llm) for sid, hits in cands.items()}
        log.info("check_classified", candidates=len(cands), judged_high=sum(j.high_risk for j in judgements.values()),
                 fallback=sum(j.origin == "rule" for j in judgements.values()))
        return {"judgements": judgements}

    @traced("check.rules", "tool", capture=False)
    def rules(state: CheckState) -> CheckState:
        drafts = checker.evaluate(state["views"], state["requirements"], state["judgements"])
        log.info("check_rules", findings=len(drafts))
        return {"drafts": drafts}

    @traced("check.route", "tool", capture=False)
    def route(state: CheckState) -> CheckState:
        return {"routed": [(d, checker.route(d)) for d in state["drafts"]]}

    @traced("check.persist", "tool", capture=False)
    def persist(state: CheckState) -> CheckState:
        with tenant_conn(tenant_id) as c:
            res = service.persist_run(c, tenant_id, actor_id, state["routed"])
            summary = {**res, "systems": len(state["views"]), "findings": len(state["drafts"]),
                       "llm_judgements": len(state["judgements"])}
            write_audit(c, tenant_id=tenant_id, actor_id=actor_id, action="check.run", entity_type="tenant",
                        entity_id=tenant_id, after=summary)
        log.info("check_persisted", **{k: v for k, v in summary.items() if not isinstance(v, dict)}, new=summary["new"])
        return {"summary": summary}

    g = StateGraph(CheckState)
    for name, fn in (("load", load), ("classify", classify), ("rules", rules), ("route", route), ("persist", persist)):
        g.add_node(name, fn)
    g.set_entry_point("load")
    g.add_conditional_edges("load", lambda s: "classify" if s.get("views") else "end",
                            {"classify": "classify", "end": END})
    g.add_edge("classify", "rules")
    g.add_edge("rules", "route")
    g.add_edge("route", "persist")
    g.add_edge("persist", END)
    return g.compile()


def run_checks(tenant_id: str, actor_id: str | None = None, llm=None) -> dict:
    """Run the full check for a tenant. `llm=None` skips the judge (keyword fallback, lower confidence)."""
    with trace_context(session_id=f"check-{tenant_id}", user_id=str(actor_id) if actor_id else None,
                       name="check_run", tags=["truvan", "check"], metadata={"tenant_id": tenant_id}):
        return _run(tenant_id, actor_id, llm)


@traced("agent.check", "chain", capture=False)
def _run(tenant_id, actor_id, llm) -> dict:
    out = build_graph(tenant_id, actor_id, llm).invoke({})
    return out.get("summary") or {"systems": 0, "findings": 0, "new": {}, "unchanged": 0, "superseded": 0}
