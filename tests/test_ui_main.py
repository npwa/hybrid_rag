"""UI tests for the login page and the Main tab, with a real browser. Skipped when the UI is not built or Chromium is missing."""
import dataclasses
import socket
import threading
import time

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import Page, expect, sync_playwright  # noqa: E402

import console.main_tab as main_tab  # noqa: E402
from common.users import hash_password, write_users  # noqa: E402
from console.api import create_app  # noqa: E402
from console.config import ConsoleConfig  # noqa: E402
from query.engine import QueryResult  # noqa: E402
from tests.conftest import ROOT  # noqa: E402

with sync_playwright() as _p:
    _chromium_ok = __import__("os").path.exists(_p.chromium.executable_path)
pytestmark = pytest.mark.skipif(not _chromium_ok, reason="run: python -m playwright install chromium")
PW = "correct horse battery"


@pytest.fixture()
def site(demo_dir, tmp_path, monkeypatch):
    import uvicorn
    dist = ROOT / "console" / "web" / "dist"
    if not (dist / "index.html").exists():
        pytest.skip("web UI not built")
    h = hash_password(PW)
    write_users(tmp_path / "users.yaml", [{"name": "boss", "roles": ["director"], "password_hash": h},
                                          {"name": "hanna", "roles": ["hr"], "password_hash": h}])
    cfg = ConsoleConfig.load(ROOT / "config" / "console_config.example.yaml", demo=True, working_dir=demo_dir)
    cfg = dataclasses.replace(cfg, static_dir=dist, users_file=tmp_path / "users.yaml", logs_dir=tmp_path / "logs")
    calls = []
    monkeypatch.setattr(main_tab, "answer_query", lambda q, c, caller="x", roles=None: calls.append((q, roles)) or QueryResult(
        answer=f"The answer to: {q}", sources=[{"rel_path": "hr/salary.txt"}, {"rel_path": "hr/salary.txt"}]))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(cfg, query_config=object()), host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True); t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", calls
    server.should_exit = True; t.join(timeout=5)


def login(page: Page, url: str, name: str, pw: str = PW):
    page.goto(url)
    page.get_by_label("User name").fill(name)
    page.get_by_label("Password").fill(pw)
    page.get_by_role("button", name="Log in").click()


def test_login_page_is_shown_first_and_shows_no_data(page: Page, site):
    url, _ = site
    page.goto(url)
    expect(page.get_by_role("heading", name="Log in")).to_be_visible()
    expect(page.get_by_role("navigation")).to_have_count(0)
    expect(page.get_by_text("Index health")).to_have_count(0)


def test_wrong_password_shows_a_plain_message_and_stays_on_the_login_page(page: Page, site):
    url, _ = site
    login(page, url, "boss", "wrong password here")
    expect(page.get_by_role("alert")).to_have_text("Wrong user name or password.")
    expect(page.get_by_role("heading", name="Log in")).to_be_visible()


def test_a_non_operator_sees_only_the_main_tab(page: Page, site):
    url, _ = site
    login(page, url, "hanna")
    expect(page.get_by_role("heading", name="Ask a question")).to_be_visible()
    nav = page.get_by_role("navigation", name="Pages")
    expect(nav.get_by_role("link")).to_have_count(1)
    expect(nav.get_by_role("link", name="Main")).to_be_visible()
    expect(page.get_by_text("hanna (hr)")).to_be_visible()
    page.goto(url + "/#/index")                  # typing an operator address does not open it
    expect(page.get_by_role("heading", name="Ask a question")).to_be_visible()


def test_a_director_gets_main_first_and_the_operator_pages(page: Page, site):
    url, _ = site
    login(page, url, "boss")
    expect(page.get_by_role("heading", name="Ask a question")).to_be_visible()
    nav = page.get_by_role("navigation", name="Pages")
    for name in ("Main", "Index health", "Query explorer", "Tool-call monitor", "Query analytics"):
        expect(nav.get_by_role("link", name=name)).to_be_visible()
    nav.get_by_role("link", name="Index health").click()
    expect(page.get_by_role("heading", name="Files", exact=True)).to_be_visible()


def test_ask_shows_the_answer_and_file_names_and_keeps_history(page: Page, site):
    url, calls = site
    login(page, url, "hanna")
    page.get_by_label("Your question").fill("what is the bonus plan?")
    page.get_by_role("button", name="Ask", exact=True).click()
    expect(page.get_by_text("The answer to: what is the bonus plan?").first).to_be_visible()
    expect(page.locator(".answer").get_by_text("hr/salary.txt")).to_have_count(1)    # listed once
    assert calls == [("what is the bonus plan?", frozenset({"hr"}))]
    expect(page.locator("details.hist")).to_have_count(1)
    expect(page.get_by_label("Your question")).to_have_value("")
    page.reload()                                                         # history survives a reload (the session cookie too)
    expect(page.locator("details.hist")).to_have_count(1)


def test_logout_returns_to_the_login_page_and_ends_the_session(page: Page, site):
    url, _ = site
    login(page, url, "boss")
    page.get_by_role("button", name="Log out").click()
    expect(page.get_by_role("heading", name="Log in")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="Log in")).to_be_visible()
    assert page.request.get(url + "/api/v1/health").status == 401


def test_no_page_errors(page: Page, site):
    url, _ = site
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    login(page, url, "boss")
    expect(page.get_by_role("heading", name="Ask a question")).to_be_visible()
    assert errors == []
