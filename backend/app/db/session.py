"""DB access. The API uses the non-privileged app role; the tenant is bound per transaction
so Postgres row-level security does the isolation, not application code."""
from contextlib import contextmanager

from opentelemetry import trace
from sqlalchemy import create_engine, text

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)          # truvan_app (RLS enforced)
admin_engine = create_engine(settings.admin_database_url, pool_pre_ping=True)  # migrations/seed/tests only

_tracer = trace.get_tracer("truvan.db")


@contextmanager
def tenant_conn(tenant_id):
    """One transaction scoped to one tenant (SET LOCAL semantics via set_config(..., true))."""
    with _tracer.start_as_current_span("db.tenant_txn") as span:
        span.set_attribute("tenant_id", str(tenant_id))
        with engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
            yield conn
