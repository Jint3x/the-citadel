"""The commands. Each reads its input, calls one module, and turns failures into messages.

Exit codes: 0 done, 2 wrong input or a database that can't be used, with the reason on stderr.
"""

import os
import signal
from collections.abc import Generator
from contextlib import contextmanager
from types import FrameType

import click

from citadel.database import DatabaseError, open_database, prepare_database

DATABASE = "CITADEL_DATABASE"
DATABASE_MIGRATION = "CITADEL_DATABASE_MIGRATION"


class Failure(click.ClickException):
    """Ends the command with a message."""

    exit_code = 2


def address_in(variable: str) -> str:
    """Return a database address. Arguments never hold one: other programs can see them."""
    if address := os.environ.get(variable):
        return address
    message = f"{variable} is not set. It has to hold the address of the database."
    raise Failure(message)


@click.group()
def main() -> None:
    """Run and manage the Citadel."""


@main.group()
def database() -> None:
    """Look after the database."""


@database.command()
def prepare() -> None:
    """Create or update the tables, and give the server's role its rights.

    CITADEL_DATABASE_MIGRATION names the database and the role that will own the tables,
    CITADEL_DATABASE the role of the server. Both roles have to exist already.
    """
    migration_address = address_in(DATABASE_MIGRATION)
    server_address = address_in(DATABASE)
    try:
        prepare_database(migration_address, server_address)
    except DatabaseError as error:
        message = f"can't prepare the database in {DATABASE_MIGRATION}: {error}"
        raise Failure(message) from None
    click.echo("the database is ready")


@main.command()
@click.option(
    "--port",
    type=click.IntRange(0, 65535),
    default=8420,
    show_default=True,
    help="Where to listen. 0 takes a free port.",
)
def serve(port: int) -> None:
    """Start the server on 127.0.0.1, until SIGTERM or Ctrl-C.

    CITADEL_DATABASE names the database, which has to be prepared.
    """
    # Not at the top, because the MCP library takes most of a second to load and every other
    # command would wait for it.
    from citadel import gateway

    with clean_stop():
        try:
            engine = open_database(address_in(DATABASE))
        except DatabaseError as error:
            message = f"can't use the database in {DATABASE}: {error}"
            raise Failure(message) from None
        try:
            listener = gateway.listen(port)
        except OSError as error:
            message = f"can't listen on port {port}: {error.strerror}"
            raise Failure(message) from None
        try:
            gateway.create_server().run(sockets=[listener])
        finally:
            engine.dispose()


@contextmanager
def clean_stop() -> Generator[None]:
    """End with exit code 0 on SIGTERM and Ctrl-C, because being told to stop is no failure.

    While uvicorn runs, it handles both itself, and raises the signal again afterwards.
    """

    def stop(_number: int, _frame: FrameType | None) -> None:
        raise SystemExit(0)

    signals = (signal.SIGTERM, signal.SIGINT)
    previous = {number: signal.signal(number, stop) for number in signals}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
