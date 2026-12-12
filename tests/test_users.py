"""users.yaml: validation, hashing, the admin tool."""
import os
import stat

import pytest

import run_users
from common.users import UsersError, UsersFile, hash_password, require_users_for_team_instance, verify_password, write_users

PW = "correct horse battery"


def make(tmp_path, entries):
    p = tmp_path / "users.yaml"
    write_users(p, entries)
    return p


def entry(name="anna", roles=("hr",), **kw):
    return {"name": name, "roles": list(roles), "password_hash": hash_password(PW), **kw}


def test_hash_is_salted_and_verifies():
    a, b = hash_password(PW), hash_password(PW)
    assert a != b and verify_password(PW, a) and not verify_password(PW + "x", a)
    assert not verify_password(PW, "plaintext") and not verify_password(PW, "scrypt$1$2")


def test_short_passwords_are_refused():
    with pytest.raises(UsersError):
        hash_password("short")


def test_authenticate_accepts_only_the_right_password_for_an_enabled_user(tmp_path):
    uf = UsersFile.load(make(tmp_path, [entry(), entry("gone", disabled=True)]))
    assert uf.authenticate("anna", PW).roles == {"hr"}
    assert uf.authenticate("anna", "wrong password!") is None
    assert uf.authenticate("nobody", PW) is None
    assert uf.authenticate("gone", PW) is None


def test_file_must_be_mode_600(tmp_path):
    p = make(tmp_path, [entry()])
    os.chmod(p, 0o644)
    with pytest.raises(UsersError, match="chmod 600"):
        UsersFile.load(p)


@pytest.mark.parametrize("bad", [
    {"name": "Anna", "roles": ["hr"]},                       # upper case
    {"name": "a b", "roles": ["hr"]},
    {"name": "anna", "roles": []},
    {"name": "anna", "roles": ["HR"]},
    {"name": "anna", "roles": ["hr"], "pasword_hash": "x"},   # typo in a key
    {"name": "anna", "roles": ["hr"], "password_hash": "plain"},
])
def test_bad_entries_are_refused(tmp_path, bad):
    base = {"password_hash": hash_password(PW)}
    with pytest.raises(UsersError):
        UsersFile.load(make(tmp_path, [{**base, **bad}]))


def test_duplicate_and_unknown_roles_are_refused(tmp_path):
    with pytest.raises(UsersError, match="duplicate"):
        UsersFile.load(make(tmp_path, [entry(), entry()]))
    with pytest.raises(UsersError, match="not declared"):
        UsersFile.load(make(tmp_path, [entry(roles=("hr", "typo"))]), known_roles={"hr", "it"})


def test_a_team_instance_needs_a_users_file(monkeypatch):
    monkeypatch.setenv("INSTANCE_NAME", "acme")
    with pytest.raises(UsersError):
        require_users_for_team_instance(None)
    monkeypatch.delenv("INSTANCE_NAME")
    require_users_for_team_instance(None)


def test_admin_tool_add_disable_enable_passwd_remove(tmp_path, monkeypatch, capsys):
    f = str(tmp_path / "users.yaml")
    monkeypatch.setenv("USERS_PASSWORD", PW)
    assert run_users.main(["--file", f, "add", "lena", "--roles", "director,hr"]) == 0
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600
    assert UsersFile.load(f).authenticate("lena", PW).roles == {"director", "hr"}
    assert run_users.main(["--file", f, "add", "lena", "--roles", "hr"]) == 2          # already there
    assert run_users.main(["--file", f, "disable", "lena"]) == 0
    assert UsersFile.load(f).authenticate("lena", PW) is None
    assert run_users.main(["--file", f, "enable", "lena"]) == 0
    monkeypatch.setenv("USERS_PASSWORD", "another long password")
    assert run_users.main(["--file", f, "passwd", "lena"]) == 0
    assert UsersFile.load(f).authenticate("lena", PW) is None and UsersFile.load(f).authenticate("lena", "another long password")
    run_users.main(["--file", f, "list"]); assert "lena" in capsys.readouterr().out
    assert run_users.main(["--file", f, "remove", "lena"]) == 0
    assert run_users.main(["--file", f, "remove", "lena"]) == 2


def test_admin_tool_never_rewrites_a_broken_file(tmp_path, monkeypatch):
    f = tmp_path / "users.yaml"
    f.write_text("users: [not a mapping]\n"); os.chmod(f, 0o600)
    monkeypatch.setenv("USERS_PASSWORD", PW)
    assert run_users.main(["--file", str(f), "add", "x1", "--roles", "hr"]) == 2
    assert f.read_text() == "users: [not a mapping]\n"
