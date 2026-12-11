"""Dense leg: LanceDB search — step-5-requirements.md §2 step 1."""
from __future__ import annotations

import lancedb

from common.acl import role_filter_sql
from query.config import QueryConfig


def open_table(config: QueryConfig):
    db = lancedb.connect(str(config.lancedb_dir))
    return db.open_table(config.lancedb_table)


def dense_search(tbl, vector: list[float], limit: int, roles: frozenset[str] | None = None) -> list[dict]:
    """With `roles`, only chunks labelled for at least one of them are searched (filter before ranking)."""
    q = tbl.search(vector)
    if roles is not None:
        q = q.where(role_filter_sql(roles), prefilter=True)
    return q.limit(limit).to_list()
