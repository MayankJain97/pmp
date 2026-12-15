"""Database engine and session handling (SQLAlchemy 2.0)."""
from __future__ import annotations

import re
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import DATA_DIR, get_settings


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def get_engine(url: str | None = None) -> Engine:
    global _engine, _SessionLocal
    if _engine is not None and url is None:
        return _engine
    url = url or get_settings().database_url
    kwargs: dict = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False}
    elif url.startswith("postgresql+psycopg"):
        # Fail fast instead of hanging, and avoid prepared statements, which transaction poolers reject
        kwargs["connect_args"] = {"connect_timeout": 15, "prepare_threshold": None}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # enforce foreign keys in SQLite
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    _engine = engine
    _SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    return engine


def reset_engine(url: str) -> Engine:
    """Drop the current connection and point the app at this database."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None
    return get_engine(url)


@contextmanager
def session_scope() -> Iterator[Session]:
    if _SessionLocal is None:
        get_engine()
    assert _SessionLocal is not None
    s: Session = _SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def init_db() -> None:
    from . import models  # noqa: F401  register tables

    engine = get_engine()
    Base.metadata.create_all(engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as c:
            for stmt in widen_statements(inspect(c)):
                c.execute(text(stmt))


def widen_statements(insp) -> list[str]:
    """SQL that lengthens existing text columns to match the models. create_all never alters existing
    tables. Columns are only ever made longer, so no stored data can be lost."""
    out = []
    for table in Base.metadata.sorted_tables:
        for col in insp.get_columns(table.name):
            have = getattr(col["type"], "length", None)
            model_col = table.columns.get(col["name"])
            want = getattr(model_col.type, "length", None) if model_col is not None else None
            if have and want and have < want:
                out.append(f'ALTER TABLE "{table.name}" ALTER COLUMN "{col["name"]}" TYPE VARCHAR({want})')
    return out


def explain_db_error(exc: Exception, url: str) -> str:
    """Say what to fix, in plain words. Shown publicly, so it never includes the URL, host, user or password."""
    if type(exc).__name__ in ("DataError", "IntegrityError", "ProgrammingError"):
        return ("The app reached the database but could not prepare its tables. DATABASE_URL is working; "
                "this is a problem in the app itself.")
    msg = str(getattr(exc, "orig", None) or exc).lower()
    if re.search(r"//user:password@|@host[:/]|\[your-password\]|your-password", url, re.I):
        return ("DATABASE_URL still contains example text such as USER, PASSWORD, HOST or [YOUR-PASSWORD]. "
                "Replace it with the real connection string from your database provider.")
    if url.startswith("sqlite"):
        return "The local database file could not be opened. On a hosted site, set DATABASE_URL to a Postgres database."
    if "password authentication failed" in msg:
        return "The database rejected the username or password in DATABASE_URL. Reset the database password and copy the string again."
    if "tenant" in msg:
        return "The database pooler does not recognise the username in DATABASE_URL. Copy the pooler connection string again, unchanged."
    if any(x in msg for x in ("resolve host", "translate host", "getaddrinfo", "name or service not known")):
        return ("The database host in DATABASE_URL was not found. Copy the string again. If the password contains symbols "
                "such as @ # / or :, reset it to letters and numbers only.")
    if any(x in msg for x in ("network is unreachable", "cannot assign requested address")):
        return "The database host is not reachable over IPv4. On Supabase, use the Session pooler connection string."
    if "timeout" in msg or "timed out" in msg or "refused" in msg:
        return "The database did not answer. Check that it is running (not paused) and that the port in DATABASE_URL is right."
    if "does not exist" in msg and "database" in msg:
        return "The database name at the end of DATABASE_URL does not exist on that server."
    if "ssl" in msg:
        return "The database needs a secure connection. Add ?sslmode=require to the end of DATABASE_URL."
    return "Check that DATABASE_URL is the exact connection string from your database provider."
