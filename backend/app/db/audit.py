import json

from opentelemetry import trace
from sqlalchemy import text


def _trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def write_audit(conn, *, tenant_id, actor_id, action: str, entity_type: str, entity_id=None,
                before=None, after=None, reason: str | None = None) -> None:
    """Append one audit row. The hash chain is computed inside Postgres (trigger), not here."""
    conn.execute(
        text("""INSERT INTO audit_log (tenant_id, actor_id, action, entity_type, entity_id,
                                       before_state, after_state, reason, trace_id, prev_hash, hash)
                VALUES (:t, :a, :act, :et, :eid, CAST(:b AS jsonb), CAST(:af AS jsonb), :r, :tr, '', '')"""),
        {"t": str(tenant_id), "a": str(actor_id) if actor_id else None, "act": action, "et": entity_type,
         "eid": str(entity_id) if entity_id is not None else None,
         "b": json.dumps(before) if before is not None else None,
         "af": json.dumps(after) if after is not None else None,
         "r": reason, "tr": _trace_id()},
    )
