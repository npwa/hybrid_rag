"""Sparse leg: SQLite FTS5 search — step-5-requirements.md §2 step 2.

A raw natural-language query can't be handed to FTS5's MATCH as-is: FTS5's query syntax
treats characters like `"`, `-`, `:`, and bareword operators (AND/OR/NOT/NEAR) specially,
so an arbitrary user question could produce a syntax error or an unintended boolean
query rather than a plain keyword search. Tokenizing and re-quoting each term sidesteps
that entirely — every term becomes a literal phrase match, joined with OR for recall
(BM25 still ranks documents matching more/rarer terms higher).
"""
from __future__ import annotations

import re
import sqlite3

from common.acl import role_filter_sql

_TOKEN_RE = re.compile(r"\w+")


def sanitize_fts5_query(text: str) -> str:
    terms = _TOKEN_RE.findall(text)
    if not terms:
        return '""'
    return " OR ".join(f'"{t}"' for t in terms)


def sparse_search(conn: sqlite3.Connection, table: str, query_text: str, limit: int,
                  roles: frozenset[str] | None = None) -> list[dict]:
    """With `roles`, the manifest's labels (chunks.roles, the source of truth) filter the matches before the
    BM25 ordering and the LIMIT, so the top-N are the top-N of what the caller may see."""
    q = sanitize_fts5_query(query_text)
    if roles is None:
        cur = conn.execute(
            f"SELECT chunk_id, text, rel_path, tags, bm25({table}) AS score "
            f"FROM {table} WHERE {table} MATCH ? ORDER BY score LIMIT ?",
            (q, limit),
        )
    else:
        cur = conn.execute(
            f"SELECT {table}.chunk_id AS chunk_id, {table}.text AS text, {table}.rel_path AS rel_path, "
            f"{table}.tags AS tags, bm25({table}) AS score "
            f"FROM {table} JOIN chunks c ON c.chunk_id = {table}.chunk_id "
            f"WHERE {table} MATCH ? AND c.embedding_status != 'deleted' AND {role_filter_sql(roles, 'c.roles')} "
            f"ORDER BY score LIMIT ?",
            (q, limit),
        )
    return [dict(r) for r in cur.fetchall()]
