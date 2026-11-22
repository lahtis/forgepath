from __future__ import annotations

import argparse
import sys

from coding_agent.core.config import load_global_dotenv

from ._config import add_config_parser
from ._hardware import add_hardware_parser
from ._providers import add_providers_parser
from ._run import add_run_arguments, build_run_parser, run_with_args
from ._trace import add_trace_parser


def build_parser() -> argparse.ArgumentParser:
    """Build parser for the default run command (backward compatible)."""
    return build_run_parser()


def build_config_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="coding-agent config", description="Manage coding-agent configuration")
    sub = parser.add_subparsers(dest="config_command", required=True)
    add_config_parser(
        type("_P", (), {"add_parser": lambda self, *a, **k: sub.add_parser(*a, **k)})()  # not used
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        load_global_dotenv()
    except Exception:
        pass
    # Dispatch subcommands while preserving legacy run CLI.
    if argv and argv[0] in {"config", "trace", "hardware", "providers"}:
        parser = argparse.ArgumentParser(prog="coding-agent", description="Local Git coding agent")
        subparsers = parser.add_subparsers(dest="command", required=True)
        add_config_parser(subparsers)
        add_hardware_parser(subparsers)
        add_providers_parser(subparsers)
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
