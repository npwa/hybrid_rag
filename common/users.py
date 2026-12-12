"""users.yaml: named accounts for the team console (and, later, the Signal path).

    users:
      - name: anna
        roles: [director, hr]
        password_hash: scrypt$16384$8$1$<salt>$<hash>     # made by run_users.py, never typed by hand
        disabled: false                                    # optional; true locks the account (a leaver)
        signal: ...                                        # reserved for phase 4, ignored here

The file must be mode 600 and is owned by the admin, like acl.yaml. Passwords are stored only as scrypt hashes
(standard library, no extra dependency). Roles are checked against the same name rules as the ACL.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path

import yaml

from common.acl import ROLE_RE

USERNAME_RE = re.compile(r"^[a-z][a-z0-9._-]{0,31}$")
MIN_PASSWORD_LENGTH = 12
_N, _R, _P = 2 ** 14, 8, 1
_ALLOWED_KEYS = {"name", "roles", "password_hash", "disabled", "signal"}


class UsersError(Exception):
    pass


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise UsersError(f"password must have at least {MIN_PASSWORD_LENGTH} characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=64 * 1024 * 1024)
    return "scrypt${}${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=64 * 1024 * 1024, dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


_DUMMY_HASH = hash_password("dummy password for equal timing")


@dataclass(frozen=True)
class User:
    name: str
    roles: frozenset
    password_hash: str
    disabled: bool = False


class UsersFile:
    def __init__(self, users: dict[str, User]):
        self.users = users

    @classmethod
    def load(cls, path: str | Path, known_roles: frozenset | set | None = None) -> "UsersFile":
        path = Path(path)
        if not path.exists():
            raise UsersError(f"users file not found: {path}")
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise UsersError(f"{path} must not be readable by group or others (chmod 600)")
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise UsersError(f"{path} is not valid YAML: {exc}") from exc
        entries = raw.get("users", []) if isinstance(raw, dict) else None
        if not isinstance(entries, list):
            raise UsersError(f"{path}: expected a top-level 'users:' list")
        users: dict[str, User] = {}
        for i, e in enumerate(entries, 1):
            if not isinstance(e, dict):
                raise UsersError(f"{path}: entry {i} is not a mapping")
            extra = set(e) - _ALLOWED_KEYS
            if extra:
                raise UsersError(f"{path}: entry {i} has unknown keys {sorted(extra)}")
            name = str(e.get("name", ""))
            if not USERNAME_RE.match(name):
                raise UsersError(f"{path}: entry {i}: user name {name!r} must match {USERNAME_RE.pattern}")
            if name in users:
                raise UsersError(f"{path}: duplicate user {name!r}")
            roles = e.get("roles")
            if not isinstance(roles, list) or not roles or not all(isinstance(r, str) and ROLE_RE.match(r) for r in roles):
                raise UsersError(f"{path}: user {name!r} needs a non-empty list of valid role names")
            if known_roles is not None and (unknown := set(roles) - set(known_roles)):
                raise UsersError(f"{path}: user {name!r} has roles not declared in the ACL: {sorted(unknown)}")
            ph = str(e.get("password_hash", ""))
            if not ph.startswith("scrypt$"):
                raise UsersError(f"{path}: user {name!r} has no valid password_hash (use run_users.py)")
            users[name] = User(name, frozenset(roles), ph, bool(e.get("disabled", False)))
        return cls(users)

    def authenticate(self, name: str, password: str) -> User | None:
        """The user if name and password match and the account is enabled; always does one hash for equal timing."""
        user = self.users.get(name)
        ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
        return user if (user and ok and not user.disabled) else None


def require_users_for_team_instance(users_path: Path | None) -> None:
    """Fail closed: a team instance never serves its console without accounts."""
    from common.instance import instance_name
    if users_path is None and instance_name() != "default":
        raise UsersError(f"instance '{instance_name()}' has no users_file: refusing to serve the console without login")


def write_users(path: str | Path, entries: list[dict]) -> None:
    """Atomic rewrite with mode 600 (comments in the file are not kept)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("# Admin-owned. Made and changed with run_users.py; passwords are stored only as hashes.\n")
        yaml.safe_dump({"users": entries}, fh, sort_keys=False)
    os.replace(tmp, path)
