import hashlib
import re
from pathlib import Path, PurePath

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import text

from app.auth import User, current_user, require_role
from app.config import settings
from app.db.audit import _trace_id, write_audit
from app.db.session import tenant_conn
from app.docs.parse import SUPPORTED
from app.docs.pipeline import process_document

router = APIRouter(tags=["documents"])
MAX_BYTES = 10 * 1024 * 1024


@router.post("/documents", status_code=202)
def upload(background: BackgroundTasks, file: UploadFile = File(...), sync: bool = False,
           user: User = Depends(require_role("admin", "consultant"))):
    """Upload a policy / register. Processing runs in the background (add ?sync=true to wait for it)."""
    name = re.sub(r"[^A-Za-z0-9._ \-]", "_", PurePath(file.filename or "upload").name)[:120]
    ext = PurePath(name).suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(415, f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED))}")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File larger than 10 MB")
    if not data:
        raise HTTPException(400, "Empty file")

    with tenant_conn(user.tenant_id) as c:
        doc_id = str(c.execute(text("""INSERT INTO documents(tenant_id, filename, sha256, uploaded_by, size_bytes, trace_id)
                                       VALUES (:t, :f, :h, :u, :n, :tr) RETURNING id"""),
                               {"t": user.tenant_id, "f": name, "h": hashlib.sha256(data).hexdigest(),
                                "u": user.id, "n": len(data), "tr": _trace_id()}).scalar())
        folder = Path(settings.upload_dir) / user.tenant_id
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{doc_id}{ext}"
        path.write_bytes(data)
        c.execute(text("UPDATE documents SET stored_path=:p WHERE id=:i"), {"p": str(path), "i": doc_id})
        write_audit(c, tenant_id=user.tenant_id, actor_id=user.id, action="document.upload",
                    entity_type="document", entity_id=doc_id, after={"filename": name, "bytes": len(data)})

    if sync:
        status = process_document(user.tenant_id, doc_id, user.id)
        return {"id": doc_id, "status": status}
    background.add_task(process_document, user.tenant_id, doc_id, user.id)
    return {"id": doc_id, "status": "uploaded"}


@router.get("/documents")
def list_documents(user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as c:
        rows = c.execute(text("""SELECT id, filename, kind, status, error, size_bytes, redaction_stats, created_at,
                                        processed_at, trace_id FROM documents ORDER BY created_at DESC LIMIT 200""")
                         ).mappings().all()
    return [dict(r) for r in rows]


@router.get("/documents/{doc_id}")
def get_document(doc_id: str, user: User = Depends(current_user)):
    with tenant_conn(user.tenant_id) as c:
        row = c.execute(text("SELECT id, filename, kind, status, error, extraction, redaction_stats, created_at, "
                             "processed_at FROM documents WHERE id=:i"), {"i": doc_id}).mappings().first()
    if not row:
        raise HTTPException(404, "Document not found")
    return dict(row)


@router.get("/systems")
def list_systems(user: User = Depends(current_user)):
    """Unified inventory: one row per system, showing the latest version from each source side by side."""
    with tenant_conn(user.tenant_id) as c:
        rows = c.execute(text("""
            SELECT s.id, s.external_key, s.current_version, v.source, v.version, v.data, v.confidence, v.created_at
            FROM ai_systems s
            JOIN LATERAL (SELECT DISTINCT ON (source) * FROM ai_system_versions v
                          WHERE v.system_id = s.id ORDER BY source, version DESC) v ON true
            ORDER BY s.external_key""")).mappings().all()
    systems: dict[str, dict] = {}
    for r in rows:
        s = systems.setdefault(str(r["id"]), {"id": str(r["id"]), "key": r["external_key"],
                                              "current_version": r["current_version"], "sources": {}})
        s["sources"][r["source"]] = {"version": r["version"], "data": r["data"], "confidence": r["confidence"],
                                     "created_at": r["created_at"]}
    return list(systems.values())
