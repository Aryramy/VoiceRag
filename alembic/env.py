"""Alembic environment strictly scoped to VoiceRAG AuthBase (data/voicerag_auth.db)."""

import logging
from logging.config import fileConfig
from alembic import context
from sqlalchemy import pool
from app.auth.database import AuthBase, create_auth_engine
import app.auth.models  # noqa: F401 - ensure all AuthBase models are registered
from app.config import settings

config = context.config
if config.config_file_name is not None and not logging.getLogger().handlers:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = AuthBase.metadata


def _get_target_url() -> str:
    x_args = context.get_x_argument(as_dictionary=True)
    if "db_url" in x_args and x_args["db_url"]:
        return x_args["db_url"]
    configured = config.get_main_option("sqlalchemy.url")
    if configured and configured != "sqlite:///./data/voicerag_auth.db":
        return configured
    return settings.AUTH_DB_URL


def run_migrations_offline() -> None:
    url = _get_target_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _get_target_url()
    connectable = create_auth_engine(url)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
