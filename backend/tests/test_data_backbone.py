"""Proves the data backbone: tenant isolation (RLS), append-only audit log, tamper-evident chain, roles."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.audit import write_audit
from app.db.migrate import migrate
from app.db.session import admin_engine, engine, tenant_conn
from app.main import app
from app.seed import seed
from helpers import make_tenant


@pytest.fixture(scope="session")
def tenants():
    migrate()
    return seed()


@pytest.fixture
def acme(tenants):
    return tenants["acme-bank"]


@pytest.fixture
def globex(tenants):
    return tenants["globex-retail"]


def _add_doc(conn, tenant_id, name):
    conn.execute(text("INSERT INTO documents(tenant_id, filename) VALUES (:t, :f)"),
                 {"t": tenant_id, "f": name})


def test_rls_tenant_cannot_read_other_tenant(acme, globex):
    name = f"probe-{uuid.uuid4()}"
    with tenant_conn(acme) as c:
        _add_doc(c, acme, name)
    with tenant_conn(acme) as c:
        assert c.execute(text("SELECT count(*) FROM documents WHERE filename=:f"), {"f": name}).scalar() == 1
    with tenant_conn(globex) as c:
        assert c.execute(text("SELECT count(*) FROM documents WHERE filename=:f"), {"f": name}).scalar() == 0


def test_rls_blocks_writing_into_other_tenant(acme, globex):
    with pytest.raises(DBAPIError):
        with tenant_conn(globex) as c:
            _add_doc(c, acme, "should-fail")


def test_rls_fails_closed_without_tenant(acme):
    with tenant_conn(acme) as c:
        _add_doc(c, acme, f"probe-{uuid.uuid4()}")
    with engine.begin() as c:  # no tenant set
        assert c.execute(text("SELECT count(*) FROM documents")).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM tenants")).scalar() == 0


def test_app_role_cannot_bypass_rls():
    with engine.connect() as c:
        row = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
    assert (row.rolsuper, row.rolbypassrls) == (False, False)


def test_audit_is_append_only(acme):
    with tenant_conn(acme) as c:
        write_audit(c, tenant_id=acme, actor_id=None, action="test.append", entity_type="test")
    for stmt in ("UPDATE audit_log SET reason='x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(DBAPIError):
            with tenant_conn(acme) as c:
                c.execute(text(stmt))


def test_audit_chain_verifies_and_links(acme):
    with tenant_conn(acme) as c:
        for i in range(3):
            write_audit(c, tenant_id=acme, actor_id=None, action="test.chain", entity_type="test",
                        entity_id=i, before={"n": i}, after={"n": i + 1}, reason="chain")
    with tenant_conn(acme) as c:
        res = c.execute(text("SELECT * FROM audit_verify()")).mappings().one()
        assert res["ok"] is True and res["checked"] >= 3
        rows = c.execute(text("SELECT prev_hash, hash FROM audit_log ORDER BY id")).all()
        assert rows[0].prev_hash == "0" * 64
        assert all(rows[i].prev_hash == rows[i - 1].hash for i in range(1, len(rows)))


def test_audit_chain_detects_tampering(acme):
    with tenant_conn(acme) as c:
        write_audit(c, tenant_id=acme, actor_id=None, action="test.tamper", entity_type="test", reason="orig")
    # A privileged actor disables the trigger and edits history; the chain must expose it.
    # Everything runs in one transaction that is rolled back, so the real log stays clean.
    with admin_engine.connect() as c:
        trans = c.begin()
        try:
            c.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": acme})
            c.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_block_mutation"))
            c.execute(text("UPDATE audit_log SET reason='tampered' WHERE id = "
                           "(SELECT max(id) FROM audit_log WHERE tenant_id = :t)"), {"t": acme})
            res = c.execute(text("SELECT * FROM audit_verify()")).mappings().one()
            assert res["ok"] is False and res["first_bad_id"] is not None
        finally:
            trans.rollback()


def test_versions_are_immutable():
    t = make_tenant()["id"]                      # throwaway tenant: never write junk into the demo tenants
    with tenant_conn(t) as c:
        sid = c.execute(text("INSERT INTO ai_systems(tenant_id, external_key) VALUES (:t, :k) RETURNING id"),
                        {"t": t, "k": f"sys-{uuid.uuid4()}"}).scalar()
        c.execute(text("INSERT INTO ai_system_versions(tenant_id, system_id, version, data, source) "
                       "VALUES (:t, :s, 1, '{\"name\": \"A\"}', 'manual')"), {"t": t, "s": sid})
    with pytest.raises(DBAPIError):
        with tenant_conn(t) as c:
            c.execute(text("UPDATE ai_system_versions SET data='{}' WHERE system_id=:s"), {"s": sid})


# ---- API: login, roles, tenant binding ----
client = TestClient(app)


def _login(email):
    r = client.post("/auth/login", json={"email": email, "password": "demo1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_login_rejects_bad_password(tenants):
    assert client.post("/auth/login", json={"email": "admin@acme.test", "password": "nope"}).status_code == 401


def test_me_is_bound_to_own_tenant(tenants):
    assert client.get("/auth/me", headers=_login("consultant@acme.test")).json()["tenant"]["slug"] == "acme-bank"
    assert client.get("/auth/me", headers=_login("consultant@globex.test")).json()["tenant"]["slug"] == "globex-retail"


def test_audit_endpoint_roles_and_login_is_logged(tenants):
    assert client.get("/audit").status_code == 401
    assert client.get("/audit", headers=_login("viewer@acme.test")).status_code == 403
    h = _login("consultant@acme.test")
    rows = client.get("/audit", headers=h).json()
    assert any(r["action"] == "auth.login" for r in rows)
    assert client.get("/audit/verify", headers=h).json()["ok"] is True
