import uuid

from sqlalchemy import text

from app.auth import hash_password
from app.db.session import admin_engine


def make_tenant() -> dict:
    """A throwaway tenant with admin/consultant/viewer users. Tests must use this instead of writing into
    the seeded demo tenants (acme-bank, globex-retail), whose data is what the demo shows."""
    tid, slug = str(uuid.uuid4()), f"t-{uuid.uuid4().hex[:8]}"
    users = {r: f"{r}@{slug}.test" for r in ("admin", "consultant", "viewer")}
    pw = hash_password("demo1234")
    with admin_engine.begin() as c:
        c.execute(text("INSERT INTO tenants(id, slug, name) VALUES (:i, :s, :n)"), {"i": tid, "s": slug, "n": slug})
        for role, email in users.items():
            c.execute(text("INSERT INTO users(tenant_id, email, password_hash, role) VALUES (:t, :e, :p, :r)"),
                      {"t": tid, "e": email, "p": pw, "r": "client_viewer" if role == "viewer" else role})
    return {"id": tid, "users": users}
