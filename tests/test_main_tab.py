"""The Main tab API: roles come from the session, one query path, private history, no internals."""
import dataclasses
import json
import threading

import pytest
from fastapi.testclient import TestClient

import console.main_tab as main_tab
from common.users import hash_password, write_users
from console.api import create_app
from query.engine import QueryResult

PW = "correct horse battery"


@pytest.fixture()
def env(demo_config, tmp_path, monkeypatch):
    h = hash_password(PW)
    write_users(tmp_path / "users.yaml", [{"name": "boss", "roles": ["director", "hr"], "password_hash": h},
                                          {"name": "ina", "roles": ["intern"], "password_hash": h},
                                          {"name": "hanna", "roles": ["hr"], "password_hash": h}])
    cfg = dataclasses.replace(demo_config, users_file=tmp_path / "users.yaml", logs_dir=tmp_path / "logs")
    calls = []

    def fake(query, config, caller="x", roles=None):
        calls.append({"query": query, "caller": caller, "roles": roles})
        src = [{"rel_path": "hr/a.txt", "rrf_score": 0.1, "dense_distance": 0.2, "chunk_id": "c1"},
               {"rel_path": "hr/a.txt", "rrf_score": 0.09, "chunk_id": "c2"}, {"rel_path": "it/b.txt", "chunk_id": "c3"}]
        return QueryResult(answer=f"answer to {query}", sources=src)

    monkeypatch.setattr(main_tab, "answer_query", fake)
    app = create_app(cfg, query_config=object())
    def client():
        return TestClient(app, raise_server_exceptions=False, base_url="http://localhost")
    client.calls, client.cfg = calls, cfg
    return client


def login(c, name):
    assert c.post("/api/v1/auth/login", json={"username": name, "password": PW}).status_code == 200


def test_ask_needs_a_session(env):
    c = env()
    assert c.post("/api/v1/main/ask", json={"query": "x"}).status_code == 401
    assert c.get("/api/v1/main/history").status_code == 401


def test_every_logged_in_role_may_ask_even_without_operator_pages(env):
    c = env(); login(c, "ina")
    assert c.get("/api/v1/health").status_code == 403
    assert c.post("/api/v1/main/ask", json={"query": "what?"}).status_code == 200


def test_roles_come_from_the_session_not_from_the_request(env):
    c = env(); login(c, "ina")
    r = c.post("/api/v1/main/ask", json={"query": "q", "roles": ["director"], "user": "boss"})
    assert r.status_code == 200
    assert env.calls[-1]["roles"] == frozenset({"intern"}) and env.calls[-1]["caller"] == "console"
    c2 = env(); login(c2, "boss")
    c2.post("/api/v1/main/ask", json={"query": "q"})
    assert env.calls[-1]["roles"] == frozenset({"director", "hr"})


def test_the_answer_shows_file_names_only_without_scores_or_chunks(env):
    c = env(); login(c, "boss")
    body = c.post("/api/v1/main/ask", json={"query": "q"}).json()
    assert body == {"answer": "answer to q", "sources": ["hr/a.txt", "it/b.txt"], "error": False, "general_knowledge": False}


def test_errors_show_no_internals(env, monkeypatch):
    monkeypatch.setattr(main_tab, "answer_query", lambda *a, **k: QueryResult(answer="", error="embedding failed: http://10.0.0.5:11434 refused"))
    c = env(); login(c, "boss")
    body = c.post("/api/v1/main/ask", json={"query": "q"}).json()
    assert body["error"] is True and "10.0.0.5" not in json.dumps(body) and body["sources"] == []
    assert c.get("/api/v1/main/history").json()["items"] == []        # a failed question is not kept


def test_history_is_private_to_each_user(env):
    a, b = env(), env(); login(a, "boss"); login(b, "hanna")
    a.post("/api/v1/main/ask", json={"query": "boss secret question"})
    b.post("/api/v1/main/ask", json={"query": "hanna question"})
    ha = [i["query"] for i in a.get("/api/v1/main/history").json()["items"]]
    hb = [i["query"] for i in b.get("/api/v1/main/history").json()["items"]]
    assert ha == ["boss secret question"] and hb == ["hanna question"]
    assert not any("boss secret" in json.dumps(i) for i in b.get("/api/v1/main/history").json()["items"])


def test_history_is_newest_first_and_hidden_when_a_role_is_taken_away(env, tmp_path):
    c = env(); login(c, "boss")
    for q in ("one", "two"):
        c.post("/api/v1/main/ask", json={"query": q})
    assert [i["query"] for i in c.get("/api/v1/main/history").json()["items"]] == ["two", "one"]
    # the user loses `director`: what they asked as director is no longer shown
    h = hash_password(PW)
    write_users(env.cfg.users_file, [{"name": "boss", "roles": ["hr"], "password_hash": h}])
    c2 = TestClient(create_app(env.cfg, query_config=object()), base_url="http://localhost"); login(c2, "boss")
    assert c2.get("/api/v1/main/history").json()["items"] == []


def test_history_file_is_private_on_disk(env):
    import stat
    c = env(); login(c, "boss"); c.post("/api/v1/main/ask", json={"query": "q"})
    d = env.cfg.logs_dir / "console_history"
    assert stat.S_IMODE(d.stat().st_mode) == 0o700 and stat.S_IMODE((d / "boss.jsonl").stat().st_mode) == 0o600


def test_one_question_at_a_time_per_user(env, monkeypatch):
    gate, started = threading.Event(), threading.Event()

    def slow(query, config, caller="x", roles=None):
        started.set(); gate.wait(5)
        return QueryResult(answer="slow")

    monkeypatch.setattr(main_tab, "answer_query", slow)
    c = env(); login(c, "boss")
    first = threading.Thread(target=lambda: c.post("/api/v1/main/ask", json={"query": "a"})); first.start()
    assert started.wait(5)
    other = env(); login(other, "boss")
    r = other.post("/api/v1/main/ask", json={"query": "b"})
    assert r.status_code == 429 and r.json()["error"] == "busy"
    gate.set(); first.join()
    assert other.post("/api/v1/main/ask", json={"query": "c"}).status_code == 200


def test_bad_input_and_cross_site_posts_are_refused(env):
    c = env(); login(c, "boss")
    assert c.post("/api/v1/main/ask", json={"query": ""}).status_code == 422
    assert c.post("/api/v1/main/ask", json={"query": "x" * 1001}).status_code == 422
    r = c.post("/api/v1/main/ask", json={"query": "q"}, headers={"Origin": "http://evil.example.com"})
    assert r.status_code == 403


def test_the_audit_log_records_who_asked_but_not_what(env):
    c = env(); login(c, "boss"); c.post("/api/v1/main/ask", json={"query": "very private words"})
    text = (env.cfg.logs_dir / "console_auth.jsonl").read_text()
    assert '"event": "ask"' in text and "very private words" not in text


def test_no_main_routes_without_login_configured(client):
    assert client.post("/api/v1/main/ask", json={"query": "x"}).status_code in (404, 405)
