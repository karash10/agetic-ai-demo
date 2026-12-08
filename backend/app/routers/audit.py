from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.auth import User, require_role
from app.db.session import tenant_conn

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def list_audit(limit: int = 100, user: User = Depends(require_role("admin", "consultant"))):
    limit = max(1, min(limit, 500))
    with tenant_conn(user.tenant_id) as conn:
        rows = conn.execute(text(
            "SELECT id, actor_id, action, entity_type, entity_id, reason, trace_id, hash, created_at "
            "FROM audit_log ORDER BY id DESC LIMIT :n"), {"n": limit}).mappings().all()
    return [dict(r) for r in rows]


@router.get("/verify")
def verify_chain(user: User = Depends(require_role("admin", "consultant"))):
    """Recompute the tenant's hash chain; tells you the first tampered row, if any."""
    with tenant_conn(user.tenant_id) as conn:
        return dict(conn.execute(text("SELECT * FROM audit_verify()")).mappings().first())
