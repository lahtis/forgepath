from __future__ import annotations

import argparse
from pathlib import Path

from forgepath.core.utils.env import get_env

from ._helpers import EXIT_CONFIG, EXIT_INTERRUPTED, eprint


def add_terminal_parsers(subparsers: argparse._SubParsersAction) -> None:
    for name, description in (
        ("status", "Show a snapshot of recent trace activity"),
        ("monitor", "Watch recent trace activity in an interactive terminal"),
    ):
        parser = subparsers.add_parser(name, help=description, description=description)
        parser.add_argument(
            "path", nargs="?", help="Trace JSONL file (default: FORGEPATH_TRACE_FILE)"
        )
        if name == "monitor":
            parser.add_argument("--repo", type=Path, help="Project directory for plan retries")
            parser.add_argument("--plan", help="Plan filename inside the project's docs/plans")
        parser.set_defaults(func=cmd_terminal, terminal_command=name)


def cmd_terminal(args: argparse.Namespace) -> int:
    raw_path = args.path if args.path is not None else get_env("FORGEPATH_TRACE_FILE").strip()
    if not raw_path:
        eprint("error: specify a trace JSONL path or set FORGEPATH_TRACE_FILE")
        return EXIT_CONFIG

    try:
        path = Path(raw_path).expanduser()
    except RuntimeError as exc:
        eprint(f"error: {exc}")
        return EXIT_CONFIG

    try:
        if args.terminal_command == "status":
            from forgepath.ui.terminal.status import run_status

            run_status(path)
        else:
            from forgepath.ui.terminal.monitor import TraceMonitor

            if (args.repo is None) != (args.plan is None):
                eprint("error: --repo and --plan must be provided together")
                return EXIT_CONFIG
            TraceMonitor(path, repo=args.repo, plan=args.plan).run()
    except ModuleNotFoundError as exc:
        if not exc.name or exc.name.partition(".")[0] not in {"rich", "textual"}:
            raise
        eprint("error: install terminal support with python -m pip install 'forgepath[terminal]'")
        return EXIT_CONFIG
    except OSError as exc:
        eprint(f"error: unable to read trace file {path}: {exc.strerror or exc}")
        return EXIT_CONFIG
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    return 0
