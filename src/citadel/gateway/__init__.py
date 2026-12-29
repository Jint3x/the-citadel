"""The MCP server and its tools: the only entrance to the Citadel."""

from citadel.gateway.server import create_server, listen

__all__ = ["create_server", "listen"]
