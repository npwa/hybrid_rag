"""The `Main` tab: ask a question as the logged-in user.

Runs the same `answer_query` as the MCP tool, with the roles of the *session* (never a request field), so there is one
filter and one set of tests. Only file names are returned (no scores or ranked lists). Each user has a private history
file; an entry is shown again only while the user still holds every role they had when they asked.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from query.config import QueryConfig

MAX_QUERY_CHARS = 1000
HISTORY_LIMIT = 50


def answer_query(*args, **kwargs):
    """The same function the MCP tool calls. Imported at the first question, so starting the console loads no serving code
    (tests/test_readonly.py checks that); the Main tab is the one place where the console deliberately shares that path."""
    from query.engine import answer_query as _answer_query
    return _answer_query(*args, **kwargs)


class Busy(Exception):
    """The same user already has a question running (one at a time, so one person cannot occupy the GPU)."""


class MainTab:
    def __init__(self, query_config: QueryConfig, history_dir: Path):
        self.qc, self.dir = query_config, history_dir
        self._running: set[str] = set()
        self._lock = threading.Lock()

    def _file(self, user: str) -> Path:
        return self.dir / f"{user}.jsonl"        # user names match ^[a-z][a-z0-9._-]*$ (common/users.py): no path tricks

    def ask(self, user: str, roles: frozenset, query: str) -> dict:
        with self._lock:
            if user in self._running:
                raise Busy()
            self._running.add(user)
        try:
            result = answer_query(query, self.qc, caller="console", roles=frozenset(roles))
        finally:
            with self._lock:
                self._running.discard(user)
        if result.error:    # the reason stays in the server log; the page gets no internals
            return {"answer": "That question could not be answered just now. Try again later.", "sources": [], "error": True,
                    "general_knowledge": False}
        seen: list[str] = []
        for s in result.sources:
            if s["rel_path"] not in seen:
                seen.append(s["rel_path"])
        out = {"answer": result.answer, "sources": seen, "error": False, "general_knowledge": result.general_knowledge}
        self._append(user, roles, query, out)
        return out

    def _append(self, user: str, roles: frozenset, query: str, out: dict) -> None:
        self.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "roles": sorted(roles), "query": query, "answer": out["answer"],
                 "sources": out["sources"], "general_knowledge": out["general_knowledge"]}
        fd = os.open(self._file(user), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def history(self, user: str, roles: frozenset, limit: int = HISTORY_LIMIT) -> list[dict]:
        path = self._file(user)
        if not path.exists():
            return []
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if set(e.get("roles", [])) <= set(roles):      # a role that was taken away hides what it once allowed
                rows.append({k: e[k] for k in ("ts", "query", "answer", "sources", "general_knowledge")})
        return rows[-limit:][::-1]
