"""Administrative RBAC endpoints: users, invitations, and append-only audit logs."""

import logging
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.database import get_auth_db
from app.auth.dependencies import AuthenticatedUser, require_admin
from app.auth.invitations import (
    compute_invitation_status,
    create_invitation,
    cleanup_non_pending_invitations,
    delete_non_pending_invitation,
    list_invitations,
    revoke_invitation,
)
from app.auth.models import AuthAuditLog, User, UserInvitation, UserSession
from app.auth.password import verify_password
from app.auth.rate_limit import client_ip_from_request, invite_create_rate_limiter
from app.auth.schemas import (
    AuditLogEntryResponse,
    AuditLogListResponse,
    InviteCreateRequest,
    InviteCreateResponse,
    InviteSummaryResponse,
    UserSummaryResponse,
    UserUpdateRequest,
    UserQuotaConfigInput,
    UserQuotaEvaluationResponse,
    UserQuotaResetRequest,
    UserQuotaTopupRequest,
)
from app.auth.sessions import revoke_all_user_sessions
from app.core.database import delete_user_conversations

logger = logging.getLogger(__name__)

ADMIN_REAUTH_WINDOW_SECONDS = 600  # 10 minutes

router = APIRouter(prefix="/api/admin", tags=["admin-rbac"], dependencies=[Depends(require_admin)])


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _verify_elevated_admin_confirmation(
    db: Session,
    admin_user: AuthenticatedUser,
    confirm_password: Optional[str],
) -> None:
    """Require recent reauthentication (<=10 min) or valid current password when creating admin invites."""
    if confirm_password is not None:
        db_user = db.get(User, admin_user.id)
        if db_user is None or not verify_password(confirm_password, db_user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Reauthentication failed: invalid confirmation password.",
            )
        return

    age_seconds = (datetime.now(timezone.utc) - _ensure_utc(admin_user.session_created_at)).total_seconds()
    if age_seconds > ADMIN_REAUTH_WINDOW_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Creating an admin invitation requires recent authentication or confirm_password.",
        )


@router.get("/users", response_model=List[UserSummaryResponse])
async def list_users(db: Session = Depends(get_auth_db)) -> List[UserSummaryResponse]:
    """List registered accounts with live quota evaluations without exposing secrets."""
    from app.core.quotas import evaluate_all_users_quotas

    users = db.query(User).order_by(User.created_at.desc()).all()
    quota_map = await evaluate_all_users_quotas([u.id for u in users])
    return [
        UserSummaryResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,  # type: ignore[arg-type]
            is_active=u.is_active,
            token_version=u.token_version,
            created_at=u.created_at,
            last_login_at=u.last_login_at,
            quota=UserQuotaEvaluationResponse(**quota_map[u.id]) if u.id in quota_map else None,
        )
        for u in users
    ]


@router.get("/users/{user_id}/quota", response_model=UserQuotaEvaluationResponse)
async def get_user_quota_admin(
    user_id: str,
    db: Session = Depends(get_auth_db),
) -> UserQuotaEvaluationResponse:
    """Return a user's current quota configuration and live period usage."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    from app.core.quotas import evaluate_user_quota

    ev = await evaluate_user_quota(user_id, fresh=True)
    return UserQuotaEvaluationResponse(**ev)


@router.put("/users/{user_id}/quota", response_model=UserQuotaEvaluationResponse)
async def put_user_quota_admin(
    user_id: str,
    req: UserQuotaConfigInput,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> UserQuotaEvaluationResponse:
    """Create or update a user's quota policy; clears stale bonuses on quota_mode change."""
    from app.core.quotas import evaluate_user_quota, upsert_user_quota

    _, bonus_cleared = upsert_user_quota(
        db,
        user_id=user_id,
        quota_mode=req.quota_mode,
        max_spend_usd=req.max_spend_usd,
        max_tokens=req.max_tokens,
        enforcement_mode=req.enforcement_mode,
        warning_threshold_pct=req.warning_threshold_pct,
        count_local_tokens=req.count_local_tokens,
        is_paused=req.is_paused,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    ev = await evaluate_user_quota(user_id, fresh=True)
    ev["bonus_cleared"] = bonus_cleared
    return UserQuotaEvaluationResponse(**ev)


@router.post("/users/{user_id}/quota/topup", response_model=UserQuotaEvaluationResponse)
async def post_user_quota_topup(
    user_id: str,
    req: UserQuotaTopupRequest,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> UserQuotaEvaluationResponse:
    """Grant one-off Spend USD and/or Token top-up credits scoped cleanly to the current period."""
    from app.core.quotas import apply_quota_topup, evaluate_user_quota

    apply_quota_topup(
        db,
        user_id=user_id,
        add_spend_usd=req.add_spend_usd,
        add_tokens=req.add_tokens,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    ev = await evaluate_user_quota(user_id, fresh=True)
    return UserQuotaEvaluationResponse(**ev)


@router.post("/users/{user_id}/quota/reset", response_model=UserQuotaEvaluationResponse)
async def post_user_quota_reset(
    user_id: str,
    request: Request,
    req: Optional[UserQuotaResetRequest] = None,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> UserQuotaEvaluationResponse:
    """Non-destructively advance period_reset_at without deleting api_usage_records."""
    from app.core.quotas import evaluate_user_quota, reset_user_quota_window

    reset_user_quota_window(
        db,
        user_id=user_id,
        clear_bonus=bool(req.clear_bonus) if req else False,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    ev = await evaluate_user_quota(user_id, fresh=True)
    return UserQuotaEvaluationResponse(**ev)


@router.patch("/users/{user_id}", response_model=UserSummaryResponse)
async def update_user(
    user_id: str,
    req: UserUpdateRequest,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> UserSummaryResponse:
    """Update a user's role or active status, invalidating active sessions transactionally."""
    if req.role is None and req.is_active is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No update fields supplied.")

    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == admin_user.id:
        if req.role is not None and req.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrators cannot demote their own account.",
            )
        if req.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Administrators cannot deactivate their own account.",
            )

    new_role = req.role if req.role is not None else target.role
    new_active = req.is_active if req.is_active is not None else target.is_active

    # Last-active-admin safeguard
    was_active_admin = target.role == "admin" and target.is_active
    will_be_active_admin = new_role == "admin" and new_active
    if was_active_admin and not will_be_active_admin:
        active_admin_count = (
            db.query(func.count(User.id))
            .filter(User.role == "admin", User.is_active.is_(True))
            .scalar()
        )
        if (active_admin_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot demote or deactivate the last active administrator.",
            )

    req_id = request.headers.get("X-Request-ID")
    security_changed = False

    if req.role is not None and req.role != target.role:
        old_role = target.role
        target.role = req.role
        security_changed = True
        record_audit_event(
            db,
            actor_email=admin_user.email,
            action="ROLE_CHANGED",
            target=target.email,
            details=f"{old_role} -> {req.role} (token_version={target.token_version + 1})",
            request_id=req_id,
        )

    if req.is_active is not None and req.is_active != target.is_active:
        target.is_active = req.is_active
        security_changed = True
        action_name = "USER_REACTIVATED" if req.is_active else "USER_DEACTIVATED"
        record_audit_event(
            db,
            actor_email=admin_user.email,
            action=action_name,
            target=target.email,
            details=f"is_active={req.is_active} (token_version={target.token_version + 1})",
            request_id=req_id,
        )

    if security_changed:
        target.token_version += 1
        revoke_all_user_sessions(db, target.id)

    db.commit()
    db.refresh(target)

    if security_changed:
        try:
            from app.auth.livekit_control import evict_user_voice_rooms

            await evict_user_voice_rooms(target.id)
        except Exception:
            pass

    return UserSummaryResponse(
        id=target.id,
        email=target.email,
        full_name=target.full_name,
        role=target.role,  # type: ignore[arg-type]
        is_active=target.is_active,
        token_version=target.token_version,
        created_at=target.created_at,
        last_login_at=target.last_login_at,
    )


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: str,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
):
    """Permanently delete a deactivated non-admin user while preserving audit_logs and usage history."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == admin_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrators cannot delete their own account.",
        )
    if target.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator accounts cannot be deleted.",
        )
    if target.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Active users must be deactivated before permanent deletion.",
        )

    issued_invite = db.query(UserInvitation.id).filter(UserInvitation.invited_by == target.id).first()
    if issued_invite is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete user because they have issued invitations in invitation history.",
        )

    deleted_id = target.id
    deleted_email = target.email
    deleted_role = target.role
    req_id = request.headers.get("X-Request-ID")

    db.query(UserSession).filter(UserSession.user_id == deleted_id).delete(synchronize_session=False)
    db.delete(target)
    record_audit_event(
        db,
        actor_email=admin_user.email,
        action="USER_DELETED",
        target=deleted_email,
        details=f"user_id={deleted_id}; email={deleted_email}; role={deleted_role}; was_active=False",
        request_id=req_id,
    )
    db.commit()

    try:
        await delete_user_conversations(deleted_id)
    except Exception as exc:
        logger.warning(f"Failed deleting conversations for deleted user {deleted_id}: {exc}")

    try:
        from app.auth.livekit_control import evict_user_voice_rooms

        await evict_user_voice_rooms(deleted_id)
    except Exception:
        pass

    return {"status": "ok", "deleted_user_id": deleted_id, "email": deleted_email}


@router.post("/invitations", response_model=InviteCreateResponse, status_code=status.HTTP_201_CREATED)
def create_user_invitation(
    req: InviteCreateRequest,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> InviteCreateResponse:
    invite_create_rate_limiter.check(f"admin:{admin_user.id}:{client_ip_from_request(request)}")
    if req.assigned_role == "admin":
        _verify_elevated_admin_confirmation(db, admin_user, req.confirm_password)

    inv, _raw_token, invite_url = create_invitation(
        db,
        email=req.email,
        assigned_role=req.assigned_role,
        invited_by_user=admin_user,
        request_id=request.headers.get("X-Request-ID"),
        initial_quota=req.initial_quota.model_dump() if req.initial_quota is not None else None,
    )
    return InviteCreateResponse(
        id=inv.id,
        email=inv.email,
        assigned_role=inv.assigned_role,  # type: ignore[arg-type]
        expires_at=inv.expires_at,
        invite_url=invite_url,
    )


@router.get("/invitations", response_model=List[InviteSummaryResponse])
def get_user_invitations(db: Session = Depends(get_auth_db)) -> List[InviteSummaryResponse]:
    now = datetime.now(timezone.utc)
    rows = list_invitations(db)
    return [
        InviteSummaryResponse(
            id=r.id,
            email=r.email,
            assigned_role=r.assigned_role,  # type: ignore[arg-type]
            invited_by=r.invited_by,
            expires_at=r.expires_at,
            used_at=r.used_at,
            revoked_at=r.revoked_at,
            created_at=r.created_at,
            status=compute_invitation_status(r, now=now),  # type: ignore[arg-type]
        )
        for r in rows
    ]


@router.delete("/invitations/cleanup")
def cleanup_invitations_endpoint(
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
):
    deleted_count = cleanup_non_pending_invitations(
        db,
        admin_user=admin_user,
        request_id=request.headers.get("X-Request-ID"),
    )
    return {"status": "ok", "deleted_count": deleted_count}


@router.delete("/invitations/{invitation_id}")
def revoke_user_invitation(
    invitation_id: str,
    request: Request,
    purge: bool = Query(default=False),
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
):
    if purge:
        deleted_email = delete_non_pending_invitation(
            db,
            invitation_id=invitation_id,
            admin_user=admin_user,
            request_id=request.headers.get("X-Request-ID"),
        )
        return {"status": "ok", "id": invitation_id, "email": deleted_email, "deleted": True}
    inv = revoke_invitation(
        db,
        invitation_id=invitation_id,
        admin_user=admin_user,
        request_id=request.headers.get("X-Request-ID"),
    )
    return {"status": "ok", "id": inv.id, "revoked_at": inv.revoked_at}


@router.get("/audit-logs", response_model=AuditLogListResponse)
def get_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    actor: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
    target: Optional[str] = Query(default=None),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_auth_db),
) -> AuditLogListResponse:
    """Return paginated, filterable append-only security audit logs."""
    q = db.query(AuthAuditLog)
    if actor and actor.strip():
        q = q.filter(AuthAuditLog.actor_email.ilike(f"%{actor.strip()}%"))
    if action and action.strip() and action.strip().upper() != "ALL":
        q = q.filter(AuthAuditLog.action == action.strip().upper())
    if target and target.strip():
        q = q.filter(AuthAuditLog.target.ilike(f"%{target.strip()}%"))
    if date_from and date_from.strip():
        try:
            dt_from = _ensure_utc(datetime.fromisoformat(date_from.strip().replace("Z", "+00:00")))
            q = q.filter(AuthAuditLog.created_at >= dt_from)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_from ISO timestamp.")
    if date_to and date_to.strip():
        try:
            dt_to = _ensure_utc(datetime.fromisoformat(date_to.strip().replace("Z", "+00:00")))
            q = q.filter(AuthAuditLog.created_at <= dt_to)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_to ISO timestamp.")
    if search and search.strip():
        term = f"%{search.strip()}%"
        q = q.filter(
            or_(
                AuthAuditLog.actor_email.ilike(term),
                AuthAuditLog.action.ilike(term),
                AuthAuditLog.target.ilike(term),
                AuthAuditLog.details.ilike(term),
            )
        )

    total = q.count()
    rows = q.order_by(AuthAuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return AuditLogListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[
            AuditLogEntryResponse(
                id=r.id,
                actor_email=r.actor_email,
                action=r.action,
                target=r.target,
                details=r.details,
                request_id=r.request_id,
                created_at=r.created_at,
            )
            for r in rows
        ],
    )
