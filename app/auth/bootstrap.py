"""Alembic schema migration runner and transactional first-admin bootstrap."""

import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine
from app.auth.database import get_auth_engine
from app.auth.models import normalize_email
from app.auth.password import (
    PasswordPolicyError,
    hash_password,
    is_weak_password,
    validate_password_policy,
)
from app.config import PROJECT_ROOT, settings

logger = logging.getLogger("voicerag.auth.bootstrap")


def run_auth_migrations(db_url: Optional[str] = None) -> None:
    """Apply pending Alembic migrations for the auth database."""
    target_url = db_url or settings.AUTH_DB_URL
    alembic_ini = os.path.join(str(PROJECT_ROOT), "alembic.ini")
    cfg = Config(alembic_ini)
    cfg.set_main_option("script_location", os.path.join(str(PROJECT_ROOT), "alembic"))
    cfg.set_main_option("sqlalchemy.url", target_url)
    command.upgrade(cfg, "head")


def bootstrap_initial_admin(
    engine: Optional[Engine] = None,
    *,
    email: Optional[str] = None,
    password: Optional[str] = None,
    is_production: Optional[bool] = None,
) -> Optional[str]:
    """
    Create the initial administrator from environment credentials iff zero admins exist.
    Uses SQLite BEGIN IMMEDIATE so concurrent startup processes cannot race to create
    duplicate bootstrap administrators, and never overwrites an existing admin's password.
    """
    target_engine = engine or get_auth_engine()
    prod_mode = settings.is_production if is_production is None else is_production

    raw_conn = target_engine.raw_connection()
    try:
        dbapi_conn = raw_conn.driver_connection if hasattr(raw_conn, "driver_connection") else raw_conn.connection
        if isinstance(dbapi_conn, sqlite3.Connection):
            dbapi_conn.isolation_level = None

        cur = raw_conn.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
            existing = cur.fetchone()
            if existing is not None:
                raw_conn.commit()
                return None

            admin_email = normalize_email(email if email is not None else settings.BOOTSTRAP_ADMIN_EMAIL)
            admin_password = password if password is not None else settings.BOOTSTRAP_ADMIN_PASSWORD

            if not admin_email or "@" not in admin_email:
                raise RuntimeError(
                    "Bootstrap aborted: BOOTSTRAP_ADMIN_EMAIL is missing or invalid while zero admin accounts exist."
                )

            try:
                validate_password_policy(
                    admin_password,
                    is_production=prod_mode,
                    is_bootstrap=True,
                )
            except PasswordPolicyError as exc:
                raise RuntimeError(
                    f"Bootstrap aborted: BOOTSTRAP_ADMIN_PASSWORD does not meet security policy ({exc})."
                ) from exc

            if not prod_mode and is_weak_password(admin_password):
                logger.warning(
                    "[Auth][Bootstrap] Development bootstrap password is weak; rotate BOOTSTRAP_ADMIN_PASSWORD before production."
                )

            password_hash = hash_password(admin_password)
            admin_id = str(uuid.uuid4())
            audit_id = str(uuid.uuid4())
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")

            cur.execute(
                """
                INSERT INTO users (
                    id, email, full_name, password_hash, role, is_active, token_version, created_at, last_login_at
                ) VALUES (?, ?, ?, ?, 'admin', 1, 1, ?, NULL)
                """,
                (admin_id, admin_email, "System Administrator", password_hash, now_iso),
            )
            cur.execute(
                """
                INSERT INTO auth_audit_logs (
                    id, actor_email, action, target, details, request_id, created_at
                ) VALUES (?, 'system@bootstrap', 'ADMIN_BOOTSTRAPPED', ?, ?, NULL, ?)
                """,
                (
                    audit_id,
                    admin_email,
                    "Initial administrator created from environment bootstrap credentials",
                    now_iso,
                ),
            )
            cur.execute(
                """
                INSERT OR IGNORE INTO auth_acl_state ("key", version, updated_at)
                VALUES ('kb_acl_version', 1, ?)
                """,
                (now_iso,),
            )
            raw_conn.commit()
            logger.info("[Auth][Bootstrap] Bootstrapped initial administrator account.")
            return admin_id
        except Exception:
            try:
                raw_conn.rollback()
            except Exception:
                pass
            raise
        finally:
            cur.close()
    finally:
        raw_conn.close()
