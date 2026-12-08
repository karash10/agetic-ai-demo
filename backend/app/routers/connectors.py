"""Connectors (code scan) and the ingest path used by the monitoring SDK."""
import hashlib
import re
import secrets
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.adapters.code_scan import PROVIDERS, CodeScanAdapter
from app.agents.schemas import AISystemRecord, Evidence
from app.auth import User, current_user, require_role
from app.config import settings
from app.db.audit import write_audit
from app.db.session import engine, tenant_conn
from app.docs.pipeline import persist_systems
from app.observability.logging import log

router = APIRouter(tags=["connectors"])
REPO_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,100}/[A-Za-z0-9_.\-]{1,100}$")


def _scan_root() -> Path:
    return Path(settings.scan_root).resolve()


@router.get("/connectors")
def list_connectors(user: User = Depends(current_user)):
    root = _scan_root()
    samples = sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []
    return [
        {"id": "github", "name": "GitHub repository", "source": "code",
         "description": "Read-only scan of a repo for LLM/agent SDK usage, model names and hardcoded credentials.",
         "target_hint": "owner/repo", "token_configured": bool(settings.github_token)},
        {"id": "local", "name": "Local sample repos", "source": "code",
         "description": "Scan a directory under the server's sample folder (no network needed).",
         "target_hint": "one of: " + ", ".join(samples), "options": samples},
        {"id": "sdk", "name": "Truvan Monitor SDK", "source": "sdk",
         "description": "Client AI apps report themselves and their LLM usage with an ingest API key.",
         "target_hint": "POST /ingest/systems with X-Truvan-Key"},
        {"id": "providers", "name": "Detected providers", "source": "info",
         "description": ", ".join(d["vendor"] for d in PROVIDERS.values())},
    ]


class ScanIn(BaseModel):
    type: Literal["github", "local"]
    target: str = Field(min_length=1, max_length=200)
    ref: str | None = Field(default=None, max_length=100)


@router.post("/connectors/scan")
def scan(body: ScanIn, user: User = Depends(require_role("admin", "consultant"))):
    if body.type == "local":
        path = (_scan_root() / body.target).resolve()
        if _scan_root() not in path.parents or not path.is_dir():      # no path traversal, no arbitrary reads
            raise HTTPException(400, "Target must be a directory inside the sample repos folder")
        adapter = CodeScanAdapter("local", body.target, root=path)
    else:
        if not REPO_RE.match(body.target):
            raise HTTPException(422, "GitHub target must look like 'owner/repo'")
        adapter = CodeScanAdapter("github", body.target, ref=body.ref, token=settings.github_token or None)
    records, stats = adapter.scan()
    with tenant_conn(user.tenant_id) as c:
        saved = persist_systems(c, user.tenant_id, f"scan:{body.target}", user.id, "code", records)
        write_audit(c, tenant_id=user.tenant_id, actor_id=user.id, action="connector.scan", entity_type="repo",
                    entity_id=body.target, after={**{k: v for k, v in stats.items() if k != "errors"}, **saved})
    return {"stats": stats, "saved": saved,
            "systems": [{"name": r.name, "vendor": r.vendor, "owner": r.owner, "flags": r.flags,
                         "models": r.extras.get("models", ""), "evidence": r.evidence.model_dump() if r.evidence else None}
                        for r in records]}


# ---------------------------------------------------------------- ingest API keys (admin) + SDK ingest

class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@router.post("/ingest/keys", status_code=201)
def create_key(body: KeyIn, user: User = Depends(require_role("admin"))):
    key = "tvk_" + secrets.token_urlsafe(32)
    with tenant_conn(user.tenant_id) as c:
        kid = c.execute(text("""INSERT INTO api_keys(tenant_id, name, prefix, key_hash, created_by)
                                VALUES (:t, :n, :p, :h, :u) RETURNING id"""),
                        {"t": user.tenant_id, "n": body.name, "p": key[:8], "h": _hash(key), "u": user.id}).scalar()
        write_audit(c, tenant_id=user.tenant_id, actor_id=user.id, action="apikey.create", entity_type="api_key",
                    entity_id=kid, after={"name": body.name, "prefix": key[:8]})
    return {"id": str(kid), "name": body.name, "key": key, "note": "Store this now; it cannot be shown again."}


@router.get("/ingest/keys")
def list_keys(user: User = Depends(require_role("admin"))):
    with tenant_conn(user.tenant_id) as c:
        rows = c.execute(text("SELECT id, name, prefix, created_at, last_used_at, revoked_at FROM api_keys "
                              "ORDER BY created_at DESC")).mappings().all()
    return [dict(r) for r in rows]


@router.delete("/ingest/keys/{key_id}")
def revoke_key(key_id: str, user: User = Depends(require_role("admin"))):
    with tenant_conn(user.tenant_id) as c:
        n = c.execute(text("UPDATE api_keys SET revoked_at=now() WHERE id=:i AND revoked_at IS NULL"), {"i": key_id}).rowcount
        if not n:
            raise HTTPException(404, "Key not found or already revoked")
        write_audit(c, tenant_id=user.tenant_id, actor_id=user.id, action="apikey.revoke", entity_type="api_key",
                    entity_id=key_id)
    return {"revoked": True}


class Ingest:
    def __init__(self, tenant_id: str, key_id: str):
        self.tenant_id, self.key_id = tenant_id, key_id


def api_key_auth(x_truvan_key: str | None = Header(default=None)) -> Ingest:
    if not x_truvan_key:
        raise HTTPException(401, "Missing X-Truvan-Key header")
    with engine.connect() as c:
        row = c.execute(text("SELECT * FROM auth_lookup_key(:h)"), {"h": _hash(x_truvan_key)}).first()
    if not row:
        raise HTTPException(401, "Invalid or revoked API key")
    with tenant_conn(row.tenant_id) as c:
        c.execute(text("UPDATE api_keys SET last_used_at=now() WHERE id=:i"), {"i": row.id})
    return Ingest(str(row.tenant_id), str(row.id))


class Usage(BaseModel):
    calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    errors: int = Field(default=0, ge=0)


class SDKReport(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    owner: str | None = Field(default=None, max_length=120)
    purpose: str | None = Field(default=None, max_length=300)
    vendor: str | None = Field(default=None, max_length=120)
    models: list[str] = Field(default_factory=list, max_length=20)
    environment: str | None = Field(default=None, max_length=40)
    customer_facing: bool | None = None
    usage: Usage = Usage()


@router.post("/ingest/systems")
def ingest_system(body: SDKReport, ing: Ingest = Depends(api_key_auth)):
    """A client AI app reports itself (and its LLM usage) via the monitoring SDK. Content is never sent, only
    names, models and counts."""
    rec = AISystemRecord(name=body.name, owner=body.owner, purpose=body.purpose, vendor=body.vendor,
                         customer_facing=body.customer_facing, method="rule", confidence=0.9,
                         extras={"models": ",".join(body.models), "environment": body.environment or "",
                                 **{k: str(v) for k, v in body.usage.model_dump().items()}})
    rec.evidence = Evidence(ref="sdk:telemetry", quote=f"{body.usage.calls} calls observed" +
                            (f" to {', '.join(body.models)}" if body.models else ""), verified=True)
    with tenant_conn(ing.tenant_id) as c:
        saved = persist_systems(c, ing.tenant_id, f"sdk:{ing.key_id}", None, "sdk", [rec])
        write_audit(c, tenant_id=ing.tenant_id, actor_id=None, action="sdk.report", entity_type="ai_system",
                    entity_id=rec.key, after={"name": body.name, "calls": body.usage.calls, **saved})
    log.info("sdk_report", system=body.name, calls=body.usage.calls)
    return {"ok": True, **saved}
