"""Integration tests of the database and of the commands that open it, on the real PostgreSQL."""

import multiprocessing
import re
import secrets
import socket
import time
from collections.abc import Generator, Iterator
from concurrent.futures import ProcessPoolExecutor
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from urllib.parse import quote

import psycopg
import pytest
import sqlalchemy
from click.testing import CliRunner
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from citadel.cli.commands import main
from citadel.database import (
    DatabaseError,
    open_database,
    prepare_database,
    transaction,
)

# The PostgreSQL that compose.yaml starts. Its superuser needs no password.
HOST = "127.0.0.1"
PORT = "55432"
SUPERUSER = f"postgresql://postgres@{HOST}:{PORT}"


@dataclass(frozen=True, slots=True)
class Role:
    """A login role of PostgreSQL."""

    name: str
    password: str

    def address(self, database: str, port: str = PORT) -> str:
        """Return the address of ``database`` for this role, as the command wants it."""
        user = f"{quote(self.name, safe='')}:{quote(self.password, safe='')}"
        return f"postgresql://{user}@{HOST}:{port}/{quote(database, safe='')}"


@dataclass(frozen=True, slots=True)
class Database:
    """A database for one test, with the role that prepares it and the role of the server."""

    name: str
    migration: Role
    server: Role

    @property
    def migration_address(self) -> str:
        return self.migration.address(self.name)

    @property
    def server_address(self) -> str:
        return self.server.address(self.name)

    def prepare(self) -> None:
        prepare_database(self.migration_address, self.server_address)

    def open(self) -> AbstractContextManager[sqlalchemy.Engine]:
        """Open the database as the server does, and close it afterwards."""
        return opened(self.server_address)


@contextmanager
def opened(address: str) -> Generator[sqlalchemy.Engine]:
    engine = open_database(address)
    try:
        yield engine
    finally:
        engine.dispose()


@contextmanager
def superuser(database: str = "postgres") -> Generator[psycopg.Connection]:
    """Connect as the superuser. Every statement is committed on its own."""
    address = f"{SUPERUSER}/{quote(database, safe='')}"
    with psycopg.connect(address, autocommit=True) as connection:
        yield connection


@contextmanager
def created(database: Database) -> Generator[Database]:
    """Create ``database`` like the one in compose.yaml, and remove it again."""
    name = sql.Identifier(database.name)
    owner = sql.Identifier(database.migration.name)
    roles = (database.migration, database.server)
    with superuser() as connection:
        try:
            for role in roles:
                connection.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        sql.Identifier(role.name), role.password
                    )
                )
            connection.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(name, owner)
            )
            yield database
        finally:
            connection.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name)
            )
            for role in roles:
                connection.execute(
                    sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role.name))
                )


@pytest.fixture
def empty_database() -> Iterator[Database]:
    """A database of its own for the test, not prepared yet."""
    name = f"integration-{secrets.token_hex(6)}"
    migration = Role(f"{name}-migration", secrets.token_hex(16))
    server = Role(f"{name}-server", secrets.token_hex(16))
    with created(Database(name, migration, server)) as database:
        yield database


@pytest.fixture
def database(empty_database: Database) -> Database:
    """A prepared database of its own for the test."""
    empty_database.prepare()
    return empty_database


def everything_in(database: Database) -> set[tuple[str]]:
    """Describe the tables in ``database``, their columns, rights and rows.

    What PostgreSQL brings itself has a number below 16384. A table that was dropped and
    created again has another number than before.
    """
    with superuser(database.name) as connection:
        found = connection.execute(
            "SELECT (oid, relname, relowner, relacl)::text"
            " FROM pg_class WHERE oid >= 16384"
            " UNION ALL SELECT (attrelid, attname, atttypid, attnotnull, attacl)::text"
            " FROM pg_attribute WHERE attrelid >= 16384"
            " UNION ALL SELECT (nspname, nspowner, nspacl)::text FROM pg_namespace"
            " UNION ALL SELECT (datname, datdba, datacl)::text FROM pg_database"
            " WHERE datname = current_database()"
            " UNION ALL SELECT table_to_xml(oid, true, false, '')::text"
            " FROM pg_class WHERE oid >= 16384 AND relkind = 'r'"
        )
        return set(found)


def failure(*arguments: str, migration: str | None, server: str | None) -> str:
    """Run a command of ``citadel`` that has to give up properly, and return what it says."""
    addresses = {"CITADEL_DATABASE_MIGRATION": migration, "CITADEL_DATABASE": server}
    result = CliRunner().invoke(main, arguments, env=addresses)
    assert result.exit_code == 2, (result.output, result.exception)
    assert result.stderr.strip(), "it doesn't say why"
    assert "listening" not in result.output
    return result.output


# Preparing the database


def test_preparing_again_changes_nothing(database: Database) -> None:
    before = everything_in(database)
    database.prepare()
    assert everything_in(database) == before


def test_preparing_several_times_at_once(empty_database: Database) -> None:
    """Each run either creates the tables or finds them, so all of them succeed.

    A lock lets everybody read which tables exist and nobody create one, until all of them
    have come that far. Without it, they would hardly ever get in each other's way.
    """
    addresses = (empty_database.migration_address, empty_database.server_address)
    spawn = multiprocessing.get_context("spawn")
    with (
        ProcessPoolExecutor(3, mp_context=spawn) as pool,
        superuser(empty_database.name) as blocker,
        superuser() as observer,
    ):
        with blocker.transaction():
            blocker.execute(
                "LOCK TABLE pg_catalog.pg_class IN SHARE ROW EXCLUSIVE MODE"
            )
            runs = [pool.submit(prepare_database, *addresses) for _ in range(3)]
            deadline = time.monotonic() + 20
            waiting = 0
            while waiting < 3 and time.monotonic() < deadline:
                time.sleep(0.02)
                waiting = observer.execute(
                    "SELECT FROM pg_stat_activity"
                    " WHERE datname = %s AND wait_event_type = 'Lock'",
                    [empty_database.name],
                ).rowcount
        for running in runs:
            running.result(timeout=30)
    with empty_database.open():
        pass


def test_a_preparation_that_fails_half_way(empty_database: Database) -> None:
    """The disk is full after the tables were created. Nothing of them is left."""
    with superuser(empty_database.name) as connection:
        connection.execute(
            "CREATE FUNCTION public.fill() RETURNS event_trigger LANGUAGE plpgsql"
            " SECURITY DEFINER AS $$ BEGIN"
            " IF EXISTS (SELECT FROM pg_class WHERE oid >= 16384 AND relkind = 'r')"
            " THEN RAISE EXCEPTION 'no space left on device'"
            " USING ERRCODE = 'disk_full'; END IF; END $$"
        )
        connection.execute(
            "CREATE EVENT TRIGGER full_disk ON ddl_command_end WHEN TAG IN ('GRANT')"
            " EXECUTE FUNCTION public.fill()"
        )
        before = everything_in(empty_database)
        with pytest.raises(DatabaseError):
            empty_database.prepare()
        assert everything_in(empty_database) == before
        connection.execute("DROP EVENT TRIGGER full_disk")
    empty_database.prepare()
    with empty_database.open():
        pass


def test_names_and_passwords_with_special_characters() -> None:
    """They break a program that puts them into SQL, or an address into a settings file."""
    unique = secrets.token_hex(4)
    special = Database(
        name=f'Citadel "of" %s-{unique}',
        migration=Role(f"O'Migration %(x)s :y {unique}", f"p@ss:w/rd%41 ?#&{unique}"),
        server=Role(f'Server "of" %d; {unique}', f"%25+'\"\\ [::1]{unique}"),
    )
    with created(special) as database:
        database.prepare()
        with database.open() as engine, engine.connect() as connection:
            found = connection.execute(text("SELECT current_database(), current_user"))
            assert found.one() == (database.name, database.server.name)


# What the role of the server may do


def test_the_server_can_neither_create_nor_change_nor_drop_tables(
    database: Database,
) -> None:
    """If somebody allows it, the server doesn't start until the database is prepared again."""
    with superuser(database.name) as connection:
        connection.execute("GRANT CREATE ON SCHEMA public TO PUBLIC")
    with pytest.raises(DatabaseError):
        open_database(database.server_address)
    database.prepare()
    with database.open() as engine, engine.connect() as connection:
        # The owner of a table, who alone can drop it, has all rights on it. PostgreSQL gives
        # everybody the right to create temporary tables, unless it is taken away.
        rights = connection.execute(
            text(
                "SELECT has_schema_privilege('public', 'CREATE') AS tables,"
                " has_database_privilege(current_database(), 'TEMPORARY') AS temporary,"
                " has_database_privilege(current_database(), 'CREATE') AS schemas,"
                " bool_or(has_table_privilege(oid, 'TRUNCATE, TRIGGER')) AS changes"
                " FROM pg_class WHERE oid >= 16384 AND relkind = 'r'"
            )
        )
        assert rights.one() == (False, False, False, False)


def test_a_server_that_could_become_superuser(empty_database: Database) -> None:
    """Preparing can't repair that, so it changes nothing and says so.

    The role has no additional right until it switches to the other one.
    """
    server = sql.Identifier(empty_database.server.name)
    grant = sql.SQL("GRANT postgres TO {} WITH INHERIT FALSE").format(server)
    with superuser() as connection:
        connection.execute(grant)
        before = everything_in(empty_database)
        with pytest.raises(DatabaseError):
            empty_database.prepare()
        assert everything_in(empty_database) == before

        connection.execute(sql.SQL("REVOKE postgres FROM {}").format(server))
        empty_database.prepare()
        connection.execute(grant)
        with pytest.raises(DatabaseError):
            open_database(empty_database.server_address)


def test_a_server_that_owns_a_table(database: Database) -> None:
    """It could drop the table. That happens when both addresses name the same role."""
    with superuser(database.name) as connection:
        connection.execute(
            sql.SQL("ALTER TABLE alembic_version OWNER TO {}").format(
                sql.Identifier(database.server.name)
            )
        )
    with pytest.raises(DatabaseError):
        open_database(database.server_address)
    with pytest.raises(DatabaseError):
        database.prepare()


# Commands that have to give up


def test_a_wrong_password(empty_database: Database) -> None:
    """PostgreSQL's own message would tell the host, the port and the name of the role."""
    role = Role(empty_database.migration.name, secrets.token_hex(16))
    said = failure(
        *("database", "prepare"),
        migration=role.address(empty_database.name),
        server=empty_database.server_address,
    )
    parts = (role.name, role.password, empty_database.name, HOST, PORT)
    assert [part for part in parts if part in said] == []


def test_a_database_that_never_answers() -> None:
    """The command gives up by itself, so that its user learns the reason."""
    with socket.create_server((HOST, 0)) as silent:
        port = str(silent.getsockname()[1])
        address = Role("citadel", secrets.token_hex(16)).address("citadel", port)
        failure("serve", "--port", "0", migration=None, server=address)


def test_a_password_that_is_not_encoded(database: Database) -> None:
    """It holds an ``@`` and a colon, so a part of it stands where the port should be."""
    parts = [secrets.token_hex(8) for _ in range(3)]
    password = "{}@{}:{}".format(*parts)
    address = f"postgresql://citadel:{password}@{HOST}:{PORT}/{database.name}"
    said = failure("serve", "--port", "0", migration=None, server=address)
    assert [part for part in parts if part in said] == []


def test_the_server_without_an_address(database: Database) -> None:
    """The command names the variable, and never uses the address of the other role instead."""
    address = database.migration_address
    said = failure("serve", "--port", "0", migration=address, server=None)
    assert re.search(r"\bCITADEL_DATABASE\b", said), said


def test_a_port_in_use(database: Database) -> None:
    with socket.create_server((HOST, 0)) as listener:
        port = str(listener.getsockname()[1])
        failure("serve", "--port", port, migration=None, server=database.server_address)


def test_a_database_of_another_version(database: Database) -> None:
    """Alembic keeps the version of the tables in this one."""
    with superuser(database.name) as connection:
        connection.execute("UPDATE alembic_version SET version_num = 'later'")
    with pytest.raises(DatabaseError):
        open_database(database.server_address)


# Writing


@pytest.fixture
def numbers(database: Database) -> Iterator[sqlalchemy.Engine]:
    """An opened database with a table of numbers that the server may read and extend."""
    with superuser(database.name) as connection:
        connection.execute("CREATE TABLE numbers (number int)")
        connection.execute(
            sql.SQL("GRANT SELECT, INSERT ON numbers TO {}").format(
                sql.Identifier(database.server.name)
            )
        )
    with database.open() as engine:
        yield engine


def add_next_number(connection: sqlalchemy.Connection) -> None:
    connection.execute(
        text("INSERT INTO numbers SELECT coalesce(max(number), 0) + 1 FROM numbers")
    )


def read_numbers(engine: sqlalchemy.Engine) -> list[int]:
    with engine.connect() as connection:
        found = connection.execute(text("SELECT number FROM numbers ORDER BY 1"))
        return list(found.scalars())


def test_a_transaction_that_fails_leaves_nothing(numbers: sqlalchemy.Engine) -> None:
    with pytest.raises(ZeroDivisionError), transaction(numbers) as connection:
        add_next_number(connection)
        raise ZeroDivisionError
    assert read_numbers(numbers) == []


def test_one_writer_at_a_time(database: Database, numbers: sqlalchemy.Engine) -> None:
    """Another program has to wait. After 5 seconds it gives up, and it can try again."""
    with database.open() as other:
        with transaction(numbers) as connection:
            add_next_number(connection)
            start = time.monotonic()
            with pytest.raises(DBAPIError) as error, transaction(other) as second:
                add_next_number(second)
            assert isinstance(error.value.orig, psycopg.errors.LockNotAvailable)
            assert 4 < time.monotonic() - start < 10
        with transaction(other) as connection:
            add_next_number(connection)
    assert read_numbers(numbers) == [1, 2]


def test_writing_after_an_outage(
    database: Database, numbers: sqlalchemy.Engine
) -> None:
    """The first attempt works, although PostgreSQL has closed the old connection."""
    with transaction(numbers) as connection:
        add_next_number(connection)
    with superuser() as administrator:
        administrator.execute(
            "SELECT pg_terminate_backend(pid, 10000) FROM pg_stat_activity"
            " WHERE datname = %s",
            [database.name],
        )
    with transaction(numbers) as connection:
        add_next_number(connection)
    assert read_numbers(numbers) == [1, 2]
