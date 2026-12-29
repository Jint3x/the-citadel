"""What happens to a request before any part of the Citadel sees it."""

from mcp.server import MCPServer
from mcp.server.auth.middleware.bearer_auth import (
    BearerAuthBackend,
    RequireAuthMiddleware,
)
from mcp.server.auth.provider import AccessToken, TokenVerifier
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send


class NoKeys(TokenVerifier):
    """Knows no key, because nobody can make one yet."""

    async def verify_token(self, token: str) -> AccessToken | None:
        return None


def create_app(verifier: TokenVerifier) -> ASGIApp:
    """Put the check of the key around the MCP server, whatever the path or method."""
    # Without log_level=None, the library would set up the logging of the whole program.
    server = MCPServer("citadel", log_level=None)
    library = server.streamable_http_app(stateless_http=True, json_response=True)
    guarded = AuthenticationMiddleware(
        RequireAuthMiddleware(library, required_scopes=[]),
        backend=BearerAuthBackend(verifier),
    )

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        # Starting and stopping is no request, and the check of the key would refuse it.
        entrance = library if scope["type"] == "lifespan" else guarded
        await entrance(scope, receive, send)

    return app
