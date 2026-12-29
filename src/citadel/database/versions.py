"""Which version the tables have, and which one this program needs. Alembic knows both."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection

MIGRATIONS = Path(__file__).with_name("migrations")


def settings() -> Config:
    config = Config()
    # Alembic fills in what stands behind a percent sign.
    config.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    return config


def is_prepared(connection: Connection) -> bool:
    """Say whether the tables have exactly the version that this program needs."""
    needed = ScriptDirectory.from_config(settings()).get_heads()
    return set(MigrationContext.configure(connection).get_current_heads()) == set(
        needed
    )


def update(connection: Connection) -> None:
    """Run the missing migrations in the transaction of this connection."""
    config = settings()
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
