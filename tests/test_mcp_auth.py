"""T-MCP-AUTH: the MCP endpoint refuses unauthenticated requests and unsafe bind/token setups."""
import os

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from query.mcp_auth import (BearerAuthMiddleware, TokenConfigError, TokenInfo, check_bind, is_loopback, load_tokens,
                            validate_tokens_for_labels)

T1 = "a" * 32
T2 = "b" * 32


def _file(tmp_path, text, mode=0o600):
    p = tmp_path / "tokens.txt"
    p.write_text(text)
    os.chmod(p, mode)
    return p


def _app(tokens):
    async def who(request):
        return JSONResponse({"name": request.scope.get("mcp_token_name"), "roles": sorted(request.scope.get("mcp_roles") or [])})
    return TestClient(BearerAuthMiddleware(Starlette(routes=[Route("/mcp", who, methods=["GET", "POST"])]), tokens))


def test_requests_without_or_with_wrong_token_get_the_same_401():
    c = _app({T1: TokenInfo("openclaw")})
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": f"Basic {T1}"}, {"Authorization": "Bearer "},
                    {"Authorization": f"Bearer {T1}x"}):
        r = c.get("/mcp", headers=headers)
        assert r.status_code == 401 and r.json() == {"error": "unauthorized"} and r.headers["www-authenticate"] == "Bearer", headers
    assert c.post("/mcp", json={}).status_code == 401


def test_right_token_passes_and_its_name_reaches_the_app():
    c = _app({T1: TokenInfo("director-set", frozenset({"director", "hr"})), T2: TokenInfo("intern-set")})
    assert c.get("/mcp", headers={"Authorization": f"Bearer {T1}"}).json() == {"name": "director-set", "roles": ["director", "hr"]}
    assert c.get("/mcp", headers={"authorization": f"bearer {T2}"}).json() == {"name": "intern-set", "roles": []}


def test_token_file_formats(tmp_path):
    p = _file(tmp_path, f"# comment\n\n{T1}\nteam {T2}\n")
    assert load_tokens(p) == {T1: TokenInfo("default"), T2: TokenInfo("team")}


@pytest.mark.parametrize("text,why", [
    ("short\n", "shorter"), ("", "no tokens"), (f"{T1}\n{T1}\n", "duplicate"), (f"a b {T1}\n", "expected"), (f"x {T1} roles=\n", "bad roles"), (f"x {T1} roles=Bad\n", "bad roles")])
def test_bad_token_files_are_refused(tmp_path, text, why):
    with pytest.raises(TokenConfigError, match=why):
        load_tokens(_file(tmp_path, text))


def test_token_file_must_be_private_and_present(tmp_path):
    with pytest.raises(TokenConfigError, match="chmod 600"):
        load_tokens(_file(tmp_path, f"{T1}\n", mode=0o644))
    with pytest.raises(TokenConfigError, match="not found"):
        load_tokens(tmp_path / "missing.txt")


def test_non_loopback_bind_needs_tokens():
    for host in ("0.0.0.0", "192.0.2.10", "::"):
        with pytest.raises(TokenConfigError, match="without authentication"):
            check_bind(host, None)
        check_bind(host, {T1: TokenInfo("x")})
    for host in ("127.0.0.1", "::1", "localhost"):
        check_bind(host, None)
    assert not is_loopback("example.com")


def test_roles_in_the_token_file(tmp_path):
    p = _file(tmp_path, f"director {T1} roles=director,hr\n")
    assert load_tokens(p) == {T1: TokenInfo("director", frozenset({"director", "hr"}))}


def test_label_instances_need_roles_on_every_token_and_plain_ones_must_not_have_them():
    bare, with_roles = {T1: TokenInfo("a")}, {T1: TokenInfo("a", frozenset({"hr"}))}
    known = frozenset({"hr", "director"})
    validate_tokens_for_labels(with_roles, known, True)
    validate_tokens_for_labels(bare, None, False)
    for args, why in [((bare, known, True), "no roles"), ((None, known, True), "needs a token file"),
                      (({T1: TokenInfo("a", frozenset({"typo"}))}, known, True), "not in the acl"),
                      ((with_roles, None, False), "no acl_file")]:
        with pytest.raises(TokenConfigError, match=why):
            validate_tokens_for_labels(*args)
