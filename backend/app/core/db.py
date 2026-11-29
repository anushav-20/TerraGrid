"""Database engine and per-request sessions that carry the Row-Level Security context.

Every transaction runs `set_config('app.user_id' / 'app.org_id', ..., true)` so the
PostgreSQL policies in db/schema.sql can decide which rows the caller may see.
"""
from collections.abc import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _apply(session: Session, connection) -> None:
    ctx = session.info.get("rls", {})
    connection.execute(
        text(
            "SELECT set_config('app.user_id', :uid, true), set_config('app.org_id', :oid, true)"
        ),
        {"uid": str(ctx.get("user_id") or ""), "oid": str(ctx.get("org_id") or "")},
    )


@event.listens_for(Session, "after_begin")
def _set_rls_context(session, transaction, connection):  # pragma: no cover - exercised via tests
    _apply(session, connection)


def set_context(session: Session, *, user_id: int | None, org_id: int | None) -> None:
    """Set (or change) the RLS context for the current and all following transactions."""
    session.info["rls"] = {"user_id": user_id, "org_id": org_id}
    if session.in_transaction():
        _apply(session, session.connection())


def get_db() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
