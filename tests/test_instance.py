"""T-INST: one working directory belongs to one instance; INSTANCE_DIR overrides working_dir; per-instance layout."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from common.instance import InstanceError, check_instance, claim_instance, resolve_working_dir
from query.config import QueryConfig

ROOT = Path(__file__).resolve().parent.parent


def test_first_claim_records_the_owner_and_the_same_name_may_return(tmp_path):
    claim_instance(tmp_path, "acme")
    assert (tmp_path / ".instance").exists()
    claim_instance(tmp_path, "acme")
    check_instance(tmp_path, "acme")


def test_another_instance_is_refused_for_claim_and_check(tmp_path):
    claim_instance(tmp_path, "acme")
    for fn in (claim_instance, check_instance):
        with pytest.raises(InstanceError, match="belongs to instance 'acme'"):
            fn(tmp_path, "other")


def test_check_alone_never_writes(tmp_path):
    check_instance(tmp_path, "acme")
    assert not (tmp_path / ".instance").exists()


def test_corrupt_marker_fails_closed(tmp_path):
    (tmp_path / ".instance").write_text("not json")
    with pytest.raises(InstanceError, match="unreadable"):
        check_instance(tmp_path, "acme")


def test_default_name_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("INSTANCE_NAME", "acme")
    claim_instance(tmp_path)
    monkeypatch.setenv("INSTANCE_NAME", "other")
    with pytest.raises(InstanceError):
        check_instance(tmp_path)


def test_instance_dir_overrides_working_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("INSTANCE_DIR", raising=False)
    assert resolve_working_dir(tmp_path / "a") == (tmp_path / "a").resolve()
    monkeypatch.setenv("INSTANCE_DIR", str(tmp_path / "b"))
    assert resolve_working_dir(tmp_path / "a") == (tmp_path / "b").resolve()
    raw = yaml.safe_load((ROOT / "config" / "query_config.yaml").read_text())
    raw["working_dir"] = str(tmp_path / "a")
    cfg_file = tmp_path / "q.yaml"; cfg_file.write_text(yaml.safe_dump(raw))
    cfg = QueryConfig.load(cfg_file)
    assert cfg.working_dir == (tmp_path / "b").resolve() and str(cfg.manifest_db).startswith(str(tmp_path / "b"))


def test_a_server_refuses_to_start_on_another_instances_directory(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    claim_instance(data, "acme")
    raw = yaml.safe_load((ROOT / "config" / "query_config.yaml").read_text())
    raw.update(working_dir=str(data), mcp_host="127.0.0.1")
    raw.pop("mcp_token_file", None)
    (tmp_path / "acl.yaml").write_text("rules: []\n")
    raw["acl_file"] = "acl.yaml"
    (tmp_path / "q.yaml").write_text(yaml.safe_dump(raw))
    r = subprocess.run([sys.executable, str(ROOT / "run_mcp_server.py"), "--config", str(tmp_path / "q.yaml")],
                       capture_output=True, text=True, cwd=ROOT, timeout=60,
                       env={**os.environ, "INSTANCE_NAME": "intruder", "INSTANCE_DIR": ""})
    assert r.returncode == 2 and "belongs to instance 'acme'" in r.stderr


def test_new_instance_script_builds_the_layout_and_refuses_overwrite(tmp_path):
    script = ROOT / "scripts" / "new_instance.sh"
    run = lambda *a: subprocess.run([str(script), *a], capture_output=True, text=True)
    r = run("acme", "8201", "8301", "--instances", str(tmp_path))
    assert r.returncode == 0, r.stderr
    inst = tmp_path / "acme"
    assert (inst / "instance.env").read_text() == f"INSTANCE_DIR={inst}/data\nACL_FILE={inst}/config/acl.yaml\nCONSOLE_PORT=8301\n"
    assert oct((inst / "config" / "mcp_tokens.txt").stat().st_mode & 0o777) == "0o600"
    assert oct(inst.stat().st_mode & 0o777) == "0o700"
    q = yaml.safe_load((inst / "config" / "query_config.yaml").read_text())
    assert q["mcp_port"] == 8201 and q["working_dir"] == f"{inst}/data" and q["mcp_token_file"] == "mcp_tokens.txt"
    c = yaml.safe_load((inst / "config" / "console_config.yaml").read_text())
    assert c["port"] == 8301 and c["query_config"] == f"{inst}/config/query_config.yaml"
    from common.acl import AclFile
    from query.mcp_auth import load_tokens, validate_tokens_for_labels
    acl = AclFile.load(inst / "config" / "acl.yaml")
    assert acl.roles_for("hr/x.pdf") == frozenset()                       # nothing is visible until rules are written
    toks = load_tokens(inst / "config" / "mcp_tokens.txt")
    validate_tokens_for_labels(toks, acl.known_roles, True)
    assert [t.roles for t in toks.values()] == [frozenset({"director"})]
    assert run("acme", "8202", "8302", "--instances", str(tmp_path)).returncode == 1
    assert run("default", "8202", "8302", "--instances", str(tmp_path)).returncode == 2
    assert run("bad name", "1", "2", "--instances", str(tmp_path)).returncode == 2


def test_template_units_render_per_instance(tmp_path):
    inst = tmp_path / "instances"; inst.mkdir()
    dest = tmp_path / "units"
    subprocess.run([str(ROOT / "scripts" / "install_services.sh"), "--instances", str(inst), "--dest", str(dest)],
                   check=True, capture_output=True)
    mcp = (dest / "hybrid-rag-mcp@.service").read_text()
    con = (dest / "hybrid-rag-console@.service").read_text()
    for text in (mcp, con):
        assert "@PROJECT_DIR@" not in text and "@INSTANCES_DIR@" not in text
        assert "Environment=INSTANCE_NAME=%i" in text and f"EnvironmentFile={inst}/%i/instance.env" in text
    assert f"--config {inst}/%i/config/query_config.yaml" in mcp
    assert "ProtectSystem=strict" in con and "--host" not in con and "--port ${CONSOLE_PORT}" in con
    subprocess.run([str(ROOT / "scripts" / "install_services.sh"), "--uninstall", "--dest", str(dest)], check=True, capture_output=True)
    assert not list(dest.glob("*.service"))
