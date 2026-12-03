from __future__ import annotations

import argparse
from pathlib import Path

from forgepath.core.config import AgentConfig, resolve_config_path
from forgepath.core.mcp.client import McpClientError
from forgepath.core.mcp.integration import _get_connection
from forgepath.core.mcp.manager import McpConnectionManager
from forgepath.core.mcp.oauth import login
from forgepath.core.utils import SafeHTTPError

from ._helpers import EXIT_CONFIG, EXIT_INTERRUPTED, eprint, print_json, scrub_cli_text


def add_mcp_parser(subparsers: argparse._SubParsersAction) -> None:
    mcp = subparsers.add_parser("mcp", help="Authenticate to and inspect configured MCP servers")
    commands = mcp.add_subparsers(dest="mcp_command", required=True)
    auth = commands.add_parser("login", help="Authorize an HTTP MCP server with OAuth PKCE")
    auth.add_argument("--no-browser", action="store_true", help="Print the authorization URL without opening it")
    tools = commands.add_parser("tools", help="List server tool schemas without calling tools")
    for parser in (auth, tools):
        parser.add_argument("server", help="Server name from [mcp.servers]")
        parser.add_argument("--repo", type=Path, default=Path("."), help="Repository used to resolve configuration")
        parser.add_argument("--config", help="Explicit configuration file")
        parser.set_defaults(func=cmd_mcp)


def cmd_mcp(args: argparse.Namespace) -> int:
    resolved = resolve_config_path(args.config, repo_path=args.repo.resolve())
    try:
        cfg = AgentConfig.load(resolved.path)
        server = cfg.mcp.servers.get(args.server)
        if not cfg.mcp.enabled or cfg.mcp.loading_strategy == "disabled" or not server or not server.enabled:
            raise McpClientError("Enable the named MCP server and [mcp] in the selected configuration")
        if args.mcp_command == "login":
            if server.transport != "streamable-http" or not server.oauth:
                raise McpClientError("MCP login requires a streamable-http server with oauth = true")
            login(server, lambda url: print(scrub_cli_text(url), flush=True), open_browser=not args.no_browser)
            print("MCP OAuth login complete.")
        else:
            manager = McpConnectionManager()
            try:
                client = _get_connection(manager, args.server, server, 30, float(cfg.mcp.idle_timeout))
                tools = client.list_tools()
                print_json([
                    {
                        "name": item.name, "read_only": item.read_only_hint is True,
                        "allowed": item.name in server.allowed_tools, "input_schema": item.input_schema,
                    }
                    for item in tools
                ])
            finally:
                manager.close_all()
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    except (McpClientError, SafeHTTPError, OSError, ValueError) as exc:
        eprint(f"error: {exc}")
        return EXIT_CONFIG
    return 0
