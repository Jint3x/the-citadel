"""``citadel database prepare``: everything that has to happen before the server can start."""

import psycopg
from alembic.util import CommandError
from sqlalchemy.exc import DBAPIError

from citadel.database.connection import (
    DatabaseError,
    create,
    explained,
    parse_address,
    transaction,
)
from citadel.database.rights import may_change_tables, set_rights
from citadel.database.versions import update


def prepare_database(migration_address: str, server_address: str) -> None:
    """Create or update the tables, and give the role of the server its rights.

    ``server_address`` is only asked for its role. Everything happens in one transaction, so
    a failure leaves the database as it was.
    """
    role = parse_address(server_address).username
    if not role:
        message = "the address of the server names no role"
        raise DatabaseError(message)
    engine = create(migration_address)
    try:
        with explained(), transaction(engine) as connection:
            try:
                update(connection)
            except CommandError:
                message = "a newer version of the Citadel has prepared it"
                raise DatabaseError(message) from None
            try:
                set_rights(connection, role)
            except DBAPIError as error:
                if not isinstance(error.orig, psycopg.errors.UndefinedObject):
                    raise
                message = "the role of the server doesn't exist"
                raise DatabaseError(message) from None
            if may_change_tables(connection, role):
                message = (
                    "the role of the server could change the tables. It needs a role of its"
                    " own without any rights, and the database has to belong to the other one"
                )
                raise DatabaseError(message)
    finally:
        engine.dispose()
