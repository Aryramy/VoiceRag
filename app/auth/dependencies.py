"""Reusable FastAPI authorization dependencies backed by voicerag_auth.db."""

from dataclasses import dataclass
from datetime import datetime
from typing import List
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from app.auth.audit import record_audit_event
from app.auth.csrf import enforce_csrf
from app.auth.database import get_auth_db
from app.auth.jwt import JWTValidationError, decode_access_token
from app.auth.sessions import extract_session_token, is_session_valid


def get_capabilities_for_role(role: str) -> List[str]:
    if role == "admin":
        return [
            "chat:use",
            "kb:read_all",
            "kb:write",
            "users:invite",
            "users:manage",
            "settings:edit",
            "audit:read",
        ]
    return [
        "chat:use",
        "kb:read_public",
        "conversations:own",
    ]


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    email: str
    full_name: str
    role: str
    is_active: bool
    token_version: int
    jti: str
    session_created_at: datetime
    capabilities: List[str]


def get_current_user(
    request: Request,
    db: Session = Depends(get_auth_db),
) -> AuthenticatedUser:
    """Validate HttpOnly JWT cookie, claims, session jti, token_version, active status, and CSRF."""
    raw_token = extract_session_token(request)
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        claims = decode_access_token(raw_token)
    except JWTValidationError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        )

    result = is_session_valid(
        db,
        user_id=claims["sub"],
        jti=claims["jti"],
        token_version=claims["token_version"],
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked or account inactive.",
        )

    user, session_row = result
    enforce_csrf(request, session_row.jti)

    return AuthenticatedUser(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        token_version=user.token_version,
        jti=session_row.jti,
        session_created_at=session_row.created_at,
        capabilities=get_capabilities_for_role(user.role),
    )


def require_admin(
    request: Request,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_auth_db),
) -> AuthenticatedUser:
    """Enforce database-backed admin role and audit every 403 denial."""
    if current_user.role != "admin":
        record_audit_event(
            db,
            actor_email=current_user.email,
            action="ACCESS_DENIED_403",
            target=f"{request.method} {request.url.path}",
            details=f"Blocked by require_admin (role={current_user.role})",
            request_id=request.headers.get("X-Request-ID"),
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return current_user
