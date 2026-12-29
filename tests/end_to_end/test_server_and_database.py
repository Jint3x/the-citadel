"""End-to-end tests of ``citadel database prepare`` and ``citadel serve``: one of each kind."""

import asyncio
import os
import re
import secrets
import signal
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from queue import SimpleQueue

import httpx2
import psycopg
import pytest
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from psycopg import sql

# The PostgreSQL that compose.yaml starts. Its superuser needs no password.
POSTGRES = "127.0.0.1:55432"
SUPERUSER = "postgresql://postgres@127.0.0.1:55432"

# Below the ports that Linux hands out by itself, so that no other connection takes one in
# the middle of a test, and above 8420, the default of the server.
FIXED_PORTS = range(10_000, 32_000)

LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


def wait_for(condition: Callable[[], bool], seconds: float) -> None:
    """Ask again and again, and fail if the condition doesn't come true in time."""
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, f"not within {seconds} seconds"
        time.sleep(0.02)


# The database


@dataclass(frozen=True, slots=True)
class Database:
    """A database for one test, with two roles of its own: ``-owner`` and ``-server``."""

    name: str
    password: str

    def address(self, role: str) -> str:
        user = f"{self.name}-{role}:{self.password}"
        return f"postgresql://{user}@{POSTGRES}/{self.name}"

    def content(self) -> dict[str, list[str]]:
        """Return the rows of every table."""
        with psycopg.connect(f"{SUPERUSER}/{self.name}") as connection:
            tables = connection.execute(
                "SELECT schemaname, tablename FROM pg_tables"
                " WHERE tableowner = %s ORDER BY 1, 2",
                [f"{self.name}-owner"],
            ).fetchall()
            query = sql.SQL("SELECT whole::text FROM {} AS whole ORDER BY 1")
            return {
                ".".join(table): [
                    row
                    for (row,) in connection.execute(
                        query.format(sql.Identifier(*table))
                    )
                ]
                for table in tables
            }


@pytest.fixture
def superuser() -> Iterator[psycopg.Connection]:
    with psycopg.connect(f"{SUPERUSER}/postgres", autocommit=True) as connection:
        yield connection


@pytest.fixture
def database(superuser: psycopg.Connection) -> Iterator[Database]:
    """An empty database, not prepared yet. Nothing of it stays behind."""
    database = Database(f"end-to-end-{secrets.token_hex(6)}", secrets.token_hex(16))
    name = sql.Identifier(database.name)
    owner, server = (
        sql.Identifier(f"{database.name}-{r}") for r in ("owner", "server")
    )
    try:
        for role in (owner, server):
            superuser.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    role, sql.Literal(database.password)
                )
            )
        superuser.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(name, owner))
        yield database
    finally:
        superuser.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name)
        )
        superuser.execute(sql.SQL("DROP ROLE IF EXISTS {}, {}").format(owner, server))


# The program


def environment(migration: str | None, server: str | None) -> dict[str, str]:
    """Return an environment that names these addresses and no other database.

    Settings of Python are left out too, because they could hide a mistake: with
    ``PYTHONUNBUFFERED``, for example, the address appears even if nobody flushes it.
    """
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("CITADEL_", "PG", "PYTHON"))
    }
    addresses = {"CITADEL_DATABASE_MIGRATION": migration, "CITADEL_DATABASE": server}
    return inherited | {name: value for name, value in addresses.items() if value}


def citadel(
    *arguments: str, migration: str | None = None, server: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a command to its end."""
    return subprocess.run(
        ["citadel", *arguments],
        cwd="/",
        env=environment(migration, server),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def prepare(database: Database) -> None:
    result = citadel(
        *("database", "prepare"),
        migration=database.address("owner"),
        server=database.address("server"),
    )
    assert result.returncode == 0, result.stderr


@dataclass(frozen=True, slots=True)
class Server:
    """A running ``citadel serve``."""

    process: subprocess.Popen[bytes]
    port: int
    files: tuple[Path, Path]

    def output(self) -> str:
        return "".join(file.read_text() for file in self.files)

    def stop(self, number: signal.Signals) -> None:
        """Send the signal, and check that the server stops cleanly."""
        # A terminal sends Ctrl-C to the whole group.
        send = os.killpg if number is signal.SIGINT else os.kill
        send(self.process.pid, number)
        assert self.process.wait(timeout=20) == 0, self.output()
        assert "Traceback" not in self.output()
        assert not accepts_connections("127.0.0.1", self.port)


@contextmanager
def serving(directory: Path, *arguments: str, server: str) -> Generator[Server]:
    """Start the server, wait for its address, and end it afterwards.

    Its output goes into files, because a full pipe would block it.
    """
    unique = secrets.token_hex(4)
    files = (directory / f"{unique}.output", directory / f"{unique}.errors")
    with files[0].open("wb") as stdout, files[1].open("wb") as stderr:
        process = subprocess.Popen(
            ["citadel", "serve", *arguments],
            cwd="/",
            env=environment(None, server),
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
        )
    try:
        wait_for(
            lambda: "\n" in files[0].read_text() or process.poll() is not None,
            seconds=20,
        )
        line = files[0].read_text().partition("\n")[0]
        found = re.fullmatch(r"listening on http://127\.0\.0\.1:(\d+)/mcp", line)
        assert found, (line, files[1].read_text())
        yield Server(process, int(found[1]), files)
    finally:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=20)


# The requests


def accepts_connections(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=5):
            return True
    except OSError:
        return False


def fixed_port() -> int:
    """Return a free port that can be given to a server, and to its successor."""
    while True:
        port = secrets.choice(FIXED_PORTS)
        with socket.socket() as attempt, suppress(OSError):
            attempt.bind(("127.0.0.1", port))
            return port


def assert_refused(response: httpx2.Response) -> None:
    challenge = response.headers.get("WWW-Authenticate", "")
    assert response.status_code == 401
    assert re.match(r"Bearer( |$)", challenge), challenge


def ask(port: int) -> httpx2.Response:
    """Ask for the list of tools, once."""
    with httpx2.Client(trust_env=False, timeout=20) as client:
        return client.post(f"http://127.0.0.1:{port}/mcp", json=LIST_TOOLS)


@contextmanager
def asking_all_the_time(port: int) -> Generator[None]:
    """Let 8 clients ask again and again until the server is gone. All must be refused."""
    responses: SimpleQueue[httpx2.Response] = SimpleQueue()
    failed = threading.Event()

    def ask_until_it_is_gone() -> None:
        with suppress(httpx2.TransportError):
            while not failed.is_set():
                responses.put(ask(port))

    with ThreadPoolExecutor(8) as pool:
        clients = [pool.submit(ask_until_it_is_gone) for _ in range(8)]
        try:
            for _ in range(100):
                assert_refused(responses.get(timeout=20))
            yield
            for client in clients:
                client.result(timeout=20)
        finally:
            # Otherwise the clients would go on for ever if the server isn't gone.
            failed.set()
    while not responses.empty():
        assert_refused(responses.get())


async def list_tools(port: int, headers: dict[str, str], statuses: list[int]) -> None:
    """Ask for the tools with the official MCP client, and note what the server answers."""

    async def note(response: httpx2.Response) -> None:
        statuses.append(response.status_code)

    http_client = httpx2.AsyncClient(
        headers=headers, event_hooks={"response": [note]}, trust_env=False
    )
    url = f"http://127.0.0.1:{port}/mcp"
    async with (
        http_client,
        Client(streamable_http_client(url, http_client=http_client)) as client,
    ):
        await client.list_tools()


# One test of each kind


def test_preparing_a_database_and_serving_it(
    database: Database, superuser: psycopg.Connection, tmp_path: Path
) -> None:
    """Happy path: from an empty database to a server that answers, until Ctrl-C.

    It answers with a refusal, because no key exists yet.
    """
    prepare(database)
    assert database.content()

    # Every test run on this machine uses the same PostgreSQL, so its lock keeps two of them
    # from using the default port at the same time.
    superuser.execute("SELECT pg_advisory_lock(8420)")
    with serving(tmp_path, server=database.address("server")) as running:
        assert running.port == 8420
        assert_refused(ask(8420))
        running.stop(signal.SIGINT)
        assert database.password not in running.output()


def test_serving_a_database_that_nobody_has_prepared(database: Database) -> None:
    """Wrong input: the server doesn't start, says why, and leaves the database empty."""
    result = citadel("serve", "--port", "0", server=database.address("server"))
    output = result.stdout + result.stderr
    assert result.returncode == 2, output
    assert result.stderr.strip(), "it doesn't say why"
    for unwanted in ("Traceback", "listening", "http://127.0.0.1", database.password):
        assert unwanted not in output
    assert database.content() == {}


def test_an_agent_with_an_invented_key(database: Database, tmp_path: Path) -> None:
    """Not allowed: it doesn't even learn the names of the tools, and nothing changes.

    Refusals aren't counted yet, because the record comes with a later feature.
    """
    prepare(database)
    before = database.content()
    key = {"Authorization": f"Bearer ctd_{secrets.token_urlsafe(32)}"}
    statuses: list[int] = []
    with (
        serving(tmp_path, "--port", "0", server=database.address("server")) as running,
        pytest.raises((MCPError, ExceptionGroup)),
    ):
        asyncio.run(list_tools(running.port, key, statuses))
    assert set(statuses) == {401}
    assert database.content() == before


def test_a_crash_in_the_middle_of_requests(database: Database, tmp_path: Path) -> None:
    """Failure and recovery: it starts again on the same data and port, and nothing is lost."""
    prepare(database)
    before = database.content()
    arguments = ("--port", str(fixed_port()))
    server = database.address("server")
    with (
        serving(tmp_path, *arguments, server=server) as crashing,
        asking_all_the_time(crashing.port),
    ):
        crashing.process.kill()
        crashing.process.wait(timeout=20)
    with serving(tmp_path, *arguments, server=server) as again:
        assert again.port == crashing.port
        assert_refused(ask(again.port))
        again.stop(signal.SIGTERM)
    after = database.content()
    assert after.keys() == before.keys()
    for table, rows in before.items():
        assert set(rows) <= set(after[table])


def test_stopping_while_many_ask_at_once(database: Database, tmp_path: Path) -> None:
    """Limits and simultaneous use: everybody is refused to the end, and it stops cleanly."""
    prepare(database)
    with (
        serving(tmp_path, "--port", "0", server=database.address("server")) as running,
        asking_all_the_time(running.port),
    ):
        running.stop(signal.SIGTERM)
