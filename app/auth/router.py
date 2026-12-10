"""Authentication endpoints: login, logout, /me, invite-status, and accept-invite."""

from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.csrf import validate_origin_header
from app.auth.database import get_auth_db
from app.auth.dependencies import AuthenticatedUser, get_capabilities_for_role, get_current_user
from app.auth.invitations import accept_invitation_transactional, inspect_invitation_token
from app.auth.models import User, normalize_email
from app.auth.password import check_needs_rehash, hash_password, verify_password
from app.auth.rate_limit import (
    client_ip_from_request,
    invite_accept_rate_limiter,
    invite_status_rate_limiter,
    login_rate_limiter,
)
from app.auth.schemas import (
    AcceptInviteRequest,
    AuthMeResponse,
    InviteStatusResponse,
    LoginRequest,
    UserQuotaEvaluationResponse,
)
from app.auth.sessions import (
    clear_auth_cookies,
    create_user_session,
    revoke_session_by_jti,
    set_auth_cookies,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
quota_router = APIRouter(prefix="/api/quota", tags=["quotas"])

# Dummy Argon2id hash used when email does not exist so timing matches valid-email checks
_DUMMY_ARGON2ID_HASH = hash_password("Dummy!TimingProtection#2026")


@router.post("/login")
def login(
    req: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_auth_db),
):
    """Authenticate user with email + Argon2id password and issue HttpOnly JWT + CSRF cookies."""
    validate_origin_header(request)
    norm_email = normalize_email(req.email)
    ip = client_ip_from_request(request)
    login_rate_limiter.check(f"ip:{ip}")
    login_rate_limiter.check(f"acct:{ip}:{norm_email}")

    req_id = request.headers.get("X-Request-ID")
    user = db.query(User).filter(User.email == norm_email).first()

    if user is None:
        # Constant-cost verification against dummy hash to prevent user enumeration
        verify_password(req.password, _DUMMY_ARGON2ID_HASH)
        record_audit_event(
            db,
            actor_email=norm_email or "anonymous",
            action="LOGIN_FAILED",
            target=norm_email or "unknown",
            details="Invalid credentials",
            request_id=req_id,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    password_ok = verify_password(req.password, user.password_hash)
    if not password_ok or not user.is_active:
        reason = "Invalid credentials" if not password_ok else "Authentication denied (inactive)"
        record_audit_event(
            db,
            actor_email=norm_email,
            action="LOGIN_FAILED",
            target=user.id,
            details=reason,
            request_id=req_id,
        )
        db.commit()
        # Generic error: never reveal whether account exists or is deactivated
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(req.password)

    now = datetime.now(timezone.utc)
    user.last_login_at = now
    _session_row, access_jwt, csrf_token = create_user_session(db, user)
    record_audit_event(
        db,
        actor_email=user.email,
        action="LOGIN_SUCCESS",
        target=user.id,
        details=f"Session issued (role={user.role}, token_version={user.token_version})",
        request_id=req_id,
    )
    db.commit()

    set_auth_cookies(response, access_jwt, csrf_token)
    return {
        "status": "ok",
        "authenticated": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "capabilities": get_capabilities_for_role(user.role),
        },
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_auth_db),
):
    """Revoke current session jti, clear auth cookies, and record LOGOUT audit event."""
    revoke_session_by_jti(db, current_user.jti)
    record_audit_event(
        db,
        actor_email=current_user.email,
        action="LOGOUT",
        target=current_user.id,
        details=f"Revoked session {current_user.jti}",
        request_id=request.headers.get("X-Request-ID"),
    )
    db.commit()
    clear_auth_cookies(response)
    return {"status": "ok", "authenticated": False}


@router.get("/me", response_model=AuthMeResponse)
def get_me(current_user: AuthenticatedUser = Depends(get_current_user)) -> AuthMeResponse:
    """Return database-backed authenticated user profile and capabilities."""
    return AuthMeResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,  # type: ignore[arg-type]
        capabilities=current_user.capabilities,
    )


@router.get("/invite-status", response_model=InviteStatusResponse)
def invite_status(
    request: Request,
    token: Optional[str] = Query(default=None),
    x_invite_token: Optional[str] = Header(default=None, alias="X-Invite-Token"),
    db: Session = Depends(get_auth_db),
) -> InviteStatusResponse:
    """Inspect invitation validity via SHA-256 hash without revealing sensitive internals."""
    invite_status_rate_limiter.check(f"ip:{client_ip_from_request(request)}")
    raw_token = (x_invite_token or token or "").strip()
    inv_status, inv = inspect_invitation_token(db, raw_token)
    if inv_status != "valid" or inv is None:
        return InviteStatusResponse(valid=False, status=inv_status)  # type: ignore[arg-type]
    return InviteStatusResponse(
        valid=True,
        status="valid",
        email=inv.email,
        assigned_role=inv.assigned_role,  # type: ignore[arg-type]
        expires_at=inv.expires_at,
    )


@router.post("/accept-invite", status_code=status.HTTP_201_CREATED)
def accept_invite(
    req: AcceptInviteRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_auth_db),
):
    """Atomically redeem a single-use invitation and establish an authenticated session."""
    validate_origin_header(request)
    invite_accept_rate_limiter.check(f"ip:{client_ip_from_request(request)}")

    user_dict, access_jwt, csrf_token = accept_invitation_transactional(
        db,
        raw_token=req.token,
        full_name=req.full_name,
        password=req.password,
        request_id=request.headers.get("X-Request-ID"),
    )
    set_auth_cookies(response, access_jwt, csrf_token)
    return {
        "status": "ok",
        "authenticated": True,
        "user": {
            **user_dict,
            "capabilities": get_capabilities_for_role(user_dict["role"]),
        },
    }


@quota_router.get("/me", response_model=UserQuotaEvaluationResponse)
async def get_my_quota(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> UserQuotaEvaluationResponse:
    """Return the signed-in user's own Spend & Token quota status (never blocked by quota limits)."""
    from app.core.quotas import evaluate_user_quota

    ev = await evaluate_user_quota(current_user.id, fresh=False)
    return UserQuotaEvaluationResponse(**ev)
