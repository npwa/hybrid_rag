"""Instance identity for team_rag: one working directory belongs to exactly one instance.

* ``INSTANCE_DIR`` (environment) overrides ``working_dir`` in every config, so one checkout can serve
  several instances, each with its own directory and its own copy of the config. Without it the
  config's ``working_dir`` is used, exactly as before.
* ``INSTANCE_NAME`` (environment, default ``default``) names the instance. The first writer stores the
  name in ``<working_dir>/.instance``; any process that later runs with another name against the same
  directory is refused. This catches two customers' configs that point at one directory.
  Writers (ingest, chunk, index) claim the directory; readers (query, MCP, console) only check, so the
  read-only console never writes.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

MARKER = ".instance"


class InstanceError(RuntimeError):
    pass


def resolve_working_dir(configured: str | Path) -> Path:
    """``INSTANCE_DIR`` wins over the configured ``working_dir``."""
    override = os.environ.get("INSTANCE_DIR", "").strip()
    return Path(override or configured).expanduser().resolve()


def instance_name() -> str:
    return os.environ.get("INSTANCE_NAME", "").strip() or "default"


def _stored_name(working_dir: Path) -> str | None:
    marker = working_dir / MARKER
    if not marker.exists():
        return None
    try:
        return str(json.loads(marker.read_text(encoding="utf-8"))["name"])
    except (OSError, ValueError, KeyError, TypeError):
        raise InstanceError(f"{marker} is unreadable; refusing to use this directory") from None


def check_instance(working_dir: Path, name: str | None = None) -> None:
    """Refuse a directory that another instance owns. Writes nothing."""
    name = name or instance_name()
    stored = _stored_name(working_dir)
    if stored is not None and stored != name:
        raise InstanceError(
            f"{working_dir} belongs to instance '{stored}', but this process is instance '{name}'; "
            "two instances must not share a working directory")


def claim_instance(working_dir: Path, name: str | None = None) -> None:
    """Check, then record the owner on first use."""
    name = name or instance_name()
    check_instance(working_dir, name)
    marker = working_dir / MARKER
    if not marker.exists():
        working_dir.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"name": name, "created": datetime.now(timezone.utc).isoformat()}) + "\n",
                          encoding="utf-8")
