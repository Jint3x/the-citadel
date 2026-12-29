"""Component test of the greeting server."""

import threading
import urllib.request
from pathlib import Path

import pytest

from citadel.placeholder.web import serve


def test_a_greeting_file_is_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    Path("greetings").mkdir()
    Path("greetings/ada").write_text("Hello, Ada.\n")
    with serve(0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        address = f"http://127.0.0.1:{server.server_port}/ada"
        with urllib.request.urlopen(address, timeout=10) as response:
            assert response.read() == b"Hello, Ada.\n"
        server.shutdown()
