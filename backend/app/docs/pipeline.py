"""parse -> redact -> extract -> persist. Each stage is a span; DB work happens in short tenant-scoped
transactions (never held open across slow LLM calls)."""
import json
from pathlib import Path

from sqlalchemy import text

from app.agents.extract import LLM, Extraction, extract
from app.config import settings
from app.db.audit import write_audit
from app.db.session import tenant_conn
from app.docs.parse import ParseError, parse_document
from app.docs.redact import redact_document
from app.observability import metrics
from app.observability.logging import log
from app.observability.trace import span_here, trace_context, traced


@traced("pipeline.run", "chain", capture=False)
def run_pipeline(data: bytes, filename: str, llm: LLM | None = None) -> tuple[Extraction, dict]:
    """Pure function (no DB): bytes in, redacted extraction + redaction stats out."""
    parsed = parse_document(data, filename)
    log.info("document_parsed", filename=filename, kind=parsed.kind, segments=len(parsed.segments),
             tables=len(parsed.tables))
    redacted, redactor = redact_document(parsed)
    log.info("document_redacted", total=sum(redactor.counts.values()), by_kind=dict(redactor.counts))
    result = extract(redacted, llm)
    return result, {"counts": dict(redactor.counts), "total": sum(redactor.counts.values())}


@traced("db.persist_systems", "tool", capture=False)
def persist_systems(conn, tenant_id, doc_id, actor_id, source: str, systems) -> dict:
    """Upsert systems; add a new immutable version only when the content changed for this source."""
    created = updated = unchanged = 0
    for r in systems:
        data = json.loads(r.model_dump_json())
        row = conn.execute(text("SELECT id, current_version FROM ai_systems WHERE tenant_id=:t AND external_key=:k"),
                           {"t": str(tenant_id), "k": r.key}).first()
        if row is None:
            sid = conn.execute(text("INSERT INTO ai_systems(tenant_id, external_key) VALUES (:t, :k) RETURNING id"),
                               {"t": str(tenant_id), "k": r.key}).scalar()
            version, created = 1, created + 1
        else:
            sid = row.id
            last = conn.execute(text("SELECT data FROM ai_system_versions WHERE system_id=:s AND source=:src "
                                     "ORDER BY version DESC LIMIT 1"), {"s": sid, "src": source}).scalar()
            if last == data:
                unchanged += 1
                continue
            version, updated = row.current_version + 1, updated + 1
            conn.execute(text("UPDATE ai_systems SET current_version=:v WHERE id=:s"), {"v": version, "s": sid})
        conn.execute(text("""INSERT INTO ai_system_versions(tenant_id, system_id, version, data, source, source_ref,
                                                             confidence, created_by)
                             VALUES (:t, :s, :v, CAST(:d AS jsonb), :src, :ref, :c, :u)"""),
                     {"t": str(tenant_id), "s": sid, "v": version, "d": json.dumps(data), "src": source,
                      "ref": str(doc_id), "c": r.confidence, "u": str(actor_id) if actor_id else None})
    return {"created": created, "new_versions": updated, "unchanged": unchanged}


def process_document(tenant_id: str, doc_id: str, actor_id: str | None, llm: LLM | None = None) -> str:
    """Process one uploaded document end to end. Returns the final status ('extracted' | 'failed')."""
    # Langfuse: one trace per document, tagged with tenant/document/user so it is searchable in the UI.
    with trace_context(session_id=str(doc_id), user_id=str(actor_id) if actor_id else None,
                       name="process_document", tags=["truvan", "document"],
                       metadata={"tenant_id": tenant_id, "document_id": doc_id}):
        return _process_document(tenant_id, doc_id, actor_id, llm)


@traced("pipeline.process_document", "chain", capture=False, otel=False)
def _process_document(tenant_id: str, doc_id: str, actor_id: str | None, llm: LLM | None = None) -> str:
    with span_here("pipeline.process_document") as span:
        span.set_attribute("tenant_id", str(tenant_id))
        span.set_attribute("document_id", str(doc_id))
        with tenant_conn(tenant_id) as c:
            doc = c.execute(text("SELECT filename, stored_path FROM documents WHERE id=:i"), {"i": doc_id}).first()
            c.execute(text("UPDATE documents SET status='parsing', error=NULL WHERE id=:i"), {"i": doc_id})
        try:
            data = Path(doc.stored_path).read_bytes()
            result, red = run_pipeline(data, doc.filename, llm)
            source = "register" if result.stats["rule_systems"] and not result.stats["llm_calls"] else "document"
            payload = result.to_json()
            with tenant_conn(tenant_id) as c:
                counts = persist_systems(c, tenant_id, doc_id, actor_id, source, result.systems)
                kind = "register" if source == "register" else ("policy" if result.requirements else "document")
                c.execute(text("""UPDATE documents SET status='extracted', kind=:k, extraction=CAST(:e AS jsonb),
                                  redaction_stats=CAST(:r AS jsonb), processed_at=now() WHERE id=:i"""),
                          {"k": kind, "e": json.dumps(payload), "r": json.dumps(red), "i": doc_id})
                write_audit(c, tenant_id=tenant_id, actor_id=actor_id, action="document.extracted",
                            entity_type="document", entity_id=doc_id,
                            after={"systems": len(result.systems), "requirements": len(result.requirements),
                                   "redactions": red["total"], **counts, "stats": result.stats})
            metrics.docs_processed.add(1, {"status": "extracted"})
            log.info("document_extracted", document_id=str(doc_id), tenant_id=str(tenant_id),
                     systems=len(result.systems), requirements=len(result.requirements), source=source)
            return "extracted"
        except Exception as e:  # noqa: BLE001 - surface any failure on the document, never crash the worker
            msg = str(e) if isinstance(e, ParseError) else f"{type(e).__name__}: {e}"
            log.error("document_failed", document_id=str(doc_id), tenant_id=str(tenant_id), error=msg)
            with tenant_conn(tenant_id) as c:
                c.execute(text("UPDATE documents SET status='failed', error=:m, processed_at=now() WHERE id=:i"),
                          {"m": msg[:500], "i": doc_id})
                write_audit(c, tenant_id=tenant_id, actor_id=actor_id, action="document.failed",
                            entity_type="document", entity_id=doc_id, reason=msg[:300])
            metrics.docs_processed.add(1, {"status": "failed"})
            return "failed"
