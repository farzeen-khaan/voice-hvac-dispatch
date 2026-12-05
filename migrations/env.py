"""Alembic environment: runs migrations against DATABASE_URL using the app's own models."""

from alembic import context

import app.models  # noqa: F401  (registers tables on Base.metadata)
from app.db import Base, engine
from app.security import check_production_config

# A production deploy whose DATABASE_URL is missing would otherwise "migrate" a
# throwaway local SQLite file and report success.
check_production_config()

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of executing it: `alembic upgrade head --sql`."""
    context.configure(
        url=str(engine.url),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=engine.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # Tests pass their own connection; otherwise use the app's engine (DATABASE_URL).
    given = context.config.attributes.get("connection")
    if given is not None:
        _run(given)
        return
    with engine.connect() as connection:
        _run(connection)


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # SQLite can't ALTER most things in place; batch mode recreates the table.
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
