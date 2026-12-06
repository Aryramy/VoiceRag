"""SQLAlchemy engine and session management for the separate authentication database."""

import os
from contextlib import contextmanager
from typing import Generator, Optional
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from app.config import settings


class AuthBase(DeclarativeBase):
    """Declarative base exclusively for authentication & RBAC tables in voicerag_auth.db."""


def _ensure_sqlite_dir(db_url: str) -> None:
    if db_url.startswith("sqlite:///"):
        raw_path = db_url[len("sqlite:///"):]
        if raw_path and raw_path != ":memory:" and not raw_path.startswith("file:"):
            abs_path = os.path.abspath(raw_path)
            parent = os.path.dirname(abs_path)
            if parent:
                os.makedirs(parent, exist_ok=True)


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=30000;")
    finally:
        cursor.close()


def create_auth_engine(db_url: Optional[str] = None) -> Engine:
    """Create a SQLAlchemy engine configured for SQLite WAL, foreign keys, and busy timeout."""
    url = db_url or settings.AUTH_DB_URL
    _ensure_sqlite_dir(url)
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False, "timeout": 30.0}
    engine = create_engine(url, connect_args=connect_args, future=True)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite_pragmas)
    return engine


_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker[Session]] = None


def get_auth_engine() -> Engine:
    global _engine, _SessionLocal
    if _engine is None:
        _engine = create_auth_engine()
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        get_auth_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def reset_auth_engine(db_url: Optional[str] = None) -> Engine:
    """Dispose existing engine and reinitialize (used in tests or runtime reconfiguration)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = create_auth_engine(db_url)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_auth_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a transactional SQLAlchemy Session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def auth_db_session() -> Generator[Session, None, None]:
    """Context manager for non-FastAPI callers (startup bootstrap, worker checks)."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
