"""Invitation creation, SHA-256 verification, revocation, and atomic single-use redemption."""

import hashlib
import json
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from app.auth.audit import record_audit_event
from app.auth.csrf import generate_csrf_token
from app.auth.dependencies import AuthenticatedUser
from app.auth.jwt import create_access_token
from app.auth.models import User, UserInvitation, normalize_email
from app.auth.password import PasswordPolicyError, hash_password, validate_password_policy
from app.config import settings

INVITE_EXPIRY_HOURS = {
    "user": 48,
    "admin": 8,
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_iso_utc(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return _ensure_utc(raw)
    text_val = str(raw).strip()
    if text_val.endswith("Z"):
        text_val = text_val[:-1] + "+00:00"
    dt = datetime.fromisoformat(text_val)
    return _ensure_utc(dt)


def hash_invite_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a raw invitation token."""
    return hashlib.sha256((raw_token or "").strip().encode("utf-8")).hexdigest()


def compute_invitation_status(inv: UserInvitation, now: Optional[datetime] = None) -> str:
    ref = now or datetime.now(timezone.utc)
    if inv.revoked_at is not None:
        return "revoked"
    if inv.used_at is not None:
        return "redeemed"
    if _ensure_utc(inv.expires_at) <= ref:
        return "expired"
    return "pending"


def create_invitation(
    db: Session,
    *,
    email: str,
    assigned_role: str,
    invited_by_user: AuthenticatedUser,
    request_id: Optional[str] = None,
    initial_quota: Optional[dict] = None,
) -> Tuple[UserInvitation, str, str]:
    """Create a single-use invitation storing only the SHA-256 token hash."""
    norm_email = normalize_email(email)
    if not norm_email or "@" not in norm_email or len(norm_email) > 320:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid email address is required.",
        )
    if assigned_role not in INVITE_EXPIRY_HOURS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="assigned_role must be 'user' or 'admin'.",
        )

    existing_user = db.query(User).filter(User.email == norm_email).first()
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email address already exists.",
        )

    now = datetime.now(timezone.utc)
    # Revoke any previously pending invitations for the same normalized email
    pending_invites = (
        db.query(UserInvitation)
        .filter(
            UserInvitation.email == norm_email,
            UserInvitation.used_at.is_(None),
            UserInvitation.revoked_at.is_(None),
        )
        .all()
    )
    for old_inv in pending_invites:
        old_inv.revoked_at = now
        record_audit_event(
            db,
            actor_email=invited_by_user.email,
            action="INVITE_REVOKED",
            target=norm_email,
            details=f"Superseded pending invitation {old_inv.id}",
            request_id=request_id,
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_invite_token(raw_token)
    hours = INVITE_EXPIRY_HOURS[assigned_role]
    expires_at = now + timedelta(hours=hours)

    # Snapshot initial_quota: explicit payload applies to any role; otherwise snapshot
    # global DEFAULT_QUOTA_* only for non-admin ('user') invites when defaults specify limits.
    eff_quota_payload: Optional[dict] = None
    if initial_quota is not None:
        eff_quota_payload = dict(initial_quota)
    elif assigned_role == "user":
        from app.core.quotas import get_default_quota_config_from_settings
        default_cfg = get_default_quota_config_from_settings()
        if (
            default_cfg.get("max_spend_usd") is not None
            or default_cfg.get("max_tokens") is not None
            or default_cfg.get("is_paused")
        ):
            eff_quota_payload = default_cfg

    initial_quota_json = json.dumps(eff_quota_payload) if eff_quota_payload is not None else None

    invitation = UserInvitation(
        email=norm_email,
        assigned_role=assigned_role,
        initial_quota_json=initial_quota_json,
        token_hash=token_hash,
        invited_by=invited_by_user.id,
        expires_at=expires_at,
        created_at=now,
    )
    db.add(invitation)
    record_audit_event(
        db,
        actor_email=invited_by_user.email,
        action="USER_INVITED",
        target=norm_email,
        details=f"Created {assigned_role} invite ({hours}h expiry, sha256={token_hash[:12]}...)",
        request_id=request_id,
    )
    db.commit()
    db.refresh(invitation)

    invite_url = f"{settings.APP_BASE_URL.rstrip('/')}/accept-invite#token={raw_token}"
    return invitation, raw_token, invite_url


def list_invitations(db: Session) -> List[UserInvitation]:
    return db.query(UserInvitation).order_by(UserInvitation.created_at.desc()).all()


def revoke_invitation(
    db: Session,
    *,
    invitation_id: str,
    admin_user: AuthenticatedUser,
    request_id: Optional[str] = None,
) -> UserInvitation:
    inv = db.get(UserInvitation, invitation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    if inv.used_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invitation has already been redeemed.")
    if inv.revoked_at is not None:
        return inv

    inv.revoked_at = datetime.now(timezone.utc)
    record_audit_event(
        db,
        actor_email=admin_user.email,
        action="INVITE_REVOKED",
        target=inv.email,
        details=f"Revoked invitation {inv.id}",
        request_id=request_id,
    )
    db.commit()
    db.refresh(inv)
    return inv


def delete_non_pending_invitation(
    db: Session,
    *,
    invitation_id: str,
    admin_user: AuthenticatedUser,
    request_id: Optional[str] = None,
) -> str:
    """Permanently delete a redeemed, revoked, or expired invitation (never pending)."""
    inv = db.get(UserInvitation, invitation_id)
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    inv_status = compute_invitation_status(inv)
    if inv_status == "pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Pending invitations must be revoked before deletion.",
        )
    target_email = inv.email
    db.delete(inv)
    record_audit_event(
        db,
        actor_email=admin_user.email,
        action="INVITE_DELETED",
        target=target_email,
        details=f"Deleted {inv_status} invitation {invitation_id}",
        request_id=request_id,
    )
    db.commit()
    return target_email


def cleanup_non_pending_invitations(
    db: Session,
    *,
    admin_user: AuthenticatedUser,
    request_id: Optional[str] = None,
) -> int:
    """Delete all redeemed, revoked, and expired invitations while keeping pending ones untouched."""
    now = datetime.now(timezone.utc)
    rows = db.query(UserInvitation).all()
    to_delete = [r for r in rows if compute_invitation_status(r, now=now) != "pending"]
    if not to_delete:
        return 0
    for row in to_delete:
        db.delete(row)
    record_audit_event(
        db,
        actor_email=admin_user.email,
        action="INVITES_CLEANED",
        target="non_pending_invitations",
        details=f"Deleted {len(to_delete)} redeemed/revoked/expired invitation(s)",
        request_id=request_id,
    )
    db.commit()
    return len(to_delete)


def inspect_invitation_token(db: Session, raw_token: str) -> Tuple[str, Optional[UserInvitation]]:
    """Verify raw token via SHA-256 lookup without mutating invitation state."""
    if not raw_token or not raw_token.strip():
        return "invalid", None
    token_hash = hash_invite_token(raw_token)
    inv = db.query(UserInvitation).filter(UserInvitation.token_hash == token_hash).first()
    if inv is None:
        return "invalid", None
    if inv.revoked_at is not None:
        return "revoked", inv
    if inv.used_at is not None:
        return "used", inv
    if _ensure_utc(inv.expires_at) <= datetime.now(timezone.utc):
        return "expired", inv
    return "valid", inv


def accept_invitation_transactional(
    db: Session,
    *,
    raw_token: str,
    full_name: str,
    password: str,
    request_id: Optional[str] = None,
) -> Tuple[Dict[str, Any], str, str]:
    """
    Atomically claim a single-use invitation, create the user with Argon2id hash,
    create a UserSession, and write INVITE_REDEEMED to auth_audit_logs.
    """
    clean_name = (full_name or "").strip()
    if not clean_name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Full name is required.")

    try:
        validate_password_policy(password, is_production=settings.is_production, is_bootstrap=False)
    except PasswordPolicyError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    token_hash = hash_invite_token(raw_token)
    # Hash password outside the SQLite BEGIN IMMEDIATE lock so concurrent requests don't stall on CPU
    pw_hash = hash_password(password)

    bind = db.get_bind()
    raw_conn = bind.raw_connection()
    try:
        dbapi_conn = raw_conn.driver_connection if hasattr(raw_conn, "driver_connection") else raw_conn.connection
        if isinstance(dbapi_conn, sqlite3.Connection):
            dbapi_conn.isolation_level = None

        cur = raw_conn.cursor()
        try:
            cur.execute("BEGIN IMMEDIATE")
            cur.execute(
                """
                SELECT id, email, assigned_role, initial_quota_json, expires_at, used_at, revoked_at
                FROM user_invitations
                WHERE token_hash = ?
                """,
                (token_hash,),
            )
            row = cur.fetchone()
            if row is None:
                raw_conn.rollback()
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid invitation token.")

            inv_id, inv_email, assigned_role, initial_quota_json, expires_raw, used_at, revoked_at = row
            now = datetime.now(timezone.utc)

            if revoked_at is not None:
                raw_conn.rollback()
                raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invitation has been revoked.")
            if used_at is not None:
                raw_conn.rollback()
                raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invitation has already been redeemed.")
            if _parse_iso_utc(expires_raw) <= now:
                raw_conn.rollback()
                raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invitation has expired.")

            norm_email = normalize_email(inv_email)
            cur.execute("SELECT id FROM users WHERE email = ? COLLATE NOCASE", (norm_email,))
            if cur.fetchone() is not None:
                raw_conn.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An account with this email already exists.",
                )

            now_iso = now.strftime("%Y-%m-%d %H:%M:%S.%f")
            cur.execute(
                """
                UPDATE user_invitations
                SET used_at = ?
                WHERE id = ? AND used_at IS NULL AND revoked_at IS NULL
                """,
                (now_iso, inv_id),
            )
            if cur.rowcount != 1:
                raw_conn.rollback()
                raise HTTPException(status_code=status.HTTP_410_GONE, detail="Invitation has already been redeemed.")

            user_id = str(uuid.uuid4())
            cur.execute(
                """
                INSERT INTO users (
                    id, email, full_name, password_hash, role, is_active, token_version, created_at, last_login_at
                ) VALUES (?, ?, ?, ?, ?, 1, 1, ?, ?)
                """,
                (user_id, norm_email, clean_name, pw_hash, assigned_role, now_iso, now_iso),
            )

            if initial_quota_json:
                try:
                    q_cfg = json.loads(initial_quota_json)
                except Exception:
                    q_cfg = None
                if isinstance(q_cfg, dict):
                    q_mode = str(q_cfg.get("quota_mode") or "monthly").strip().lower()
                    if q_mode not in ("daily", "weekly", "monthly", "lifetime"):
                        q_mode = "monthly"
                    q_enf = str(q_cfg.get("enforcement_mode") or "hard_block").strip().lower()
                    if q_enf not in ("hard_block", "soft_warn"):
                        q_enf = "hard_block"
                    try:
                        q_warn = max(1, min(99, int(q_cfg.get("warning_threshold_pct") or 80)))
                    except (TypeError, ValueError):
                        q_warn = 80
                    raw_usd = q_cfg.get("max_spend_usd")
                    q_usd = float(raw_usd) if raw_usd is not None else None
                    raw_tok = q_cfg.get("max_tokens")
                    q_tok = int(raw_tok) if raw_tok is not None else None
                    q_local = 1 if bool(q_cfg.get("count_local_tokens", False)) else 0
                    q_paused = 1 if bool(q_cfg.get("is_paused", False)) else 0
                    cur.execute(
                        """
                        INSERT INTO user_quotas (
                            user_id, quota_mode, max_spend_usd, max_tokens,
                            bonus_spend_usd, bonus_tokens, bonus_period_key,
                            enforcement_mode, warning_threshold_pct, count_local_tokens,
                            period_reset_at, is_paused, updated_by_user_id, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, 0.0, 0, NULL, ?, ?, ?, NULL, ?, NULL, ?, ?)
                        """,
                        (
                            user_id,
                            q_mode,
                            q_usd,
                            q_tok,
                            q_enf,
                            q_warn,
                            q_local,
                            q_paused,
                            now_iso,
                            now_iso,
                        ),
                    )

            access_jwt, jti, session_expires = create_access_token(
                user_id=user_id,
                role=assigned_role,
                token_version=1,
            )
            session_id = str(uuid.uuid4())
            session_exp_iso = session_expires.strftime("%Y-%m-%d %H:%M:%S.%f")
            cur.execute(
                """
                INSERT INTO user_sessions (
                    id, jti, user_id, created_at, expires_at, revoked_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?)
                """,
                (session_id, jti, user_id, now_iso, session_exp_iso, now_iso),
            )

            audit_id = str(uuid.uuid4())
            cur.execute(
                """
                INSERT INTO auth_audit_logs (
                    id, actor_email, action, target, details, request_id, created_at
                ) VALUES (?, ?, 'INVITE_REDEEMED', ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    norm_email,
                    user_id,
                    f"Invitation {inv_id} redeemed; account created with role={assigned_role}",
                    request_id,
                    now_iso,
                ),
            )
            raw_conn.commit()
            csrf_token = generate_csrf_token(jti)
            return (
                {
                    "id": user_id,
                    "email": norm_email,
                    "full_name": clean_name,
                    "role": assigned_role,
                },
                access_jwt,
                csrf_token,
            )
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
