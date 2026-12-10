"""Pydantic request and response schemas for authentication and invitations."""

from datetime import datetime, timezone
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


def _as_utc(dt: Optional[datetime | str]) -> Optional[datetime]:
    if dt is None:
        return None
    if isinstance(dt, str):
        s = dt.strip()
        if not s:
            return None
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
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


class UserQuotaConfigInput(BaseModel):
    quota_mode: Literal["daily", "weekly", "monthly", "lifetime"] = "monthly"
    max_spend_usd: Optional[float] = Field(default=None, ge=0.0)
    max_tokens: Optional[int] = Field(default=None, ge=0)
    enforcement_mode: Literal["hard_block", "soft_warn"] = "hard_block"
    warning_threshold_pct: int = Field(default=80, ge=1, le=99)
    count_local_tokens: bool = False
    is_paused: bool = False


class UserQuotaTopupRequest(BaseModel):
    add_spend_usd: float = Field(default=0.0, ge=0.0)
    add_tokens: int = Field(default=0, ge=0)


class UserQuotaResetRequest(BaseModel):
    clear_bonus: bool = False


class UserQuotaEvaluationResponse(BaseModel):
    user_id: str
    has_quota_row: bool
    quota_mode: Literal["daily", "weekly", "monthly", "lifetime"]
    period_key: str
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    max_spend_usd: Optional[float] = None
    bonus_spend_usd: float = 0.0
    effective_max_spend_usd: Optional[float] = None
    used_spend_usd: float = 0.0
    remaining_spend_usd: Optional[float] = None
    spend_pct: Optional[float] = None
    max_tokens: Optional[int] = None
    bonus_tokens: int = 0
    effective_max_tokens: Optional[int] = None
    used_tokens: int = 0
    remaining_tokens: Optional[int] = None
    tokens_pct: Optional[float] = None
    enforcement_mode: Literal["hard_block", "soft_warn"] = "hard_block"
    warning_threshold_pct: int = 80
    count_local_tokens: bool = False
    period_reset_at: Optional[datetime] = None
    is_paused: bool = False
    status: Literal["unlimited", "ok", "warning", "exceeded_soft", "blocked", "paused"]
    allowed: bool = True
    reason: Optional[str] = None
    bonus_cleared: bool = False

    @field_validator("period_start", "period_end", "period_reset_at", mode="before")
    @classmethod
    def _tz_quota_dates(cls, v):
        return _as_utc(v)


class InviteCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    assigned_role: Literal["user", "admin"] = "user"
    confirm_password: Optional[str] = Field(default=None, max_length=256)
    initial_quota: Optional[UserQuotaConfigInput] = None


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
    quota: Optional[UserQuotaEvaluationResponse] = None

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


class BrandingStarterPrompt(BaseModel):
    title: str = Field(..., min_length=1, max_length=80)
    query: str = Field(..., min_length=1, max_length=240)

    @field_validator("title", "query")
    @classmethod
    def _clean_prompt_text(cls, v: str) -> str:
        cleaned = (v or "").replace("\r", " ").replace("\n", " ").strip()
        if not cleaned:
            raise ValueError("Starter prompt fields cannot be blank.")
        return cleaned


class BrandingUpdateRequest(BaseModel):
    app_title: str = Field(..., min_length=1, max_length=80)
    app_subtitle: str = Field(default="Enterprise AI Voice & Knowledge Assistant", max_length=160)
    app_description: str = Field(default="Multilingual voice and document RAG platform.", max_length=500)
    organization_name: str = Field(default="", max_length=120)
    admin_portal_title: str = Field(default="Control Plane", min_length=1, max_length=80)
    primary_color: str = Field(default="#2563EB", min_length=7, max_length=7)
    accent_color: str = Field(default="#4F46E5", min_length=7, max_length=7)
    default_theme: Literal["system", "light", "dark"] = "dark"
    welcome_headline: str = Field(default="What can I help you find?", max_length=160)
    welcome_subtext: str = Field(
        default="Voice-first grounded answers backed by verified internal documentation.",
        max_length=300,
    )
    starter_prompts: List[BrandingStarterPrompt] = Field(default_factory=list, max_length=4)
    ai_disclaimer: str = Field(default="", max_length=300)
    login_notice: str = Field(default="", max_length=200)
    support_email: str = Field(default="", max_length=255)
    support_url: str = Field(default="", max_length=500)
    privacy_url: str = Field(default="", max_length=500)
    terms_url: str = Field(default="", max_length=500)
    copyright_text: str = Field(default="", max_length=160)


class BrandingPublicResponse(BaseModel):
    app_title: str
    app_subtitle: str
    app_description: str
    organization_name: str
    admin_portal_title: str
    logo_light_url: Optional[str] = None
    logo_dark_url: Optional[str] = None
    logo_mark_url: Optional[str] = None
    favicon_url: Optional[str] = None
    primary_color: str
    accent_color: str
    default_theme: Literal["system", "light", "dark"]
    welcome_headline: str
    welcome_subtext: str
    starter_prompts: List[BrandingStarterPrompt]
    ai_disclaimer: str
    login_notice: str
    support_email: str
    support_url: str
    privacy_url: str
    terms_url: str
    copyright_text: str
    version: int
    updated_at: datetime

    @field_validator("updated_at", mode="before")
    @classmethod
    def _tz_branding_updated(cls, v):
        return _as_utc(v)
