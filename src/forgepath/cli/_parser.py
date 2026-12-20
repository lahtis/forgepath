from __future__ import annotations

import argparse
import os
import sys

from forgepath.core.config import load_global_dotenv

from ._analyze import add_analyze_parser
from ._api_budgets import add_budget_parser
from ._audit import add_audit_parser
from ._config import add_config_parser
from ._errors import add_errors_parser
from ._graph import add_graph_parser
from ._hardware import add_hardware_parser
from ._mcp import add_mcp_parser
from ._providers import add_providers_parser
from ._routers import add_routers_parser
from ._run import build_run_parser, run_with_args
from ._skills import add_skills_parser
from ._terminal import add_terminal_parsers
from ._trace import add_trace_parser


def build_parser() -> argparse.ArgumentParser:
    """Build parser for the default run command (backward compatible)."""
    return build_run_parser()


def build_config_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forgepath config", description="Manage forgepath configuration")
    sub = parser.add_subparsers(dest="config_command", required=True)
    add_config_parser(
        type("_P", (), {"add_parser": lambda self, *a, **k: sub.add_parser(*a, **k)})()  # not used
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else ""
    if command not in {"api-budgets", "audit", "analyze", "errors", "graph", "routers", "skills", "status", "monitor"}:
        try:
            load_dotenv = os.environ.get("FORGEPATH_LOAD_DOTENV", "1").strip().lower() not in {"0", "false", "no", "off"}
            if load_dotenv:
                load_global_dotenv()
        except Exception:
            pass
    # Dispatch subcommands while preserving legacy run CLI.
    if command in {"api-budgets", "audit", "analyze", "config", "errors", "graph", "trace", "hardware", "mcp", "providers", "routers", "skills", "status", "monitor"}:
        parser = argparse.ArgumentParser(prog="forgepath", description="Local Git coding agent")
        subparsers = parser.add_subparsers(dest="command", required=True)
        add_analyze_parser(subparsers)
        add_audit_parser(subparsers)
        add_budget_parser(subparsers)
        add_config_parser(subparsers)
        add_errors_parser(subparsers)
        add_graph_parser(subparsers)
        add_hardware_parser(subparsers)
        add_mcp_parser(subparsers)
        add_providers_parser(subparsers)
        add_routers_parser(subparsers)
        add_skills_parser(subparsers)
        add_terminal_parsers(subparsers)
        add_trace_parser(subparsers)
        args = parser.parse_args(argv)
        func = getattr(args, "func", None)
        if func is None:
            parser.print_help()
            return 2
        return int(func(args))

    parser = build_parser()
    args = parser.parse_args(argv)
    return run_with_args(args)
