"""The way to PostgreSQL. Nobody else opens a connection."""

from collections.abc import Generator
from contextlib import contextmanager

import psycopg
from sqlalchemy import URL, Connection, Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, DBAPIError

from citadel.database.rights import may_change_tables
from citadel.database.versions import is_prepared

CONNECT_TIMEOUT = 5  # seconds
LOCK_TIMEOUT = "5s"
# Every program that writes takes this lock. The number means nothing.
WRITE_LOCK = 8420

NOT_PREPARED = (
    "it isn't prepared for this version and this role: run `citadel database prepare`"
)

# What PostgreSQL and its client library say when they don't let us in. There is no code for
# it, and the text itself holds parts of the address.
REFUSALS = {
    "authentication failed": "it refuses the role or the password",
    "no password supplied": "it asks for a password, and the address holds none",
    "does not exist": "the role or the database doesn't exist",
    "permission denied for database": NOT_PREPARED,
    "timeout": "it doesn't answer",
}


class DatabaseError(Exception):
    """The database can't be used. The message says why and holds no part of the address."""


def parse_address(address: str) -> URL:
    try:
        # What can't be written in UTF-8 can't be sent to PostgreSQL either.
        address.encode()
        url = make_url(address)
    except ArgumentError, ValueError:
        message = "that is no address of a database"
        raise DatabaseError(message) from None
    if url.get_backend_name() != "postgresql":
        message = "the address has to begin with postgresql://"
        raise DatabaseError(message)
    return url.set(drivername="postgresql+psycopg")


def create(address: str) -> Engine:
    """Return an engine that hasn't connected yet."""
    return create_engine(
        parse_address(address),
        connect_args={"connect_timeout": CONNECT_TIMEOUT},
        # After an outage, the next request finds the database again.
        pool_pre_ping=True,
    )


@contextmanager
def explained() -> Generator[None]:
    """Turn an error of PostgreSQL into one that holds no part of the address."""
    try:
        yield
    except DBAPIError as error:
        raise DatabaseError(explain(error.orig)) from None


def explain(error: BaseException | None) -> str:
    match error:
        case psycopg.errors.InsufficientPrivilege():
            return "the role lacks a right that it needs"
        case psycopg.errors.LockNotAvailable():
            return "another program is writing to it, try again"
        case psycopg.Error(sqlstate=str(code)):
            return f"PostgreSQL reports the error {code}"
        case _:
            said = str(error)
            reasons = (reason for part, reason in REFUSALS.items() if part in said)
            return next(reasons, "it can't be reached")


def open_database(address: str) -> Engine:
    """Return an engine for a database that is prepared for this program and this role."""
    engine = create(address)
    try:
        with explained(), engine.connect() as connection:
            check(connection)
    except DatabaseError:
        engine.dispose()
        raise
    return engine


def check(connection: Connection) -> None:
    try:
        prepared = is_prepared(connection)
    except DBAPIError as error:
        if not isinstance(error.orig, psycopg.errors.InsufficientPrivilege):
            raise
        prepared = False
    if not prepared:
        raise DatabaseError(NOT_PREPARED)
    role = connection.scalar(text("SELECT current_user"))
    if may_change_tables(connection, str(role)):
        message = "the role could change the tables, and the server must not"
        raise DatabaseError(message)


@contextmanager
def transaction(engine: Engine) -> Generator[Connection]:
    """Write to the database: all of it or nothing, and one writer at a time."""
    with engine.begin() as connection:
        connection.execute(select(func.set_config("lock_timeout", LOCK_TIMEOUT, True)))
        connection.execute(select(func.pg_advisory_xact_lock(WRITE_LOCK)))
        yield connection
