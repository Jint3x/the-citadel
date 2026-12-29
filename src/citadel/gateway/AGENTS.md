# The gateway

Every request passes through here before any other module sees it.

- **The key comes first, the path later.** `app.py` puts Starlette's `AuthenticationMiddleware` and the SDK's `RequireAuthMiddleware` around the whole MCP app. The SDK would do it itself with `MCPServer(token_verifier=…)`, but only for the path `/mcp`, so other paths would answer 404 to strangers. It also demands OAuth settings with the address of an issuer, which the Citadel doesn't have.
- **`lifespan` goes around the check.** It isn't a request but the start and stop of the app, and the check would refuse it. Then the MCP library would never start. Everything else, whatever its type, goes through the check.
- **No key exists yet**, so `NoKeys` refuses all of them. The module `identity` will bring the verifier that replaces it.
- **The `Host` header** is checked by the SDK behind the key, which accepts only this machine with a port and answers 421 otherwise. It protects a server on 127.0.0.1 from web pages that reach it through a foreign name.
- **uvicorn's own log of requests stays off.** Paths can contain a key by mistake.
- **The address is printed in `Server.startup`,** after uvicorn has started to listen and to handle signals. So whoever reads the line can connect at once, and a signal right after it already stops the server in an orderly way.
- **Stopping:** uvicorn raises the signal again after it has shut down. `cli` turns it into exit code 0.
