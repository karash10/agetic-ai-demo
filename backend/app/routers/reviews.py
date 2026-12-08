from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from app.agents.extract import _default_llm
from app.agents.graph import run_checks
from app.auth import User, current_user, require_role
from app.db.session import tenant_conn
from app.review import service

router = APIRouter(tags=["review"])

_LIST_SQL = """
SELECT ri.id, ri.status, ri.escalation_level, ri.routing_reason, ri.created_at, ri.decided_at, ri.decided_by,
       ri.decision_reason, ri.edited_value, ri.trace_id,
       f.id AS finding_id, f.rule_id, f.origin, f.severity, f.confidence, f.message, f.evidence, f.conflict,
       s.external_key AS system_key,
       (SELECT v.data->>'name' FROM ai_system_versions v WHERE v.system_id = s.id ORDER BY v.version DESC LIMIT 1) AS system_name
FROM review_items ri JOIN findings f ON f.id = ri.finding_id LEFT JOIN ai_systems s ON s.id = f.system_id
{where}
ORDER BY CASE ri.status WHEN 'escalated' THEN 0 WHEN 'pending' THEN 1 ELSE 2 END,
         CASE f.severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, ri.created_at
LIMIT 500"""


@router.post("/checks/run")
def run(use_llm: bool = True, user: User = Depends(require_role("admin", "consultant"))):
    """Check the tenant's inventory against the policy. May take a minute when the LLM judge is used."""
    return run_checks(user.tenant_id, user.id, _default_llm if use_llm else None)


@router.get("/reviews")
def list_reviews(status: str = "pending,escalated", user: User = Depends(current_user)):
    statuses = [s.strip() for s in status.split(",") if s.strip()]
    where = "WHERE ri.status = ANY(:st)" if statuses and statuses != ["all"] else ""
    with tenant_conn(user.tenant_id) as c:
        rows = c.execute(text(_LIST_SQL.format(where=where)), {"st": statuses} if where else {}).mappings().all()
    return [dict(r) for r in rows]


@router.get("/reviews/summary")
def summary(user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as c:
        by_status = {r.status: r.n for r in c.execute(text("SELECT status, count(*) AS n FROM review_items GROUP BY status"))}
        by_sev = {r.severity: r.n for r in c.execute(text(
            "SELECT f.severity, count(*) AS n FROM findings f JOIN review_items ri ON ri.finding_id=f.id "
            "WHERE ri.status IN ('pending','escalated') GROUP BY f.severity"))}
    return {"by_status": by_status, "open_by_severity": by_sev,
            "open": by_status.get("pending", 0) + by_status.get("escalated", 0)}


@router.get("/reviews/{review_id}")
def get_review(review_id: str, user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as c:
        row = c.execute(text(_LIST_SQL.format(where="WHERE ri.id = :i")), {"i": review_id}).mappings().first()
    if not row:
        raise HTTPException(404, "Review item not found")
    return dict(row)


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject", "edit"]
    reason: str | None = None
    edited: dict | None = None


@router.post("/reviews/{review_id}/decision")
def decide(review_id: str, body: DecisionIn, user: User = Depends(require_role("admin", "consultant"))):
    try:
        with tenant_conn(user.tenant_id) as c:
            return service.decide(c, user, review_id, body.decision, body.reason, body.edited)
    except service.ReviewError as e:
        raise HTTPException(e.status_code, e.message)
