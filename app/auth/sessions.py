"""Database-backed user session lifecycle and HttpOnly cookie management."""

from datetime import datetime, timezone
from typing import Optional, Tuple
from fastapi import Request, Response
from sqlalchemy.orm import Session
from app.auth.csrf import clear_csrf_cookie, generate_csrf_token, set_csrf_cookie
from app.auth.jwt import create_access_token
from app.auth.models import User, UserSession
from app.config import settings

SESSION_COOKIE_NAME = "voicerag_session"
LEGACY_SESSION_COOKIE_NAME = "admin_session"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def create_user_session(db: Session, user: User) -> Tuple[UserSession, str, str]:
    """Create a persistent UserSession row, mint signed JWT, and create bound CSRF token."""
    access_jwt, jti, expires_at = create_access_token(
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
    )
    session_row = UserSession(
        jti=jti,
        user_id=user.id,
        expires_at=expires_at,
        last_seen_at=datetime.now(timezone.utc),
    )
    db.add(session_row)
    csrf_token = generate_csrf_token(jti)
    return session_row, access_jwt, csrf_token


def set_auth_cookies(response: Response, access_jwt: str, csrf_token: str) -> None:
    """Attach HttpOnly session cookie and synchronizer CSRF cookie."""
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=access_jwt,
        max_age=max_age,
        expires=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )
    # Clean up legacy admin_session cookie if present
    response.delete_cookie(key=LEGACY_SESSION_COOKIE_NAME, path="/")
    set_csrf_cookie(response, csrf_token)


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(key=LEGACY_SESSION_COOKIE_NAME, path="/")
    clear_csrf_cookie(response)


def extract_session_token(request: Request) -> Optional[str]:
    """Read session JWT exclusively from HttpOnly cookie."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return token.strip() if token else None


def is_session_valid(db: Session, *, user_id: str, jti: str, token_version: int) -> Optional[Tuple[User, UserSession]]:
    """Validate user, active status, token_version, and unrevoked/unexpired session row."""
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    if int(user.token_version) != int(token_version):
        return None

    session_row = db.query(UserSession).filter(UserSession.jti == jti, UserSession.user_id == user_id).first()
    if session_row is None or session_row.revoked_at is not None:
        return None

    now = datetime.now(timezone.utc)
    if _ensure_utc(session_row.expires_at) <= now:
        return None

    # Throttle last_seen_at updates to once per 60s to keep SQLite writes minimal
    if (now - _ensure_utc(session_row.last_seen_at)).total_seconds() >= 60:
        session_row.last_seen_at = now
        db.commit()

    return user, session_row


def revoke_session_by_jti(db: Session, jti: str) -> bool:
    session_row = db.query(UserSession).filter(UserSession.jti == jti).first()
    if session_row is None or session_row.revoked_at is not None:
        return False
    session_row.revoked_at = datetime.now(timezone.utc)
    return True


def revoke_all_user_sessions(db: Session, user_id: str) -> int:
    now = datetime.now(timezone.utc)
    updated = (
        db.query(UserSession)
        .filter(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .update({UserSession.revoked_at: now}, synchronize_session=False)
    )
    return int(updated or 0)
