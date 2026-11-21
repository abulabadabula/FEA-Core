"""Explicit migration entry. Never reads or mutates a remote database on import."""

import os

from alembic import context
from sqlalchemy import Connection, text

from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.mappings import Base

config = context.config


def include_name(name: str | None, type_: str, parent_names: dict[str, str | None]) -> bool:
    return type_ != "schema" or name == "fea"


def run(connection: Connection) -> None:
    connection.execute(text("CREATE SCHEMA IF NOT EXISTS fea"))
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=include_name,
        version_table_schema="fea",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url="postgresql+psycopg://",
        target_metadata=Base.metadata,
        version_table_schema="fea",
        literal_binds=True,
    )
    context.execute("CREATE SCHEMA IF NOT EXISTS fea")
    with context.begin_transaction():
        context.run_migrations()
elif config.attributes.get("connection") is not None:
    run(config.attributes["connection"])
else:
    migration_url = os.environ.get("FEA_MIGRATION_DATABASE_URL")
    if not migration_url:
        raise RuntimeError("CONFIG_REQUIRED: FEA_MIGRATION_DATABASE_URL is required")
    engine = make_engine(migration_url)
    try:
        with engine.begin() as migration_connection:
            run(migration_connection)
    finally:
        engine.dispose()
