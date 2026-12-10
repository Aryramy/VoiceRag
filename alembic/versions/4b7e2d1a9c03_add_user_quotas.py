"""Add user_quotas table and user_invitations.initial_quota_json

Revision ID: 4b7e2d1a9c03
Revises: 19d77e64ca8e
Create Date: 2026-12-08 10:20:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "4b7e2d1a9c03"
down_revision: Union[str, Sequence[str], None] = "19d77e64ca8e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_quotas",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("quota_mode", sa.String(length=16), nullable=False, server_default="monthly"),
        sa.Column("max_spend_usd", sa.Float(), nullable=True),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column("bonus_spend_usd", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("bonus_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bonus_period_key", sa.String(length=32), nullable=True),
        sa.Column("enforcement_mode", sa.String(length=16), nullable=False, server_default="hard_block"),
        sa.Column("warning_threshold_pct", sa.Integer(), nullable=False, server_default="80"),
        sa.Column("count_local_tokens", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("period_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_paused", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quota_mode IN ('daily', 'weekly', 'monthly', 'lifetime')", name="ck_user_quotas_mode"),
        sa.CheckConstraint("enforcement_mode IN ('hard_block', 'soft_warn')", name="ck_user_quotas_enforcement"),
        sa.CheckConstraint("warning_threshold_pct >= 1 AND warning_threshold_pct <= 99", name="ck_user_quotas_warn_pct"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    with op.batch_alter_table("user_invitations", schema=None) as batch_op:
        batch_op.add_column(sa.Column("initial_quota_json", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("user_invitations", schema=None) as batch_op:
        batch_op.drop_column("initial_quota_json")
    op.drop_table("user_quotas")
