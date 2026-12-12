#!/usr/bin/env python3
"""Manage the team console accounts in users.yaml.

    ./run_users.py --file config/users.yaml add NAME --roles director,hr     (asks for the password twice)
    ./run_users.py --file config/users.yaml passwd NAME
    ./run_users.py --file config/users.yaml disable NAME     (a leaver: the account stays, login stops)
    ./run_users.py --file config/users.yaml enable NAME
    ./run_users.py --file config/users.yaml remove NAME
    ./run_users.py --file config/users.yaml list

Passwords are read from the terminal (or from the USERS_PASSWORD variable, for scripts), never from the command line.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

import yaml

from common.acl import ROLE_RE
from common.users import USERNAME_RE, UsersError, UsersFile, hash_password, write_users


def _entries(path: Path) -> list[dict]:
    if not path.exists():
        return []
    UsersFile.load(path)   # validates first, so a broken file is never silently rewritten
    return list(yaml.safe_load(path.read_text(encoding="utf-8")).get("users") or [])


def _password() -> str:
    if (p := os.environ.get("USERS_PASSWORD")):
        return p
    p1 = getpass.getpass("Password: ")
    if p1 != getpass.getpass("Again: "):
        raise UsersError("the two passwords differ")
    return p1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", required=True, help="path of users.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("name"); a.add_argument("--roles", required=True)
    for c in ("passwd", "disable", "enable", "remove"):
        sub.add_parser(c).add_argument("name")
    sub.add_parser("list")
    args = ap.parse_args(argv)
    path = Path(args.file)
    try:
        entries = _entries(path)
        by_name = {e["name"]: e for e in entries}
        if args.cmd == "list":
            for e in entries:
                print(f"{e['name']:<20} {','.join(e['roles']):<30} {'disabled' if e.get('disabled') else 'active'}")
            return 0
        if args.cmd == "add":
            if not USERNAME_RE.match(args.name):
                raise UsersError(f"user name must match {USERNAME_RE.pattern}")
            if args.name in by_name:
                raise UsersError(f"{args.name} already exists (use passwd)")
            roles = [r.strip() for r in args.roles.split(",") if r.strip()]
            if not roles or not all(ROLE_RE.match(r) for r in roles):
                raise UsersError("roles must be a comma-separated list of names like director,hr")
            entries.append({"name": args.name, "roles": roles, "password_hash": hash_password(_password())})
        else:
            if args.name not in by_name:
                raise UsersError(f"no such user: {args.name}")
            e = by_name[args.name]
            if args.cmd == "passwd":
                e["password_hash"] = hash_password(_password())
            elif args.cmd == "disable":
                e["disabled"] = True
            elif args.cmd == "enable":
                e.pop("disabled", None)
            elif args.cmd == "remove":
                entries.remove(e)
        write_users(path, entries)
        print(f"{args.cmd}: {args.name} done ({path})")
        return 0
    except UsersError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
