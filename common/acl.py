"""Access labels for team_rag (phase 2): which roles may see which source file.

Source of the labels (decision 2026-12-11): option A, one admin-owned ``acl.yaml`` with path rules.
The rest of the system asks a *label source* ``roles_for(rel_path) -> frozenset[str]``; today the only
source is ``AclFile``. Other sources (per-folder files, unix groups, permissions imported from Google
Drive or Dropbox, option G) can be added later behind the same call, and ``combine`` lets them only
**narrow** what the central file allows, never widen it.

acl.yaml::

    roles: [director, hr, finance, it, project, sales, intern]   # optional list; if present, unknown roles are errors
    rules:
      - {path: "hr/**",       roles: [hr, director]}
      - {path: "projects/**", roles: [project, sales, director]}
      - {path: "projects/acme/contract*", roles: [director]}      # most specific rule wins
    default: []                                                   # no matching rule: nobody

Matching (all fail closed):
  * ``rel_path`` is relative to the source root, uses ``/``, and may not contain ``..`` or start with ``/``;
  * ``*`` matches within one path segment, ``?`` one character, ``**/`` any number of leading segments (also none)
    and a trailing ``/**`` anything inside that folder (the folder name alone is not inside it);
  * the most specific matching rule wins (more literal segments, then more literal characters); two matching
    rules of equal specificity give the **intersection** of their roles;
  * ``default`` applies to a file no rule matches (an empty list means nobody sees it);
  * role names are lower case ``[a-z][a-z0-9-]*``; a malformed file raises ``AclError`` and nothing is labelled.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Protocol

import yaml

ROLE_RE = re.compile(r"^[a-z][a-z0-9-]*$")   # no "_" (a LIKE wildcard) and no quotes: safe inside SQL filters


class AclError(ValueError):
    pass


class LabelSource(Protocol):
    def roles_for(self, rel_path: str) -> frozenset[str]: ...


def _check_role(role: object, where: str, known: frozenset[str] | None) -> str:
    if not isinstance(role, str) or not ROLE_RE.match(role):
        raise AclError(f"{where}: bad role name {role!r} (lower case letters, digits and '-')")
    if known is not None and role not in known:
        raise AclError(f"{where}: role {role!r} is not in the declared role list")
    return role


def _roles(value: object, where: str, known: frozenset[str] | None) -> frozenset[str]:
    if not isinstance(value, list):
        raise AclError(f"{where}: roles must be a list")
    return frozenset(_check_role(r, where, known) for r in value)


def normalize_rel_path(rel_path: str) -> str:
    p = rel_path.replace("\\", "/")
    if not p or p.startswith("/") or any(seg in ("", ".", "..") for seg in p.split("/")):
        raise AclError(f"bad relative path {rel_path!r}")
    return p


def _compile(pattern: str) -> re.Pattern[str]:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:[^/]+/)*"); i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out.append("/.+"); i += 3
        elif pattern.startswith("**", i):
            raise AclError(f"'**' must be a whole path segment: {pattern!r}")
        elif pattern[i] == "*":
            out.append("[^/]*"); i += 1
        elif pattern[i] == "?":
            out.append("[^/]"); i += 1
        else:
            out.append(re.escape(pattern[i])); i += 1
    return re.compile("^" + "".join(out) + "$")


def _specificity(pattern: str) -> tuple[int, int]:
    segs = [s for s in pattern.split("/") if s not in ("**",)]
    literal_segments = sum(1 for s in segs if not any(c in s for c in "*?"))
    literal_chars = sum(len(re.sub(r"[*?]", "", s)) for s in segs)
    return literal_segments, literal_chars


class AclFile:
    def __init__(self, rules: list[tuple[str, frozenset[str]]], default: frozenset[str], digest: str,
                 known_roles: frozenset[str] | None = None):
        self.known_roles = known_roles    # the declared 'roles:' list, if any
        self._rules = [(pat, _compile(pat), _specificity(pat), roles) for pat, roles in rules]
        self.default = default
        self.digest = digest          # changes whenever the file changes: ingest re-labels when it differs

    @classmethod
    def load(cls, path: str | Path) -> "AclFile":
        text = Path(path).read_text(encoding="utf-8")
        try:
            raw = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise AclError(f"{path}: not valid YAML: {exc}") from None
        if not isinstance(raw, dict) or "rules" not in raw:
            raise AclError(f"{path}: expected a mapping with a 'rules' list")
        unknown = set(raw) - {"roles", "rules", "default"}
        if unknown:
            raise AclError(f"{path}: unknown keys {sorted(unknown)}")
        known = None
        if "roles" in raw:
            known = _roles(raw["roles"], "roles", None)
        rules: list[tuple[str, frozenset[str]]] = []
        seen: set[str] = set()
        if not isinstance(raw["rules"], list):
            raise AclError(f"{path}: 'rules' must be a list")
        for n, rule in enumerate(raw["rules"], 1):
            where = f"rule {n}"
            if not isinstance(rule, dict) or set(rule) != {"path", "roles"} or not isinstance(rule["path"], str):
                raise AclError(f"{where}: expected exactly 'path' and 'roles'")
            pat = rule["path"].strip("/")
            if not pat or ".." in pat.split("/") or rule["path"].startswith("/"):
                raise AclError(f"{where}: bad path pattern {rule['path']!r}")
            if pat in seen:
                raise AclError(f"{where}: duplicate path pattern {pat!r}")
            seen.add(pat)
            _compile(pat)
            rules.append((pat, _roles(rule["roles"], where, known)))
        default = _roles(raw.get("default", []), "default", known)
        return cls(rules, default, hashlib.sha256(text.encode("utf-8")).hexdigest(), known)

    def roles_for(self, rel_path: str) -> frozenset[str]:
        p = normalize_rel_path(rel_path)
        hits = [(spec, roles) for _pat, rx, spec, roles in self._rules if rx.match(p)]
        if not hits:
            return self.default
        best = max(spec for spec, _ in hits)
        top = [roles for spec, roles in hits if spec == best]
        result = top[0]
        for roles in top[1:]:
            result = result & roles           # equal specificity: the narrower answer
        return result


def combine(*sources: LabelSource) -> LabelSource:
    """Several sources, all of which must allow a role (intersection): extra sources can only narrow."""
    class _Combined:
        def roles_for(self, rel_path: str) -> frozenset[str]:
            result: frozenset[str] | None = None
            for s in sources:
                r = s.roles_for(rel_path)
                result = r if result is None else result & r
            return result if result is not None else frozenset()
    return _Combined()


def visible(allowed: frozenset[str], caller_roles: frozenset[str]) -> bool:
    """A user holds several roles; a file is visible when the two sets intersect. No roles or no labels: not visible."""
    return bool(allowed & caller_roles)


# --- storing and filtering by roles ----------------------------------------------------------

def encode_roles(roles: frozenset[str]) -> str:
    """Stored form on a chunk: ``|a|b|`` (sorted); no roles is the empty string (visible to nobody)."""
    return "|" + "|".join(sorted(roles)) + "|" if roles else ""


def decode_roles(stored: str | None) -> frozenset[str]:
    return frozenset(r for r in (stored or "").split("|") if r)


def role_filter_sql(caller_roles: frozenset[str], column: str = "roles") -> str:
    """SQL condition (SQLite and LanceDB/DataFusion) true for chunks that carry any of the caller's roles.
    Role names are validated here, so they cannot carry quotes or wildcards; no roles means no rows."""
    for r in caller_roles:
        if not isinstance(r, str) or not ROLE_RE.match(r):
            raise AclError(f"bad caller role {r!r}")
    if not caller_roles:
        return "1 = 0"
    return "(" + " OR ".join(f"{column} LIKE '%|{r}|%'" for r in sorted(caller_roles)) + ")"


def resolve_acl_path(raw: dict, config_path: str | Path) -> Path | None:
    """``ACL_FILE`` (environment) wins; else the config's ``acl_file`` (relative to the config file's directory)."""
    env = os.environ.get("ACL_FILE", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if raw.get("acl_file"):
        return (Path(config_path).resolve().parent / Path(raw["acl_file"]).expanduser()).resolve()
    return None


def require_acl_for_team_instance(acl_path: Path | None) -> None:
    """Fail closed: any instance other than the original single-user one must have an ACL."""
    from common.instance import instance_name
    if acl_path is None and instance_name() != "default":
        raise AclError(f"instance '{instance_name()}' has no acl_file (or ACL_FILE): refusing to run without access labels")
