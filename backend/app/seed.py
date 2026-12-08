"""Seed two tenants (to demonstrate isolation) and demo users. Idempotent.
Run:  python -m app.seed
All demo accounts use password 'demo1234'.
"""
from sqlalchemy import text

from app.auth import hash_password
from app.db.session import admin_engine

TENANTS = [("acme-bank", "Acme Bank"), ("globex-retail", "Globex Retail")]
USERS = [
    ("admin@acme.test", "admin", "acme-bank"),
    ("consultant@acme.test", "consultant", "acme-bank"),
    ("viewer@acme.test", "client_viewer", "acme-bank"),
    ("consultant@globex.test", "consultant", "globex-retail"),
]


def seed() -> dict:
    pw = hash_password("demo1234")
    with admin_engine.begin() as c:
        for slug, name in TENANTS:
            c.execute(text("INSERT INTO tenants(slug, name) VALUES (:s, :n) ON CONFLICT (slug) DO NOTHING"),
                      {"s": slug, "n": name})
        for email, role, slug in USERS:
            c.execute(text("""INSERT INTO users(tenant_id, email, password_hash, role)
                              SELECT id, :e, :p, :r FROM tenants WHERE slug = :s
                              ON CONFLICT (email) DO NOTHING"""), {"e": email, "p": pw, "r": role, "s": slug})
        return {r.slug: str(r.id) for r in c.execute(text("SELECT id, slug FROM tenants"))}


if __name__ == "__main__":
    print("tenants:", seed())
