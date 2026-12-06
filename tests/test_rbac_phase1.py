"""Phase 1 tests: Auth SQLite database, Alembic migrations, Argon2id, audit log, and admin bootstrap."""

import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.auth.audit import record_audit_event, sanitize_audit_details
from app.auth.bootstrap import bootstrap_initial_admin, run_auth_migrations
from app.auth.database import create_auth_engine
from app.auth.models import AuthAuditLog, User, UserInvitation, UserSession
from app.auth.password import (
    PasswordPolicyError,
    check_needs_rehash,
    hash_password,
    validate_password_policy,
    verify_password,
)
from app.config import Settings
from sqlalchemy.orm import sessionmaker


@pytest.fixture
def isolated_auth_db(tmp_path):
    db_file = tmp_path / "voicerag_auth_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    run_auth_migrations(db_url=db_url)
    engine = create_auth_engine(db_url)
    SessionFactory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield db_file, db_url, engine, SessionFactory
    finally:
        engine.dispose()


def test_schema_pragmas_and_tables(isolated_auth_db):
    db_file, _db_url, engine, _factory = isolated_auth_db
    assert db_file.exists()

    with engine.connect() as conn:
        fk = conn.execute(text("PRAGMA foreign_keys")).scalar()
        jm = conn.execute(text("PRAGMA journal_mode")).scalar()
        bt = conn.execute(text("PRAGMA busy_timeout")).scalar()
        assert fk == 1
        assert str(jm).lower() == "wal"
        assert bt == 30000

        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).fetchall()
        }
        assert {
            "users",
            "user_invitations",
            "auth_audit_logs",
            "user_sessions",
            "auth_acl_state",
            "alembic_version",
        }.issubset(tables)


def test_genuine_argon2id_hashing_and_benchmark():
    pw = "Strong!VoiceRAG#2026"
    t0 = time.perf_counter()
    h1 = hash_password(pw)
    hash_ms = (time.perf_counter() - t0) * 1000.0
    h2 = hash_password(pw)

    assert h1.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert h2.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert h1 != h2  # unique cryptographic salt

    t1 = time.perf_counter()
    assert verify_password(pw, h1) is True
    verify_ms = (time.perf_counter() - t1) * 1000.0

    assert verify_password("wrong-password", h1) is False
    assert verify_password(pw, "$2b$12$invalidhash") is False
    assert verify_password(pw, "sha256:fake") is False
    assert check_needs_rehash(h1) is False
    assert check_needs_rehash("$argon2id$v=19$m=4096,t=1,p=1$c2FsdHNhbHRzYWx0$aaaa") is True
    print(f"[Argon2id Benchmark] hash={hash_ms:.2f}ms verify={verify_ms:.2f}ms")


def test_password_policy_and_production_config_validation():
    with pytest.raises(PasswordPolicyError):
        validate_password_policy("short1!", is_production=True, is_bootstrap=True)
    with pytest.raises(PasswordPolicyError):
        validate_password_policy("admin123", is_production=True, is_bootstrap=True)
    with pytest.raises(PasswordPolicyError):
        validate_password_policy("   ", is_production=False)

    validate_password_policy("StrongPass!2026", is_production=True, is_bootstrap=True)

    prod_bad = Settings(
        APP_ENV="production",
        JWT_SECRET="short",
        COOKIE_SECURE=False,
        ALLOWED_ORIGINS="*",
    )
    with pytest.raises(RuntimeError):
        prod_bad.validate_security_config()

    prod_good = Settings(
        APP_ENV="production",
        JWT_SECRET="a" * 64,
        COOKIE_SECURE=True,
        ALLOWED_ORIGINS="https://voicerag.example.com",
    )
    prod_good.validate_security_config()


def test_bootstrap_admin_idempotent_and_no_overwrite(isolated_auth_db):
    db_file, _db_url, engine, SessionFactory = isolated_auth_db
    pw1 = "Bootstrap!Admin#99"
    created_id = bootstrap_initial_admin(
        engine,
        email="Admin@Local.Dev",
        password=pw1,
        is_production=True,
    )
    assert created_id is not None

    # Restart / second run with a DIFFERENT password must NOT create duplicate or overwrite password
    second_id = bootstrap_initial_admin(
        engine,
        email="other@local.dev",
        password="Different!Password#88",
        is_production=True,
    )
    assert second_id is None

    with SessionFactory() as db:
        admins = db.query(User).filter(User.role == "admin").all()
        assert len(admins) == 1
        admin = admins[0]
        assert admin.email == "admin@local.dev"
        assert admin.password_hash.startswith("$argon2id$")
        assert pw1 not in admin.password_hash
        assert verify_password(pw1, admin.password_hash) is True
        assert verify_password("Different!Password#88", admin.password_hash) is False

        logs = db.query(AuthAuditLog).filter(AuthAuditLog.action == "ADMIN_BOOTSTRAPPED").all()
        assert len(logs) == 1
        assert logs[0].target == "admin@local.dev"

    # Case-insensitive email uniqueness check
    with SessionFactory() as db:
        dup = User(
            email="ADMIN@LOCAL.DEV",
            full_name="Duplicate",
            password_hash=hash_password("Another!Pass123"),
            role="user",
        )
        db.add(dup)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_concurrent_bootstrap_creates_single_admin(isolated_auth_db):
    _db_file, db_url, engine, SessionFactory = isolated_auth_db

    def _worker(_idx: int):
        eng = create_auth_engine(db_url)
        try:
            return bootstrap_initial_admin(
                eng,
                email="race-admin@local.dev",
                password="RaceSafe!Password#2026",
                is_production=True,
            )
        finally:
            eng.dispose()

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker, range(8)))

    created = [r for r in results if r is not None]
    assert len(created) == 1

    with SessionFactory() as db:
        assert db.query(User).filter(User.role == "admin").count() == 1
        assert db.query(AuthAuditLog).filter(AuthAuditLog.action == "ADMIN_BOOTSTRAPPED").count() == 1


def test_bootstrap_rejects_missing_or_weak_password_in_production(isolated_auth_db):
    _db_file, _db_url, engine, SessionFactory = isolated_auth_db
    with pytest.raises(RuntimeError):
        bootstrap_initial_admin(engine, email="admin@prod.dev", password="", is_production=True)
    with pytest.raises(RuntimeError):
        bootstrap_initial_admin(engine, email="admin@prod.dev", password="admin123", is_production=True)

    with SessionFactory() as db:
        assert db.query(User).count() == 0


def test_audit_log_append_only_and_redaction(isolated_auth_db):
    db_file, _db_url, _engine, SessionFactory = isolated_auth_db
    redacted = sanitize_audit_details("Attempt with AIzaSyRealLookingSecretKey123456 and password=supersecret")
    assert "AIzaSyRealLookingSecretKey123456" not in redacted
    assert "supersecret" not in redacted

    with SessionFactory() as db:
        entry = record_audit_event(
            db,
            actor_email="admin@local.dev",
            action="TEST_EVENT",
            target="user@local.dev",
            details="token=rawtoken12345",
        )
        db.commit()
        entry_id = entry.id

        # ORM-level update/delete blocked
        entry.details = "tampered"
        with pytest.raises(PermissionError):
            db.commit()
        db.rollback()

        loaded = db.get(AuthAuditLog, entry_id)
        db.delete(loaded)
        with pytest.raises(PermissionError):
            db.commit()
        db.rollback()

    # DB trigger-level update/delete blocked
    raw = sqlite3.connect(str(db_file))
    try:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            raw.execute("UPDATE auth_audit_logs SET details = 'tampered' WHERE id = ?", (entry_id,))
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            raw.execute("DELETE FROM auth_audit_logs WHERE id = ?", (entry_id,))
    finally:
        raw.close()


def test_foreign_key_enforcement_on_sessions_and_invites(isolated_auth_db):
    _db_file, _db_url, _engine, SessionFactory = isolated_auth_db
    with SessionFactory() as db:
        bad_session = UserSession(
            jti="jti-orphan-1",
            user_id="non-existent-user-id",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
        )
        db.add(bad_session)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        bad_invite = UserInvitation(
            email="invitee@local.dev",
            assigned_role="user",
            token_hash="a" * 64,
            invited_by="non-existent-admin-id",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=48),
        )
        db.add(bad_invite)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
