"""T-ISO: canary documents. A query from role X never returns, cites or feeds the model anything that only role Y may see.

Builds a real (small) instance: manifest, LanceDB table, FTS5 table, the real index step with a stub embedder, the
real relabelling, and the real retrieval path with the access filter and its last check.
"""
import hashlib
import re
import sqlite3

import pytest
import yaml
from pathlib import Path

import indexing.pipeline as index_pipeline
import query.engine as engine
from common.acl import AclFile, encode_roles
from indexing.config import IndexConfig
from ingest.manifest import ChunkRecord, Manifest
from query.config import QueryConfig

ROOT = Path(__file__).resolve().parent.parent
DIM = 64

ACL_V1 = """
roles: [director, hr, finance, it, project, sales, intern]
rules:
  - {path: "hr/**",       roles: [hr, director]}
  - {path: "finance/**",  roles: [finance, director]}
  - {path: "it/**",       roles: [it, director]}
  - {path: "projects/**", roles: [project, sales, director]}
  - {path: "projects/acme/contract*", roles: [director]}
"""

# path, text with a canary token that exists nowhere else
DOCS = {
    "hr/salary.txt": "salary review bonus plan CANARYHR",
    "finance/budget.txt": "budget forecast margin CANARYFIN",
    "it/vpn.txt": "vpn access router CANARYIT",
    "projects/acme/plan.txt": "project plan milestones CANARYPRJ",
    "projects/acme/contract_v2.txt": "contract terms penalty CANARYDIR",
    "misc/unlabelled.txt": "notes lunch menu CANARYNONE",
}
EXPECTED_VISIBLE = {   # role -> canaries it may see
    "hr": {"CANARYHR"}, "finance": {"CANARYFIN"}, "it": {"CANARYIT"}, "intern": set(),
    "project": {"CANARYPRJ"}, "sales": {"CANARYPRJ"},
    "director": {"CANARYHR", "CANARYFIN", "CANARYIT", "CANARYPRJ", "CANARYDIR"},   # never CANARYNONE: no rule, no access
}


def fake_embed(texts, config=None):
    """Deterministic bag-of-words vectors: texts that share words are close."""
    out = []
    for t in texts:
        v = [0.0] * DIM
        for w in re.findall(r"\w+", t.lower()):
            v[int(hashlib.sha256(w.encode()).hexdigest(), 16) % DIM] += 1.0
        n = sum(x * x for x in v) ** 0.5 or 1.0
        out.append([x / n for x in v])
    return out


@pytest.fixture
def inst(tmp_path, monkeypatch):
    monkeypatch.delenv("INSTANCE_DIR", raising=False); monkeypatch.delenv("ACL_FILE", raising=False)
    (tmp_path / "acl.yaml").write_text(ACL_V1)
    q = yaml.safe_load((ROOT / "config" / "query_config.yaml").read_text())
    q.update(working_dir=str(tmp_path), acl_file="acl.yaml", relevance_distance_threshold=100.0, relevance_min_hits=1,
             mcp_host="127.0.0.1", top_n_dense=20, top_n_sparse=20, top_k_fused=20)
    q.pop("mcp_token_file", None)
    (tmp_path / "query_config.yaml").write_text(yaml.safe_dump(q))
    i = yaml.safe_load((ROOT / "config" / "index_config.yaml").read_text())
    i.update(working_dir=str(tmp_path), acl_file="acl.yaml", embed_dim=DIM)
    (tmp_path / "index_config.yaml").write_text(yaml.safe_dump(i))
    qc, ic = QueryConfig.load(tmp_path / "query_config.yaml"), IndexConfig.load(tmp_path / "index_config.yaml")
    monkeypatch.setattr(index_pipeline, "embed_batch", fake_embed)
    acl = AclFile.load(tmp_path / "acl.yaml")
    with Manifest(ic.manifest_db) as m:
        for n, (path, text) in enumerate(DOCS.items()):
            m.insert_chunk(ChunkRecord(chunk_id=f"c{n}", file_id=f"f{n}", chunk_index=0, text=text, char_start=0,
                                       char_end=len(text), source_content_hash="h", rel_path=path, category="text",
                                       extension=".txt", roles=encode_roles(acl.roles_for(path))))
        m.commit()
        index_pipeline.run(ic, m)
    return tmp_path, qc, ic


def canaries_seen(qc, roles, query="CANARYHR CANARYFIN CANARYIT CANARYPRJ CANARYDIR CANARYNONE salary budget vpn plan contract notes"):
    r = engine.retrieve(query, qc, full=True, embed=lambda t, c: fake_embed(t), roles=frozenset(roles))
    found = set()
    for stage in (r.dense, r.sparse, r.fused):
        for row in stage or []:
            found |= set(re.findall(r"CANARY[A-Z]+", row["text"]))
    return found


@pytest.mark.parametrize("role", sorted(EXPECTED_VISIBLE))
def test_each_role_sees_exactly_its_canaries_in_every_stage(inst, role):
    _, qc, _ = inst
    assert canaries_seen(qc, {role}) == EXPECTED_VISIBLE[role]


def test_roles_are_a_union(inst):
    _, qc, _ = inst
    assert canaries_seen(qc, {"hr", "finance"}) == {"CANARYHR", "CANARYFIN"}
    assert canaries_seen(qc, {"intern", "sales"}) == {"CANARYPRJ"}


def test_no_roles_or_missing_roles_sees_nothing_or_is_refused(inst):
    _, qc, _ = inst
    assert canaries_seen(qc, set()) == set()
    with pytest.raises(engine.AccessError):
        engine.retrieve("salary", qc, embed=lambda t, c: fake_embed(t))
    r = engine.answer_query("salary", qc, caller="test")
    assert r.error == "access error" and r.sources == []


def test_the_model_is_never_given_forbidden_text(inst, monkeypatch):
    _, qc, _ = inst
    monkeypatch.setattr(engine, "embed_batch", lambda texts, config: fake_embed(texts))
    seen = []
    monkeypatch.setattr(engine, "generate_answer", lambda system, user, config: seen.append(system + user) or "ok")
    res = engine.answer_query("CANARYHR CANARYFIN CANARYDIR salary budget contract", qc, caller="test", roles=frozenset({"intern", "it"}))
    assert not any("CANARYHR" in p.replace("CANARYHR CANARYFIN CANARYDIR salary budget contract", "") for p in seen)
    prompt = "".join(seen).replace("CANARYHR CANARYFIN CANARYDIR salary budget contract", "")
    assert all(c not in prompt for c in ("CANARYHR", "CANARYFIN", "CANARYDIR", "CANARYPRJ", "CANARYNONE"))
    assert all("hr/" not in s["rel_path"] and "finance/" not in s["rel_path"] for s in res.sources)


def test_a_store_that_ignores_the_filter_is_caught_by_the_last_check(inst, monkeypatch):
    _, qc, _ = inst
    real = engine.dense_search
    monkeypatch.setattr(engine, "dense_search", lambda tbl, vec, n, roles=None: real(tbl, vec, n))   # filter "broken"
    r = engine.retrieve("CANARYHR salary", qc, full=True, embed=lambda t, c: fake_embed(t), roles=frozenset({"intern"}))
    assert r.dense == [] and not r.fused


def test_removing_a_role_takes_effect_on_the_next_index_run(inst):
    tmp, qc, ic = inst
    assert "CANARYDIR" in canaries_seen(qc, {"director"})
    (tmp / "acl.yaml").write_text(ACL_V1.replace('contract*", roles: [director]', 'contract*", roles: [hr]'))
    with Manifest(ic.manifest_db) as m:
        out = index_pipeline.run(ic, m)
    assert out["relabelled_paths"] == 1
    assert "CANARYDIR" not in canaries_seen(qc, {"director"}) and "CANARYDIR" in canaries_seen(qc, {"hr"})
    # and the manifest, the source of truth, agrees
    c = sqlite3.connect(ic.manifest_db)
    assert c.execute("SELECT roles FROM chunks WHERE rel_path LIKE '%contract%'").fetchone()[0] == "|hr|"


def test_a_malicious_role_name_cannot_inject_sql(inst):
    _, qc, _ = inst
    with pytest.raises(Exception):
        canaries_seen(qc, {"x' OR 1=1 --"})
    with pytest.raises(Exception):
        canaries_seen(qc, {"hr%"})


def test_team_instance_without_acl_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("INSTANCE_NAME", "acme"); monkeypatch.delenv("ACL_FILE", raising=False)
    q = yaml.safe_load((ROOT / "config" / "query_config.yaml").read_text())
    q["working_dir"] = str(tmp_path)
    (tmp_path / "q.yaml").write_text(yaml.safe_dump(q))
    from common.acl import AclError
    with pytest.raises(AclError, match="refusing to run without access labels"):
        QueryConfig.load(tmp_path / "q.yaml")


def test_each_search_filters_on_its_own_before_the_last_check(inst):
    """Mutation guard: the stores' own filters work even if the last check were removed."""
    from query.dense import dense_search, open_table
    from query.sparse import sparse_search
    _, qc, _ = inst
    vec = fake_embed(["CANARYHR CANARYFIN CANARYDIR salary budget contract"])[0]
    dense = dense_search(open_table(qc), vec, 20, roles=frozenset({"hr"}))
    assert {r["rel_path"] for r in dense} == {"hr/salary.txt"}
    conn = sqlite3.connect(qc.manifest_db); conn.row_factory = sqlite3.Row
    sparse = sparse_search(conn, qc.fts5_table, "CANARYHR CANARYFIN CANARYDIR salary budget contract", 20, roles=frozenset({"hr"}))
    assert {r["rel_path"] for r in sparse} == {"hr/salary.txt"}
    assert sparse_search(conn, qc.fts5_table, "salary", 20, roles=frozenset()) == []


@pytest.mark.parametrize("role", sorted(EXPECTED_VISIBLE))
def test_main_tab_returns_only_what_the_logged_in_role_may_see(inst, monkeypatch, demo_config, role):
    """Through the console: login, ask on the Main tab, with the real retrieval and a model stub that echoes its excerpts."""
    import dataclasses
    from fastapi.testclient import TestClient
    from common.users import hash_password, write_users
    from console.api import create_app

    tmp, qc, _ = inst
    pw = "correct horse battery"
    write_users(tmp / "users.yaml", [{"name": "u1", "roles": [role], "password_hash": hash_password(pw)}])
    monkeypatch.setattr(engine, "embed_batch", lambda texts, config: fake_embed(texts))
    monkeypatch.setattr(engine, "generate_answer", lambda system, user, config: user)      # the answer IS what the model was given
    cfg = dataclasses.replace(demo_config, users_file=tmp / "users.yaml", logs_dir=tmp / "clogs")
    c = TestClient(create_app(cfg, query_config=qc), base_url="http://localhost")
    assert c.post("/api/v1/auth/login", json={"username": "u1", "password": pw}).status_code == 200
    q = "salary bonus budget forecast vpn router plan milestones contract penalty notes lunch"      # words only: the canaries come from the documents
    body = c.post("/api/v1/main/ask", json={"query": q}).json()
    shown = body["answer"] + " ".join(body["sources"]) + str(c.get("/api/v1/main/history").json()["items"][0]["answer"] if body["answer"] else "")
    seen = set(re.findall(r"CANARY[A-Z]+", shown))
    assert seen <= EXPECTED_VISIBLE[role], (role, seen)
    if EXPECTED_VISIBLE[role]:
        assert seen, "the visible canaries should reach the page"
