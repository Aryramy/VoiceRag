"""SQLAlchemy ORM models for VoiceRAG authentication, invitations, sessions, and audit logs."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.auth.database import AuthBase


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


class User(AuthBase):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'admin')", name="ck_users_role"),
        Index("ix_users_email_nocase", text("email COLLATE NOCASE"), unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list["UserSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class UserInvitation(AuthBase):
    __tablename__ = "user_invitations"
    __table_args__ = (
        CheckConstraint("assigned_role IN ('user', 'admin')", name="ck_user_invitations_role"),
        Index("ix_user_invitations_email_nocase", text("email COLLATE NOCASE")),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    assigned_role: Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    initial_quota_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    invited_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class UserQuota(AuthBase):
    """Per-user recurring budget or lifetime credit balance policy in voicerag_auth.db."""

    __tablename__ = "user_quotas"
    __table_args__ = (
        CheckConstraint("quota_mode IN ('daily', 'weekly', 'monthly', 'lifetime')", name="ck_user_quotas_mode"),
        CheckConstraint("enforcement_mode IN ('hard_block', 'soft_warn')", name="ck_user_quotas_enforcement"),
        CheckConstraint("warning_threshold_pct >= 1 AND warning_threshold_pct <= 99", name="ck_user_quotas_warn_pct"),
    )

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    quota_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    max_spend_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bonus_spend_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    bonus_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bonus_period_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    enforcement_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="hard_block")
    warning_threshold_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    count_local_tokens: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    period_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AuthAuditLog(AuthBase):
    __tablename__ = "auth_audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(320), nullable=False, default="")
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


@event.listens_for(AuthAuditLog, "before_update")
def _prevent_audit_update(_mapper, _connection, _target) -> None:
    raise PermissionError("auth_audit_logs is append-only; updates are prohibited.")


@event.listens_for(AuthAuditLog, "before_delete")
def _prevent_audit_delete(_mapper, _connection, _target) -> None:
    raise PermissionError("auth_audit_logs is append-only; deletions are prohibited.")


class UserSession(AuthBase):
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    jti: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    user: Mapped["User"] = relationship(back_populates="sessions")


class AuthAclState(AuthBase):
    """Monotonic authorization version table for cache invalidation and visibility tracking."""

    __tablename__ = "auth_acl_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class BrandingSettings(AuthBase):
    """Singleton enterprise branding & white-labeling configuration row (id = 1)."""

    __tablename__ = "branding_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_branding_settings_singleton"),
        CheckConstraint("default_theme IN ('system', 'light', 'dark')", name="ck_branding_default_theme"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    app_title: Mapped[str] = mapped_column(String(80), nullable=False, default="VoiceRag")
    app_subtitle: Mapped[str] = mapped_column(
        String(160), nullable=False, default="Enterprise AI Voice & Knowledge Assistant"
    )
    app_description: Mapped[str] = mapped_column(
        String(500), nullable=False, default="Multilingual voice and document RAG platform."
    )
    organization_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    admin_portal_title: Mapped[str] = mapped_column(String(80), nullable=False, default="Control Plane")
    logo_light_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_dark_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    logo_mark_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    favicon_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    primary_color: Mapped[str] = mapped_column(String(7), nullable=False, default="#2563EB")
    accent_color: Mapped[str] = mapped_column(String(7), nullable=False, default="#4F46E5")
    default_theme: Mapped[str] = mapped_column(String(16), nullable=False, default="dark")
    welcome_headline: Mapped[str] = mapped_column(String(160), nullable=False, default="What can I help you find?")
    welcome_subtext: Mapped[str] = mapped_column(
        String(300),
        nullable=False,
        default="Voice-first grounded answers backed by verified internal documentation.",
    )
    starter_prompts_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    ai_disclaimer: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    login_notice: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    support_email: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    support_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    privacy_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    terms_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    copyright_text: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_by_user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
