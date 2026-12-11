"""Bearer-token authentication for the MCP server (team_rag, phase 1).

The MCP endpoint used to listen on the LAN with no authentication. Now:
  * a non-loopback bind address is refused unless at least one token is configured;
  * every HTTP request needs ``Authorization: Bearer <token>``; anything else gets 401
    before the MCP layer sees it (same answer for "no token" and "wrong token");
  * the token file holds one token per line: ``<token>``, ``<name> <token>`` or
    ``<name> <token> roles=a,b``. The roles of the matching token are put in the ASGI scope as
    ``mcp_roles`` (and its name as ``mcp_token_name``) after the token is verified; the tool reads
    them from there. A client cannot set scope entries, and the model never sees the token or the roles.
  * on an instance with access labels every token must carry roles (one token per role set); without
    labels, roles are refused so nobody believes they are enforced.
"""
from __future__ import annotations

import dataclasses
import hmac
import ipaddress
import json
from pathlib import Path

from common.acl import ROLE_RE

MIN_TOKEN_LENGTH = 24


@dataclasses.dataclass(frozen=True)
class TokenInfo:
    name: str
    roles: frozenset[str] | None = None      # None: the token carries no roles (single-user instance)


class TokenConfigError(ValueError):
    pass


def load_tokens(path: str | Path) -> dict[str, TokenInfo]:
    """Return ``{token: TokenInfo}``. Refuses a missing, group/world-accessible, weak or duplicate token file."""
    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise TokenConfigError(f"token file not found: {p}") from None
    if st.st_mode & 0o077:
        raise TokenConfigError(f"token file {p} must not be accessible by group or others (chmod 600)")
    tokens: dict[str, TokenInfo] = {}
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        roles = None
        if parts and parts[-1].startswith("roles="):
            names = [r for r in parts.pop().removeprefix("roles=").split(",") if r]
            bad = [r for r in names if not ROLE_RE.match(r)]
            if not names or bad:
                raise TokenConfigError(f"{p}:{n}: bad roles list (lower case letters, digits and '-', comma separated)")
            roles = frozenset(names)
        if not 1 <= len(parts) <= 2:
            raise TokenConfigError(f"{p}:{n}: expected '<token>', '<name> <token>' or '<name> <token> roles=a,b'")
        name, token = (parts[0], parts[1]) if len(parts) == 2 else ("default", parts[0])
        if len(token) < MIN_TOKEN_LENGTH:
            raise TokenConfigError(f"{p}:{n}: token shorter than {MIN_TOKEN_LENGTH} characters")
        if token in tokens:
            raise TokenConfigError(f"{p}:{n}: duplicate token")
        tokens[token] = TokenInfo(name, roles)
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


def check_bind(host: str, tokens: dict[str, TokenInfo] | None) -> None:
    """Fail closed: anything but loopback needs authentication."""
    if not tokens and not is_loopback(host):
        raise TokenConfigError(
            f"refusing to listen on {host} without authentication: set mcp_token_file "
            "(see config/query_config.yaml) or bind mcp_host to 127.0.0.1")


class BearerAuthMiddleware:
    def __init__(self, app, tokens: dict[str, TokenInfo]):
        self.app = app
        self.tokens = tokens

    def _match(self, presented: str) -> TokenInfo | None:
        found = None
        for token, info in self.tokens.items():          # no early exit: constant work per request
            if hmac.compare_digest(token.encode(), presented.encode()):
                found = info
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
        info = self._match(presented) if presented else None
        if info is None:
            body = json.dumps({"error": "unauthorized"}).encode()
            await send({"type": "http.response.start", "status": 401, "headers": [
                (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                (b"www-authenticate", b"Bearer"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})
            return
        scope["mcp_token_name"] = info.name
        scope["mcp_roles"] = info.roles
        await self.app(scope, receive, send)




def validate_tokens_for_labels(tokens: dict[str, TokenInfo] | None, acl_known_roles: frozenset[str] | None, has_acl: bool) -> None:
    """Instances with access labels need roles on every token; instances without must not pretend to."""
    for info in (tokens or {}).values():
        if has_acl:
            if not info.roles:
                raise TokenConfigError(f"token '{info.name}' has no roles, but this instance has access labels (acl_file)")
            if acl_known_roles is not None and not info.roles <= acl_known_roles:
                raise TokenConfigError(f"token '{info.name}': roles {sorted(info.roles - acl_known_roles)} are not in the acl's role list")
        elif info.roles:
            raise TokenConfigError(f"token '{info.name}' has roles, but this instance has no acl_file: they would not be enforced")
    if has_acl and not tokens:
        raise TokenConfigError("an instance with access labels needs a token file (one token per role set)")
