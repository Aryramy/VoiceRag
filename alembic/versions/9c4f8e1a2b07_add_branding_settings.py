"""Add singleton branding_settings table

Revision ID: 9c4f8e1a2b07
Revises: 4b7e2d1a9c03
Create Date: 2026-12-08 12:30:00.000000
"""

from typing import Sequence, Union
import json
from alembic import op
import sqlalchemy as sa

revision: str = "9c4f8e1a2b07"
down_revision: Union[str, Sequence[str], None] = "4b7e2d1a9c03"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_DEFAULT_PROMPTS_JSON = json.dumps(
    [
        {
            "title": "Emergency Task SLA Policy",
            "query": "What is the emergency task SLA policy and how should urgent requests be handled?",
        },
        {
            "title": "Compressed Delivery (Section 2.3)",
            "query": "Explain compressed delivery requirements under Section 2.3 of the SLA.",
        },
        {
            "title": "Priority Escalation Workflow",
            "query": "What is the required procedure for escalating critical priority tasks?",
        },
    ]
)


def upgrade() -> None:
    op.create_table(
        "branding_settings",
        sa.Column("id", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("app_title", sa.String(length=80), nullable=False, server_default="VoiceRag"),
        sa.Column(
            "app_subtitle",
            sa.String(length=160),
            nullable=False,
            server_default="Enterprise AI Voice & Knowledge Assistant",
        ),
        sa.Column(
            "app_description",
            sa.String(length=500),
            nullable=False,
            server_default="Multilingual voice and document RAG platform.",
        ),
        sa.Column("organization_name", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("admin_portal_title", sa.String(length=80), nullable=False, server_default="Control Plane"),
        sa.Column("logo_light_file", sa.String(length=255), nullable=True),
        sa.Column("logo_dark_file", sa.String(length=255), nullable=True),
        sa.Column("logo_mark_file", sa.String(length=255), nullable=True),
        sa.Column("favicon_file", sa.String(length=255), nullable=True),
        sa.Column("primary_color", sa.String(length=7), nullable=False, server_default="#2563EB"),
        sa.Column("accent_color", sa.String(length=7), nullable=False, server_default="#4F46E5"),
        sa.Column("default_theme", sa.String(length=16), nullable=False, server_default="dark"),
        sa.Column("welcome_headline", sa.String(length=160), nullable=False, server_default="What can I help you find?"),
        sa.Column(
            "welcome_subtext",
            sa.String(length=300),
            nullable=False,
            server_default="Voice-first grounded answers backed by verified internal documentation.",
        ),
        sa.Column("starter_prompts_json", sa.Text(), nullable=False, server_default=_DEFAULT_PROMPTS_JSON),
        sa.Column("ai_disclaimer", sa.String(length=300), nullable=False, server_default=""),
        sa.Column("login_notice", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("support_email", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("support_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("privacy_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("terms_url", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("copyright_text", sa.String(length=160), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("id = 1", name="ck_branding_settings_singleton"),
        sa.CheckConstraint("default_theme IN ('system', 'light', 'dark')", name="ck_branding_default_theme"),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("branding_settings")
