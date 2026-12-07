from __future__ import annotations

import argparse
import json
import sys

from forgepath.core.error_rules import evaluate_error_rules

from ._helpers import eprint, print_json


def add_errors_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("errors", help="Work with provider error rules")
    commands = parser.add_subparsers(dest="errors_command", required=True)
    simulate = commands.add_parser(
        "simulate", help="Evaluate a JSON object with rules and input fields from stdin",
    )
    simulate.set_defaults(func=cmd_simulate)


def cmd_simulate(_args: argparse.Namespace) -> int:
    try:
        request = json.load(sys.stdin)
        if not isinstance(request, dict) or "rules" not in request or "input" not in request:
            raise ValueError("Expected a JSON object with rules and input fields")
        result = evaluate_error_rules(request["rules"], request["input"])
    except ValueError as exc:
        eprint(f"error: {exc}")
        return 2
    print_json(result, indent=None)
    return 0
