"""Alembic environment configuration for PrintLab.

Bridges SQLAlchemy metadata (``Base.metadata``) and ``settings.database_url`` so
incremental migrations from ``v2.0.70`` onward can run offline or online without
duplicating historical ``db_migrations_legacy*.py`` bootstrap blocks.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Ensure all ORM models register onto Base.metadata when alembic inspects schemas.
from backend.app import models as _models  # noqa: F401
from backend.app.core.config import settings
from backend.app.core.database import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _sync_database_url(async_or_sync_url: str) -> str:
    """Convert async driver DSNs into synchronous Alembic-compatible URLs."""
    return (
        async_or_sync_url.replace("sqlite+aiosqlite://", "sqlite://")
        .replace("postgresql+asyncpg://", "postgresql://")
        .strip()
    )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = _sync_database_url(str(settings.database_url))
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=url.startswith("sqlite"),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    section = config.get_section(config.config_ini_section, {})
    sync_url = _sync_database_url(str(settings.database_url))
    section["sqlalchemy.url"] = sync_url

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=sync_url.startswith("sqlite"),
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
