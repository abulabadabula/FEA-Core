"""Source-tree migration runner for operators/tests; not called by application startup."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine

from fea_backend.errors import BackendError


def migration_config() -> Config:
    root = Path(__file__).resolve().parents[4]
    directory = root / "migrations"
    ini = root / "alembic.ini"
    if not ini.is_file():
        directory = Path(__file__).resolve().parents[2] / "_migrations"
        ini = directory / "alembic.ini"
    if not ini.is_file():
        raise BackendError(
            "MIGRATION_FILES_MISSING", "Packaged migration resources are unavailable"
        )
    config = Config(str(ini))
    config.set_main_option("script_location", str(directory))
    return config


def upgrade(engine: Engine, revision: str = "head") -> None:
    with engine.begin() as connection:
        upgrade_connection(connection, revision)


def upgrade_connection(connection: Connection, revision: str = "head") -> None:
    """Use an existing operator transaction, including a guarded isolated restore."""
    config = migration_config()
    config.attributes["connection"] = connection
    command.upgrade(config, revision)
