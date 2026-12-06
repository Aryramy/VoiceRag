"""Pydantic request and response schemas for authentication and invitations."""

from datetime import datetime, timezone
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=1, max_length=256)


class AuthMeResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: Literal["user", "admin"]
    capabilities: List[str]


class InviteCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    assigned_role: Literal["user", "admin"] = "user"
    confirm_password: Optional[str] = Field(default=None, max_length=256)


class InviteCreateResponse(BaseModel):
    id: str
    email: str
    assigned_role: Literal["user", "admin"]
    expires_at: datetime
    invite_url: str

    @field_validator("expires_at", mode="before")
    @classmethod
    def _tz_expires(cls, v):
        return _as_utc(v)


class InviteSummaryResponse(BaseModel):
    id: str
    email: str
    assigned_role: Literal["user", "admin"]
    invited_by: str
    expires_at: datetime
    used_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    created_at: datetime
    status: Literal["pending", "redeemed", "revoked", "expired"]

    @field_validator("expires_at", "used_at", "revoked_at", "created_at", mode="before")
    @classmethod
    def _tz_dates(cls, v):
        return _as_utc(v)


class InviteStatusResponse(BaseModel):
    valid: bool
    status: Literal["valid", "invalid", "expired", "revoked", "used"]
    email: Optional[str] = None
    assigned_role: Optional[Literal["user", "admin"]] = None
    expires_at: Optional[datetime] = None

    @field_validator("expires_at", mode="before")
    @classmethod
    def _tz_status_exp(cls, v):
        return _as_utc(v)


class AcceptInviteRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=512)
    full_name: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=8, max_length=256)


class UserSummaryResponse(BaseModel):
    id: str
    email: str
    full_name: str
    role: Literal["user", "admin"]
    is_active: bool
    token_version: int
    created_at: datetime
    last_login_at: Optional[datetime] = None

    @field_validator("created_at", "last_login_at", mode="before")
    @classmethod
    def _tz_user_dates(cls, v):
        return _as_utc(v)


class UserUpdateRequest(BaseModel):
    role: Optional[Literal["user", "admin"]] = None
    is_active: Optional[bool] = None


class AuditLogEntryResponse(BaseModel):
    id: str
    actor_email: str
    action: str
    target: str
    details: str
    request_id: Optional[str] = None
    created_at: datetime

    @field_validator("created_at", mode="before")
    @classmethod
    def _tz_audit_date(cls, v):
        return _as_utc(v)


class AuditLogListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[AuditLogEntryResponse]
