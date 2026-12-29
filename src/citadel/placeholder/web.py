"""Serves the greeting files of a directory over HTTP."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

GREETINGS = Path("greetings")


class GreetingHandler(BaseHTTPRequestHandler):
    """Answers ``GET /<name>`` with the greeting file of that name."""

    def do_GET(self) -> None:
        file = GREETINGS / unquote(self.path[1:])
        if not file.is_file():
            self.send_error(404)
            return
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(port: int) -> ThreadingHTTPServer:
    """Return a server for everyone on the network."""
    return ThreadingHTTPServer(("0.0.0.0", port), GreetingHandler)
