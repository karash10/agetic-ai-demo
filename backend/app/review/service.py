"""Findings + review queue persistence and decisions. Every state change writes the audit log."""
import json
import re
from collections import Counter

from sqlalchemy import text

from app.agents.checker import Draft, SourceView, SystemView
from app.auth import User
from app.db.audit import _trace_id, write_audit

OPEN = ("pending", "escalated")


class ReviewError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code, self.message = status_code, message
        super().__init__(message)


# ------------------------------------------------------------------ read side for the checker

def load_inventory(conn) -> list[SystemView]:
    rows = conn.execute(text("""
        SELECT s.id, s.external_key, v.source, v.version, v.data, v.confidence
        FROM ai_systems s
        JOIN LATERAL (SELECT DISTINCT ON (source) * FROM ai_system_versions v
                      WHERE v.system_id = s.id ORDER BY source, version DESC) v ON true
        ORDER BY s.external_key""")).mappings().all()
    views: dict[str, SystemView] = {}
    for r in rows:
        sv = views.setdefault(str(r["id"]), SystemView(str(r["id"]), r["external_key"], {}))
        sv.sources[r["source"]] = SourceView(r["version"], r["data"], float(r["confidence"] or 0.5))
    return list(views.values())


def load_requirements(conn) -> list[dict]:
    rows = conn.execute(text("SELECT id, extraction->'requirements' AS reqs FROM documents "
                             "WHERE status='extracted' AND kind='policy' ORDER BY created_at DESC")).mappings().all()
    seen, out = set(), []
    for r in rows:
        for q in r["reqs"] or []:
            k = re.sub(r"\W+", " ", q.get("text", "").lower()).strip()[:80]
            if k and k not in seen:
                seen.add(k)
                out.append({**q, "document_id": str(r["id"])})
    return out


# ------------------------------------------------------------------ write side for the checker

def persist_run(conn, tenant_id, actor_id, routed: list[tuple[Draft, tuple[str, int, str]]]) -> dict:
    trace_id = _trace_id()
    created, skipped, reopened, superseded = Counter(), 0, 0, 0
    current = set()
    for d, (status, level, reason) in routed:
        current.add(d.fingerprint)
        fid = conn.execute(text("""
            INSERT INTO findings(tenant_id, system_id, rule_id, origin, severity, confidence, message, evidence,
                                 trace_id, fingerprint, conflict, requirement)
            VALUES (:t, :s, :r, :o, :sev, :c, :m, CAST(:e AS jsonb), :tr, :fp, :cf, CAST(:rq AS jsonb))
            ON CONFLICT (tenant_id, fingerprint) DO NOTHING RETURNING id"""),
            {"t": str(tenant_id), "s": d.system_id, "r": d.rule_id, "o": d.origin, "sev": d.severity,
             "c": d.confidence, "m": d.message, "e": json.dumps(d.evidence), "tr": trace_id, "fp": d.fingerprint,
             "cf": d.conflict, "rq": json.dumps(d.requirement) if d.requirement else None}).scalar()
        if fid is None:                       # seen before: leave human decisions alone, but reopen if it came back
            row = conn.execute(text("""SELECT ri.id, ri.status FROM findings f JOIN review_items ri ON ri.finding_id=f.id
                                       WHERE f.tenant_id=:t AND f.fingerprint=:fp"""),
                               {"t": str(tenant_id), "fp": d.fingerprint}).first()
            if row and row.status == "superseded":
                conn.execute(text("""UPDATE review_items SET status=:s, escalation_level=:l, routing_reason=:r,
                                     decided_at=NULL, decision_reason=NULL WHERE id=:i"""),
                             {"s": status, "l": level, "r": reason, "i": row.id})
                write_audit(conn, tenant_id=tenant_id, actor_id=None, action="review.reopened",
                            entity_type="review_item", entity_id=row.id, after={"status": status},
                            reason="condition holds again")
                reopened += 1
            else:
                skipped += 1
            continue
        rid = conn.execute(text("""
            INSERT INTO review_items(tenant_id, finding_id, status, escalation_level, routing_reason, trace_id, decided_at,
                                     decision_reason)
            VALUES (:t, :f, :s, :l, :r, :tr, CASE WHEN :s='auto_accepted' THEN now() END,
                    CASE WHEN :s='auto_accepted' THEN :r END) RETURNING id"""),
            {"t": str(tenant_id), "f": fid, "s": status, "l": level, "r": reason, "tr": trace_id}).scalar()
        write_audit(conn, tenant_id=tenant_id, actor_id=actor_id, action="finding.created", entity_type="finding",
                    entity_id=fid, after={"rule": d.rule_id, "system": d.system_key, "severity": d.severity,
                                          "confidence": d.confidence, "origin": d.origin})
        write_audit(conn, tenant_id=tenant_id, actor_id=None,
                    action="review.auto_accepted" if status == "auto_accepted" else "review.routed",
                    entity_type="review_item", entity_id=rid, after={"status": status, "level": level}, reason=reason)
        created[status] += 1

    stale = conn.execute(text("""SELECT ri.id, f.fingerprint FROM review_items ri JOIN findings f ON f.id=ri.finding_id
                                 WHERE ri.status IN ('pending','escalated')""")).all()
    for row in stale:
        if row.fingerprint not in current:
            conn.execute(text("""UPDATE review_items SET status='superseded', decided_at=now(),
                                 decision_reason='the condition no longer holds after a data change' WHERE id=:i"""),
                         {"i": row.id})
            write_audit(conn, tenant_id=tenant_id, actor_id=None, action="review.superseded",
                        entity_type="review_item", entity_id=row.id, reason="condition no longer holds")
            superseded += 1
    return {"new": dict(created), "unchanged": skipped, "reopened": reopened, "superseded": superseded}


# ------------------------------------------------------------------ human decisions

DECISION_STATUS = {"approve": "approved", "reject": "rejected", "edit": "edited"}
EDITABLE = {"severity": ("low", "medium", "high"), "message": None}


def decide(conn, user: User, review_id: str, decision: str, reason: str | None, edited: dict | None) -> dict:
    row = conn.execute(text("""SELECT ri.id, ri.status, ri.escalation_level, f.id AS fid, f.severity, f.message, f.rule_id
                               FROM review_items ri JOIN findings f ON f.id = ri.finding_id
                               WHERE ri.id = :i FOR UPDATE OF ri"""), {"i": review_id}).first()
    if not row:
        raise ReviewError(404, "Review item not found")
    if row.status not in OPEN:
        raise ReviewError(409, f"Already {row.status}; a decision cannot be changed once made")
    if row.status == "escalated" and user.role != "admin":
        raise ReviewError(403, "This item is escalated and needs an admin to decide")
    if decision == "reject" and not (reason or "").strip():
        raise ReviewError(422, "A reason is required when rejecting a finding")
    new_sev, new_msg = row.severity, row.message
    if decision == "edit":
        if not edited or not set(edited) <= set(EDITABLE):
            raise ReviewError(422, f"'edited' must contain only: {', '.join(EDITABLE)}")
        if "severity" in edited:
            if edited["severity"] not in EDITABLE["severity"]:
                raise ReviewError(422, "severity must be low, medium or high")
            new_sev = edited["severity"]
        if "message" in edited:
            new_msg = str(edited["message"]).strip()[:500] or row.message
    status = DECISION_STATUS[decision]
    conn.execute(text("""UPDATE review_items SET status=:s, decided_by=:u, decided_at=now(), decision_reason=:r,
                         edited_value=CAST(:e AS jsonb) WHERE id=:i"""),
                 {"s": status, "u": user.id, "r": reason, "e": json.dumps(edited) if edited else None, "i": review_id})
    if decision == "edit":
        conn.execute(text("UPDATE findings SET severity=:s, message=:m WHERE id=:f"),
                     {"s": new_sev, "m": new_msg, "f": row.fid})
    write_audit(conn, tenant_id=user.tenant_id, actor_id=user.id, action=f"review.{decision}",
                entity_type="review_item", entity_id=review_id,
                before={"status": row.status, "severity": row.severity, "message": row.message},
                after={"status": status, "severity": new_sev, "message": new_msg}, reason=reason)
    return {"id": review_id, "status": status}
