"""Create the API database role, apply db/schema.sql and grant least-privilege access.

Usage:  python -m app.migrate
"""
import re
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core.config import settings

SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema.sql"


def migrate(admin_url: str | None = None) -> None:
    role, password = settings.app_db_role, settings.app_db_password
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", role):
        raise ValueError("APP_DB_ROLE must be a simple lowercase identifier")

    engine = create_engine(admin_url or settings.admin_database_url, future=True)
    with engine.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first()
        if not exists:
            # format() quotes the identifier and password safely on the server side.
            stmt = conn.execute(
                text("SELECT format('CREATE ROLE %I LOGIN NOBYPASSRLS PASSWORD %L', CAST(:r AS text), CAST(:pw AS text))"),
                {"r": role, "pw": password},
            ).scalar_one()
            conn.exec_driver_sql(stmt)
        # Run through the raw driver so '%' in PL/pgSQL is not treated as a bind placeholder.
        conn.connection.dbapi_connection.execute(SCHEMA.read_text())
        conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {role}")
        conn.exec_driver_sql(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}")
        # The audit log is append-only for the API.
        conn.exec_driver_sql(f"REVOKE UPDATE, DELETE ON audit_log FROM {role}")
        conn.exec_driver_sql(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
        conn.exec_driver_sql(f"GRANT EXECUTE ON FUNCTION accept_invitation(text, int) TO {role}")
    engine.dispose()


if __name__ == "__main__":
    migrate()
    print("Migration complete.")
