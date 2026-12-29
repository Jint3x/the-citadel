"""Integration tests of the gateway: the real server in a thread, asked over HTTP."""

import http.client
import json
import re
import secrets
import select
import socket
import time
from collections.abc import Generator, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager, suppress

import pytest
import uvicorn
from mcp.server.auth.provider import AccessToken

from citadel.gateway import create_server, listen
from citadel.gateway.app import create_app


@contextmanager
def answering(server: uvicorn.Server) -> Generator[int]:
    """Run a server in a thread and yield its port. In the end it has to stop when told to."""
    listener = listen(0)
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(server.run, sockets=[listener])
        try:
            yield listener.getsockname()[1]
        finally:
            server.should_exit = True
            try:
                running.result(timeout=20)
            finally:
                # Otherwise a server that doesn't stop would hold up the whole test run.
                server.force_exit = True


@pytest.fixture
def port() -> Iterator[int]:
    """The port of a server that knows no key."""
    with answering(create_server()) as port:
        yield port


def ask(
    port: int,
    method: str,
    path: str,
    headers: Mapping[str, str | bytes],
    body: bytes | None = None,
) -> tuple[http.client.HTTPResponse, bytes]:
    """Send one request, and return the answer and its body."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    with closing(connection):
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response, response.read()


def assert_refused(response: http.client.HTTPResponse) -> None:
    challenge = response.headers.get("WWW-Authenticate", "")
    assert response.status == 401
    assert re.match(r"Bearer( |$)", challenge), challenge


# Without a key


def test_a_request_to_another_path_is_refused_as_well(port: int) -> None:
    """A browser asks like this whether a web page may read where to get a key.

    Neither the router nor the rules for other web pages may answer before the key is checked.
    """
    headers = {
        "Origin": "https://citadel.example",
        "Access-Control-Request-Method": "GET",
    }
    path = "/.well-known/oauth-protected-resource/mcp"
    response, _ = ask(port, "OPTIONS", path, headers)
    assert_refused(response)


def test_the_refusal_does_not_depend_on_what_is_sent(port: int) -> None:
    """The key isn't even ASCII, and the body is far too large and never comes.

    Waiting for the body would let strangers occupy the server.
    """
    headers = {
        "Authorization": "Bearer ctd_schlüssel".encode(),
        "Content-Length": str(10**15),
    }
    response, _ = ask(port, "POST", "/mcp", headers)
    assert_refused(response)


def test_the_server_can_be_reached_on_127_0_0_1_only(port: int) -> None:
    def is_reachable(host: str) -> bool:
        with suppress(OSError), socket.create_connection((host, port), timeout=5):
            return True
        return False

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        # Sends nothing. It only tells which address this machine would use.
        with suppress(OSError):
            probe.connect(("192.0.2.1", 9))
        outward = probe.getsockname()[0]
    hosts = {"127.0.0.1", "127.0.0.2", "::1", outward} - {"0.0.0.0"}
    assert {host for host in hosts if is_reachable(host)} == {"127.0.0.1"}


def test_the_server_stops_although_an_answer_cannot_be_delivered() -> None:
    """A client asks and asks and never reads. The server waits for it at most 5 seconds."""
    requests = b"GET /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n" * 1000
    with socket.socket() as deaf:
        # The smallest possible window, so that the answers get stuck soon.
        deaf.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1)
        with answering(create_server()) as port:
            deaf.connect(("127.0.0.1", port))
            deaf.setblocking(False)
            sent = 0
            # The server stops reading when it can't get rid of its answers.
            while select.select([], [deaf], [], 1)[1]:
                sent += deaf.send(requests[sent % len(requests) :])
            start = time.monotonic()
        assert time.monotonic() - start < 10


# With a key that is known


class OneKey:
    """Knows a single key. It stands where the register of agents will stand."""

    def __init__(self) -> None:
        self.key = f"ctd_{secrets.token_urlsafe(32)}"

    async def verify_token(self, token: str) -> AccessToken | None:
        if token != self.key:
            return None
        return AccessToken(token=token, client_id="agent", scopes=[])


@pytest.fixture
def keys() -> OneKey:
    return OneKey()


@pytest.fixture
def open_port(keys: OneKey) -> Iterator[int]:
    """The port of a server that lets in whoever has the key."""
    config = uvicorn.Config(create_app(keys), lifespan="on", log_level="warning")
    with answering(uvicorn.Server(config)) as port:
        yield port


def initialize(
    port: int, key: str, headers: Mapping[str, str]
) -> tuple[http.client.HTTPResponse, bool]:
    """Send the first message of an MCP client. Return whether the MCP server answered it."""
    params = {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    }
    call = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params}
    usual = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    body = json.dumps(call).encode()
    response, answer = ask(port, "POST", "/mcp", {**usual, **headers}, body)
    return response, response.status == 200 and b'"protocolVersion"' in answer


def test_a_key_counts_only_as_long_as_it_is_known(open_port: int, keys: OneKey) -> None:
    """It is checked at every request, also in a session that was opened with it."""
    key = keys.key
    response, let_in = initialize(open_port, key, {})
    assert let_in
    session = {"Mcp-Session-Id": response.headers.get("Mcp-Session-Id", "")}
    keys.key = "another one"
    response, _ = initialize(open_port, key, session)
    assert_refused(response)


def test_a_foreign_host_is_refused_even_with_a_key(
    open_port: int, keys: OneKey
) -> None:
    """Otherwise a web page could reach the server through a name of its own."""
    foreign = {"Host": f"citadel.example:{open_port}"}
    response, let_in = initialize(open_port, keys.key, foreign)
    assert not let_in
    assert 400 <= response.status < 500
