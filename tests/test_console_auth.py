"""Console login: no page without a session, lockout, operator-only routes, cookie flags, audit log."""
import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from common.users import hash_password, write_users
from console.api import create_app

PW = "correct horse battery"


@pytest.fixture()
def secured(demo_config, tmp_path):
    users = tmp_path / "users.yaml"
    h = hash_password(PW)
    write_users(users, [{"name": "boss", "roles": ["director"], "password_hash": h},
                        {"name": "ita", "roles": ["it"], "password_hash": h},
                        {"name": "hanna", "roles": ["hr"], "password_hash": h},
                        {"name": "gone", "roles": ["director"], "password_hash": h, "disabled": True}])
    logs = tmp_path / "logs"
    cfg = dataclasses.replace(demo_config, users_file=users, logs_dir=logs)
    c = TestClient(create_app(cfg), raise_server_exceptions=False, base_url="http://localhost")
    c.cfg = cfg
    return c


def login(c, name, pw=PW):
    return c.post("/api/v1/auth/login", json={"username": name, "password": pw})


def test_no_api_route_works_without_a_session(secured):
    for path in ("/api/v1/health", "/api/v1/index/summary", "/api/v1/queries/stats", "/api/v1/runbooks", "/api/v1/auth/me"):
        r = secured.get(path)
        assert r.status_code == 401 and r.json()["error"] == "unauthenticated", path
    assert secured.post("/api/v1/explore", json={"query": "x"}).status_code == 401
    assert secured.get("/openapi.json").status_code == 404 and secured.get("/docs").status_code == 404


def test_director_and_it_get_the_operator_pages_and_others_get_403(secured):
    assert login(secured, "boss").status_code == 200
    assert secured.get("/api/v1/health").status_code == 200
    assert secured.get("/api/v1/auth/me").json() == {"user": "boss", "roles": ["director"], "operator": True}
    secured.cookies.clear()
    assert login(secured, "ita").status_code == 200 and secured.get("/api/v1/index/summary").status_code == 200
    secured.cookies.clear()
    assert login(secured, "hanna").status_code == 200
    for path in ("/api/v1/health", "/api/v1/index/summary", "/api/v1/queries/stats", "/api/v1/index/failures", "/api/v1/gold"):
        r = secured.get(path)
        assert r.status_code == 403 and r.json()["error"] == "forbidden", path
    assert secured.post("/api/v1/explore", json={"query": "x"}).status_code == 403
    me = secured.get("/api/v1/auth/me").json()
    assert me["operator"] is False and me["roles"] == ["hr"]


def test_wrong_password_unknown_user_and_disabled_user_get_the_same_answer(secured):
    replies = [login(secured, n, p) for n, p in (("boss", "wrong wrong wrong"), ("nobody", PW), ("gone", PW))]
    assert {r.status_code for r in replies} == {401}
    assert {json.dumps(r.json(), sort_keys=True) for r in replies} == {json.dumps({"error": "bad_credentials", "detail": "wrong user name or password"}, sort_keys=True)}


def test_lockout_after_five_failures_even_with_the_right_password(secured):
    for _ in range(5):
        assert login(secured, "boss", "wrong wrong wrong").status_code == 401
    assert login(secured, "boss").status_code == 429
    assert secured.get("/api/v1/health").status_code == 401


def test_lockout_by_address_covers_guessing_across_names(secured):
    for i in range(5):
        login(secured, f"user{i}", "wrong wrong wrong")
    assert login(secured, "boss").status_code == 429


def test_cookie_is_httponly_and_strict_and_logout_ends_the_session(secured):
    r = login(secured, "boss")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert secured.post("/api/v1/auth/logout").status_code == 200
    assert secured.get("/api/v1/health").status_code == 401


def test_a_forged_or_stale_cookie_is_refused(secured):
    secured.cookies.set("console_session", "x" * 43)
    assert secured.get("/api/v1/health").status_code == 401


def test_session_expires_when_idle_and_at_the_absolute_limit(secured):
    t = [1000.0]
    from console.auth import Auth
    from common.users import UsersFile
    a = Auth(UsersFile.load(secured.cfg.users_file), secured.cfg.logs_dir / "x.jsonl", idle_seconds=60, max_seconds=600, clock=lambda: t[0])
    token, _ = a.login("boss", PW, "1.2.3.4")
    assert a.session(token)
    t[0] += 61
    assert a.session(token) is None
    token, _ = a.login("boss", PW, "1.2.3.4")
    for _ in range(11):
        t[0] += 59; assert a.session(token) or t[0] - 1000 > 600
    t[0] += 100
    assert a.session(token) is None            # absolute limit


def test_disabling_a_user_ends_the_session_at_the_next_request(secured):
    from console.auth import Auth
    from common.users import User, UsersFile
    uf = UsersFile.load(secured.cfg.users_file)
    a = Auth(uf, secured.cfg.logs_dir / "x.jsonl")
    token, _ = a.login("boss", PW, "1.2.3.4")
    assert a.session(token)
    uf.users["boss"] = User("boss", uf.users["boss"].roles, uf.users["boss"].password_hash, disabled=True)
    assert a.session(token) is None


def test_cross_site_post_is_refused(secured):
    login(secured, "boss")
    r = secured.post("/api/v1/explore", json={"query": "x"}, headers={"Origin": "http://evil.example.com"})
    assert r.status_code == 403 and r.json()["error"] == "bad_origin"
    r = secured.post("/api/v1/auth/login", json={"username": "boss", "password": PW}, headers={"Origin": "http://evil.example.com"})
    assert r.status_code == 403


def test_audit_log_records_events_without_passwords(secured):
    login(secured, "boss", "wrong wrong wrong"); login(secured, "boss"); login(secured, "<script>", "my-secret-typed-here")
    secured.cookies.clear(); login(secured, "hanna"); secured.get("/api/v1/health")
    text = (secured.cfg.logs_dir / "console_auth.jsonl").read_text()
    events = [json.loads(l) for l in text.splitlines()]
    assert [e["event"] for e in events] == ["login_failed", "login_ok", "login_failed", "login_ok", "denied"]
    assert events[2]["user"] == "?"                       # a name that is not a valid user name is never logged
    assert "my-secret-typed-here" not in text and "wrong wrong wrong" not in text and "<script>" not in text


def test_without_users_file_nothing_changes(client):
    assert client.get("/api/v1/health").status_code == 200
    assert client.post("/api/v1/auth/login", json={}).status_code in (404, 405)


def test_session_endpoint_is_public_and_tells_the_page_what_to_show(secured, client):
    assert client.get("/api/v1/auth/session").json() == {"login": False, "me": None}
    assert secured.get("/api/v1/auth/session").json() == {"login": True, "me": None}
    login(secured, "hanna")
    assert secured.get("/api/v1/auth/session").json() == {"login": True, "me": {"user": "hanna", "roles": ["hr"], "operator": False}}
