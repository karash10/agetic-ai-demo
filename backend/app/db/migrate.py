"""Tiny migration runner: applies app/db/migrations/*.sql in order, once each, as the admin role.
Run:  python -m app.db.migrate
"""
from pathlib import Path

from sqlalchemy import create_engine, text

from app.config import settings

MIGRATIONS = Path(__file__).parent / "migrations"


def migrate() -> list[str]:
    eng = create_engine(settings.admin_database_url)
    applied_now = []
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())"))
        done = {r[0] for r in conn.execute(text("SELECT name FROM schema_migrations"))}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name in done:
                continue
            conn.exec_driver_sql(f.read_text(encoding="utf-8").replace("%", "%%"))
            conn.execute(text("INSERT INTO schema_migrations(name) VALUES (:n)"), {"n": f.name})
            applied_now.append(f.name)
    eng.dispose()
    return applied_now


if __name__ == "__main__":
    print("applied:", migrate() or "nothing (up to date)")
