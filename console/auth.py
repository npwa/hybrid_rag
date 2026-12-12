"""Console login: sessions in memory, lockout, and an audit log of its own.

The console is otherwise read-only: this is the one thing it writes (`console_auth.jsonl` in the logs directory).
Sessions live in the server's memory only (a restart logs everyone out). The cookie holds a random token; only its hash is kept.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from common.users import USERNAME_RE, User, UsersFile

COOKIE = "console_session"
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
LOCK_SECONDS = 15 * 60


@dataclass
class Session:
    user: str
    roles: frozenset
    created: float
    last_seen: float


class Auth:
    def __init__(self, users: UsersFile, log_path: Path, idle_seconds: float = 30 * 60, max_seconds: float = 12 * 3600,
                 clock=time.time):
        self.users, self.log_path = users, log_path
        self.idle, self.max, self.clock = idle_seconds, max_seconds, clock
        self._sessions: dict[str, Session] = {}
        self._failures: dict[str, list[float]] = {}     # key "user:<name>" or "ip:<addr>" -> failure times
        self._lock = threading.Lock()

    # -- audit log -------------------------------------------------------------------------------------------
    def audit(self, event: str, user: str | None, ip: str | None) -> None:
        name = user if (user and USERNAME_RE.match(user)) else ("?" if user else None)   # never log what may be a typed password
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(self.clock())), "event": event,
                                     "user": name, "ip": ip}) + "\n")
        except OSError:
            pass

    # -- lockout ---------------------------------------------------------------------------------------------
    def _recent(self, key: str) -> list[float]:
        now = self.clock()
        times = [t for t in self._failures.get(key, []) if now - t < FAILURE_WINDOW]
        self._failures[key] = times
        return times

    def locked(self, name: str, ip: str) -> bool:
        with self._lock:
            now = self.clock()
            for key in (f"user:{name}", f"ip:{ip}"):
                t = self._recent(key)
                if len(t) >= MAX_FAILURES and now - t[-1] < LOCK_SECONDS:
                    return True
            return False

    # -- login / sessions ------------------------------------------------------------------------------------
    def login(self, name: str, password: str, ip: str) -> tuple[str | None, str]:
        """(cookie token, outcome) with outcome one of ok, bad_credentials, locked."""
        if self.locked(name, ip):
            self.audit("login_locked", name, ip)
            return None, "locked"
        user: User | None = self.users.authenticate(name, password)
        if user is None:
            with self._lock:
                self._failures.setdefault(f"user:{name}", []).append(self.clock())
                self._failures.setdefault(f"ip:{ip}", []).append(self.clock())
            self.audit("login_failed", name, ip)
            return None, "bad_credentials"
        with self._lock:
            self._failures.pop(f"user:{name}", None)
        token = secrets.token_urlsafe(32)
        now = self.clock()
        with self._lock:
            self._sessions[_h(token)] = Session(user.name, user.roles, now, now)
        self.audit("login_ok", name, ip)
        return token, "ok"

    def session(self, token: str | None) -> Session | None:
        if not token:
            return None
        key = _h(token)
        with self._lock:
            s = self._sessions.get(key)
            if s is None:
                return None
            now = self.clock()
            if now - s.last_seen > self.idle or now - s.created > self.max:
                del self._sessions[key]
                return None
            current = self.users.users.get(s.user)
            if current is None or current.disabled:      # a leaver loses the session at the next request
                del self._sessions[key]
                return None
            s.last_seen = now
            return s

    def logout(self, token: str | None, ip: str | None) -> None:
        with self._lock:
            s = self._sessions.pop(_h(token), None) if token else None
        if s:
            self.audit("logout", s.user, ip)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_ORIGIN_HOST = re.compile(r"^https?://([^/]+)$")


def same_origin(origin: str | None, host: str | None) -> bool:
    """A browser sends Origin on cross-site POSTs; refuse any that is not this host. No Origin (curl, tests) is allowed."""
    if origin is None:
        return True
    m = _ORIGIN_HOST.match(origin)
    return bool(m and host and m.group(1).lower() == host.lower())
