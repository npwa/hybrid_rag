"""Bearer-token authentication for the MCP server (team_rag, phase 1).

The MCP endpoint used to listen on the LAN with no authentication. Now:
  * a non-loopback bind address is refused unless at least one token is configured;
  * every HTTP request needs ``Authorization: Bearer <token>``; anything else gets 401
    before the MCP layer sees it (same answer for "no token" and "wrong token");
  * the token file holds one token per line, optionally ``<name> <token>``; the name of
    the matching token is put in the ASGI scope as ``mcp_token_name`` so a later phase
    can map a token (one per role set) to roles. The model never sees the token.
"""
from __future__ import annotations

import hmac
import ipaddress
import json
from pathlib import Path

MIN_TOKEN_LENGTH = 24


class TokenConfigError(ValueError):
    pass


def load_tokens(path: str | Path) -> dict[str, str]:
    """Return ``{token: name}``. Refuses a missing, group/world-accessible, weak or duplicate token file."""
    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise TokenConfigError(f"token file not found: {p}") from None
    if st.st_mode & 0o077:
        raise TokenConfigError(f"token file {p} must not be accessible by group or others (chmod 600)")
    tokens: dict[str, str] = {}
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) > 2:
            raise TokenConfigError(f"{p}:{n}: expected '<token>' or '<name> <token>'")
        name, token = (parts[0], parts[1]) if len(parts) == 2 else ("default", parts[0])
        if len(token) < MIN_TOKEN_LENGTH:
            raise TokenConfigError(f"{p}:{n}: token shorter than {MIN_TOKEN_LENGTH} characters")
        if token in tokens:
            raise TokenConfigError(f"{p}:{n}: duplicate token")
        tokens[token] = name
    if not tokens:
        raise TokenConfigError(f"token file {p} contains no tokens")
    return tokens


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_bind(host: str, tokens: dict[str, str] | None) -> None:
    """Fail closed: anything but loopback needs authentication."""
    if not tokens and not is_loopback(host):
        raise TokenConfigError(
            f"refusing to listen on {host} without authentication: set mcp_token_file "
            "(see config/query_config.yaml) or bind mcp_host to 127.0.0.1")


class BearerAuthMiddleware:
    def __init__(self, app, tokens: dict[str, str]):
        self.app = app
        self.tokens = tokens

    def _match(self, presented: str) -> str | None:
        found = None
        for token, name in self.tokens.items():          # no early exit: constant work per request
            if hmac.compare_digest(token.encode(), presented.encode()):
                found = name
        return found

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":                       # lifespan (and websockets, unused) pass through
            return await self.app(scope, receive, send)
        presented = ""
        for key, value in scope["headers"]:
            if key == b"authorization":
                scheme, _, rest = value.decode("latin-1").partition(" ")
                if scheme.lower() == "bearer":
                    presented = rest.strip()
                break
        name = self._match(presented) if presented else None
        if name is None:
            body = json.dumps({"error": "unauthorized"}).encode()
            await send({"type": "http.response.start", "status": 401, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                (b"www-authenticate", b"Bearer"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})
            return
        scope["mcp_token_name"] = name
        await self.app(scope, receive, send)


