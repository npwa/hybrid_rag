"""Load and normalize the query-engine config (config/query_config.yaml)."""
from __future__ import annotations

import dataclasses
from pathlib import Path

import yaml
from common.acl import require_acl_for_team_instance, resolve_acl_path
from common.instance import resolve_working_dir


@dataclasses.dataclass
class QueryConfig:
    working_dir: Path
    manifest_db: Path
    logs_dir: Path

    lancedb_dir: Path
    lancedb_table: str
    fts5_table: str

    # Same attribute names as indexing.config.IndexConfig on purpose — lets
    # indexing.embedder.embed_batch() be called with a QueryConfig directly, no adapter.
    ollama_url: str
    embedding_model: str
    embed_timeout_seconds: int

    generation_model: str
    num_ctx: int
    think: bool
    generation_timeout_seconds: int

    top_n_dense: int
    top_n_sparse: int
    rrf_k: int
    top_k_fused: int

    # Opt-in general-knowledge fallback (query/relevance.py) — off by default. See
    # Doc/step-5-requirements.md for why strict document-grounding is the default.
    allow_general_knowledge_fallback: bool
    relevance_distance_threshold: float
    relevance_min_hits: int

    http_host: str
    http_port: int

    # MCP server (access point 3 — OpenClaw). Unlike http_host above (Open WebUI, local
    # to this machine), this needs to be reachable from bot-vm — bound to the LAN
    # interface, not 127.0.0.1, per the confirmed network topology (bot-vm can
    # already reach this desktop directly; no tunnel needed in this direction).
    mcp_host: str
    mcp_port: int
    acl_file: Path | None = None             # access labels (team instances); None = single-user, no filtering
    mcp_collection: str = "this user's indexed personal document collection"   # how the MCP text names the collection
    mcp_token_file: Path | None = None   # bearer tokens for the MCP endpoint; relative to the config file's directory

    @classmethod
    def load(cls, path: str | Path) -> "QueryConfig":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))

        working_dir = resolve_working_dir(raw["working_dir"])
        acl_file = resolve_acl_path(raw, path)
        require_acl_for_team_instance(acl_file)

        return cls(
            working_dir=working_dir,
            manifest_db=working_dir / raw["manifest_db"],
            logs_dir=working_dir / raw["logs_dir"],
            lancedb_dir=working_dir / raw["lancedb_dir"],
            lancedb_table=raw["lancedb_table"],
            fts5_table=raw["fts5_table"],
            ollama_url=raw["ollama_url"],
            embedding_model=raw["embedding_model"],
            embed_timeout_seconds=int(raw["embed_timeout_seconds"]),
            generation_model=raw["generation_model"],
            num_ctx=int(raw["num_ctx"]),
            think=bool(raw["think"]),
            generation_timeout_seconds=int(raw["generation_timeout_seconds"]),
            top_n_dense=int(raw["top_n_dense"]),
            top_n_sparse=int(raw["top_n_sparse"]),
            rrf_k=int(raw["rrf_k"]),
            top_k_fused=int(raw["top_k_fused"]),
            allow_general_knowledge_fallback=bool(raw.get("allow_general_knowledge_fallback", False)),
            relevance_distance_threshold=float(raw.get("relevance_distance_threshold", 0.7)),
            relevance_min_hits=int(raw.get("relevance_min_hits", 2)),
            http_host=raw["http_host"],
            http_port=int(raw["http_port"]),
            mcp_host=raw.get("mcp_host", "127.0.0.1"),
            mcp_port=int(raw.get("mcp_port", 8200)),
            acl_file=acl_file,
            mcp_collection=str(raw.get("mcp_collection") or "this user's indexed personal document collection"),
            mcp_token_file=(Path(path).resolve().parent / Path(raw["mcp_token_file"]).expanduser()
                            if raw.get("mcp_token_file") else None),
        )
