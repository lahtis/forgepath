from __future__ import annotations

import argparse
import json
import sys

from forgepath.core.router_templates import prepare_router_template

from ._helpers import eprint, print_json


def add_routers_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("routers", help="Prepare provider templates for testing")
    commands = parser.add_subparsers(dest="routers_command", required=True)
    prepare = commands.add_parser(
        "prepare", help="Preview or confirm a test configuration using a JSON request on stdin",
    )
    prepare.set_defaults(func=cmd_prepare)


def cmd_prepare(_args: argparse.Namespace) -> int:
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict):
            raise ValueError("Expected a JSON object")
        result = prepare_router_template(request)
    except (OSError, ValueError, TypeError) as exc:
        eprint(f"error: {exc}")
        return 2
    print_json(result, indent=None)
    return 0
