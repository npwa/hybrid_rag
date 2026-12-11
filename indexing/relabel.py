"""Re-label chunks when acl.yaml changes (phase 2, rule 8 of Doc/secondary_rag.md section 3).

The manifest's ``chunks.roles`` is the source of truth; the LanceDB ``roles`` column is a copy used to filter
the dense search before ranking. A change to ``acl.yaml`` (or a moved file) takes effect on the next index run:
every live chunk's labels are recomputed from its path and, where they differ, updated in both stores.
Removing a role therefore takes effect on the next run, not at the next re-ingest of the file.
"""
from __future__ import annotations

import logging

from common.acl import AclError, AclFile, encode_roles
from ingest.manifest import Manifest
from indexing.vector_store import has_roles_column, relabel_path

log = logging.getLogger("index")


def relabel(acl: AclFile, manifest: Manifest, tbl) -> dict:
    if not has_roles_column(tbl):
        raise RuntimeError("the vector table has no 'roles' column: this index was built without access labels; "
                           "rebuild it (delete the LanceDB directory and the manifest's chunks, then re-run the steps)")
    changed_paths = 0
    cur = manifest.conn.execute(
        "SELECT DISTINCT rel_path, roles FROM chunks WHERE embedding_status != 'deleted'")
    for row in cur.fetchall():
        rel_path, old = row["rel_path"], row["roles"]
        try:
            new = encode_roles(acl.roles_for(rel_path or ""))
        except AclError:
            new = ""                                  # an unparseable path is visible to nobody
        if new == old:
            continue
        manifest.conn.execute(
            "UPDATE chunks SET roles = ? WHERE rel_path = ? AND embedding_status != 'deleted'", (new, rel_path))
        relabel_path(tbl, rel_path or "", new)
        changed_paths += 1
        log.info("RELABEL %s: %r -> %r", rel_path, old, new)
    manifest.commit()
    return {"relabelled_paths": changed_paths}
