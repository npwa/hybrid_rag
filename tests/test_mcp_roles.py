"""T-MCP-ROLES: the role set that reaches the query comes from the verified token, never from the model."""
import json

import pytest
import yaml
from pathlib import Path
from starlette.testclient import TestClient

import query.mcp_server as mcp_server
from query.config import QueryConfig
from query.engine import QueryResult
from query.mcp_auth import BearerAuthMiddleware, TokenInfo

ROOT = Path(__file__).resolve().parent.parent
TD, TI = "d" * 32, "i" * 32
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("INSTANCE_DIR", raising=False); monkeypatch.delenv("ACL_FILE", raising=False)
    (tmp_path / "acl.yaml").write_text("rules: []\n")
    q = yaml.safe_load((ROOT / "config" / "query_config.yaml").read_text())
    q.update(working_dir=str(tmp_path), acl_file="acl.yaml", mcp_host="127.0.0.1")
    q.pop("mcp_token_file", None)
    (tmp_path / "q.yaml").write_text(yaml.safe_dump(q))
    config = QueryConfig.load(tmp_path / "q.yaml")
    calls = []
    monkeypatch.setattr(mcp_server, "answer_query",
                        lambda query, config, caller="x", roles=None: calls.append((query, roles)) or QueryResult(answer="ok"))
    app = mcp_server.create_mcp_server(config).streamable_http_app(host="127.0.0.1")
    tokens = {TD: TokenInfo("director-set", frozenset({"director", "hr"})), TI: TokenInfo("intern-set", frozenset({"intern"}))}
    with TestClient(BearerAuthMiddleware(app, tokens), base_url="http://127.0.0.1:8200") as c:
        c.calls = calls
        yield c


def rpc(c, token, method, params=None, id_=1, session=None):
    h = {**HEADERS, "Authorization": f"Bearer {token}"}
    if session:
        h["mcp-session-id"] = session
    r = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}})
    body = next((json.loads(l[5:]) for l in r.text.splitlines() if l.startswith("data:")), None)
    return r, body


def open_session(c, token):
    r, _ = rpc(c, token, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
    sid = r.headers.get("mcp-session-id")
    c.post("/mcp", headers={**HEADERS, "Authorization": f"Bearer {token}", **({"mcp-session-id": sid} if sid else {})},
           json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    return sid


def call(c, token, args, sid=None):
    return rpc(c, token, "tools/call", {"name": "ask_documents", "arguments": args}, id_=2, session=sid)[1]


def test_each_token_gets_its_own_roles(client):
    sd, si = open_session(client, TD), open_session(client, TI)
    call(client, TD, {"query": "salary"}, sd)
    call(client, TI, {"query": "salary"}, si)
    assert client.calls == [("salary", frozenset({"director", "hr"})), ("salary", frozenset({"intern"}))]


def test_a_session_opened_with_one_token_does_not_lend_its_roles_to_another(client):
    sd = open_session(client, TD)
    call(client, TI, {"query": "x"}, sd)                 # intern's token on the director's session id
    assert client.calls and all(roles == frozenset({"intern"}) for _, roles in client.calls)


def test_the_model_cannot_pass_roles_as_an_argument(client):
    sid = open_session(client, TI)
    body = call(client, TI, {"query": "x", "roles": ["director"]}, sid)
    assert all(roles == frozenset({"intern"}) for _, roles in client.calls)       # extra argument is ignored or rejected, never used
    schema = rpc(client, TI, "tools/list", session=sid)[1]["result"]["tools"][0]["inputSchema"]
    assert set(schema["properties"]) == {"query"}                                 # the model sees no role or context parameter


def test_no_token_never_reaches_the_tool(client):
    r = client.post("/mcp", headers=HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401 and not client.calls


def test_the_tool_text_names_the_configured_collection(tmp_path):
    q = yaml.safe_load((ROOT / "config" / "query_config.yaml").read_text())
    q.update(working_dir=str(tmp_path), mcp_collection="the team's shared collection")
    q.pop("mcp_token_file", None)
    (tmp_path / "q.yaml").write_text(yaml.safe_dump(q))
    server = mcp_server.create_mcp_server(QueryConfig.load(tmp_path / "q.yaml"))
    assert "the team's shared collection" in server.instructions
    desc = next(t.description for t in __import__("asyncio").run(server.list_tools()) if t.name == "ask_documents")
    assert "the team's shared collection" in desc and "personal" not in desc.split("This is the ONLY")[0]
