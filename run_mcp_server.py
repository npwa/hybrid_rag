#!/usr/bin/env python3
"""Step 5 access point 3 — MCP server for OpenClaw.

Unlike run_server.py (Open WebUI, local to this machine), this binds to the LAN
interface by default (config: mcp_host, default 0.0.0.0) since OpenClaw runs on a
separate VM (bot-vm) and needs to reach this over the network.

Usage:
    ./run_mcp_server.py [--config config/query_config.yaml]

Add to OpenClaw's config (bot-vm) once running:
    mcp: {
      servers: {
        "hybrid-rag": {
          url: "http://<this-desktop-LAN-IP>:8200/mcp",
          transport: "streamable-http",
          headers: { Authorization: "Bearer <token from config/mcp_tokens.txt>" },
          enabled: true,
        },
      },
    }
"""
from __future__ import annotations

import argparse
import sys

import uvicorn

from query.config import QueryConfig
from query.logging_setup import setup_query_logging
from common.acl import AclFile
from query.mcp_auth import BearerAuthMiddleware, TokenConfigError, check_bind, load_tokens, validate_tokens_for_labels
from query.mcp_server import create_mcp_server
from common.acl import AclError
from common.instance import InstanceError, check_instance


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default="config/query_config.yaml", help="Path to query_config.yaml")
    args = parser.parse_args()

    try:
        config = QueryConfig.load(args.config)
    except AclError as exc:
        print(f"not started: {exc}", file=sys.stderr)
        return 2
    try:
        check_instance(config.working_dir)
    except InstanceError as exc:
        print(f"not started: {exc}", file=sys.stderr)
        return 2
    try:
        tokens = load_tokens(config.mcp_token_file) if config.mcp_token_file else None
        check_bind(config.mcp_host, tokens)
        acl = AclFile.load(config.acl_file) if config.acl_file else None
        validate_tokens_for_labels(tokens, acl.known_roles if acl else None, acl is not None)
    except (TokenConfigError, AclError) as exc:
        print(f"MCP server not started: {exc}", file=sys.stderr)
        return 2
    log_path = setup_query_logging(config.logs_dir)
    print(f"Log: {log_path}")
    print(f"MCP server listening on http://{config.mcp_host}:{config.mcp_port}/mcp "
          f"({'bearer token required' if tokens else 'NO authentication, loopback only'})")

    app = create_mcp_server(config).streamable_http_app(host=config.mcp_host)
    if tokens:
        app = BearerAuthMiddleware(app, tokens)
    uvicorn.run(app, host=config.mcp_host, port=config.mcp_port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
