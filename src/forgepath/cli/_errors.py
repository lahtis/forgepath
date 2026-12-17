from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from forgepath.core.config import AgentConfig, get_global_config_path, resolve_config_path
from forgepath.core.error_rules import evaluate_error_rules
from forgepath.core.redaction import redact_mapping
from forgepath.core.utils.safe_local_http import LOOPBACK_HOSTS

from ._helpers import eprint, print_json


def add_errors_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("errors", help="Work with provider error rules")
    commands = parser.add_subparsers(dest="errors_command", required=True)
    simulate = commands.add_parser(
        "simulate", help="Evaluate a JSON object with rules and input fields from stdin",
    )
    simulate.set_defaults(func=cmd_simulate)
    archive = commands.add_parser(
        "archive", help="Record, list, replay or compare normalized simulation events (JSON on stdin)",
    )
    archive.add_argument("--db", type=Path, help="Override the local simulation archive path")
    archive.set_defaults(func=cmd_archive)
    chain = commands.add_parser(
        "chain", help="Simulate scripted routing failures and retries on a virtual clock",
    )
    chain.add_argument("scenario", type=Path, nargs="?", help="Scenario JSON file (default: stdin)")
    chain.set_defaults(func=cmd_chain)


    profiles = commands.add_parser(
        "profiles", help="List configured providers and API modes as JSON",
    )
    profiles.add_argument("--config", help="Explicit configuration file")
    profiles.add_argument(
        "--prefer-global", action="store_true", help="Prefer the global config when no path is specified",
    )
    resolve = commands.add_parser(
        "resolve", help="Show the effective error policy and the origin of its settings",
    )
    resolve.add_argument("endpoint", help="Configured provider endpoint identifier")
    resolve.add_argument("--config", help="Explicit configuration file")
    resolve.add_argument("--repo", help="Repository used to resolve the config file")
    resolve.set_defaults(func=cmd_resolve)


def cmd_resolve(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve() if args.repo else Path.cwd()
    try:
        config_path = resolve_config_path(args.config, repo_path=repo, cwd=Path.cwd()).path
        config = AgentConfig.load(config_path, read_dotenv=False)
    except (OSError, ValueError) as exc:
        eprint(f"error: {exc}")
        return 2
    policy = config.provider_error_policies.get(args.endpoint)
    if policy is None or policy.resolution is None:
        eprint(f"error: no error policy is configured for endpoint {args.endpoint!r}")
        return 2
    resolved = policy.resolution.describe()
    print_json(redact_mapping(
        {"endpoint": args.endpoint, "provider": policy.provider, **resolved},
        max_depth=16, max_list=10000, redact_secrets_in_strings=True,
    ))
    return 0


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


def cmd_archive(args: argparse.Namespace) -> int:
    import sqlite3

    from forgepath.core.simulation_archive import MAX_RECORD_BYTES, archive_request

    try:
        payload = sys.stdin.buffer.read(2 * MAX_RECORD_BYTES + 1)
        if len(payload) > 2 * MAX_RECORD_BYTES:
            raise ValueError("Simulation archive request is too large")
        report = archive_request(json.loads(payload), path=args.db)
    except (OSError, ValueError, RecursionError, sqlite3.Error) as exc:
        eprint(f"error: {exc}")
        return 2
    print_json(report)
    return 0


def cmd_chain(args: argparse.Namespace) -> int:
    from forgepath.core.routing_simulation import MAX_SCENARIO_BYTES, simulate_routing

    try:
        if args.scenario is None:
            payload = sys.stdin.buffer.read(MAX_SCENARIO_BYTES + 1)
        else:
            with args.scenario.open("rb") as source:
                payload = source.read(MAX_SCENARIO_BYTES + 1)
        if len(payload) > MAX_SCENARIO_BYTES:
            raise ValueError("Routing scenario is too large")
        report = simulate_routing(json.loads(payload))
    except (OSError, ValueError, RecursionError) as exc:
        eprint(f"error: {exc}")
        return 2
    print_json(report)
    return 0


def cmd_profiles(args: argparse.Namespace) -> int:
    config_path = args.config
    if not config_path and args.prefer_global:
        global_config = get_global_config_path()
        if global_config.is_file():
            config_path = str(global_config)
    resolved = resolve_config_path(config_path, repo_path=Path.cwd())
    try:
        config = AgentConfig.load(resolved.path, read_dotenv=False)
    except (OSError, ValueError):
        eprint(f"error: could not load provider profiles from {resolved.path}")
        return 2

    roles_by_provider: dict[str, list[str]] = {name: [] for name in config.providers}
    for role, chain in config.role_chains.items():
        if config.is_role_enabled(role):
            for provider in dict.fromkeys(chain):
                roles_by_provider[provider].append(role)

    def deployment(url: str, tier: str) -> str:
        if tier == "local":
            return "Local"
        try:
            hostname = urlsplit(url).hostname
        except ValueError:
            return "Unknown"
        return "Local" if hostname in LOOPBACK_HOSTS or hostname in config.lan_allowlist else "Remote"

    profiles = [
        {
            "id": name,
            "models": [provider.model],
            "roles": roles_by_provider[name],
            "api_mode": "Ollama native" if provider.num_ctx is not None else "OpenAI-compatible",
            "error_policy": provider.error_policy,
            "pool_node": False,
            "deployment": deployment(provider.base_url, provider.tier),
        }
        for name, provider in config.providers.items()
    ]
    profiles.extend(
        {
            "id": name,
            "models": node.models,
            "roles": [],
            "api_mode": "OpenAI-compatible",
            "error_policy": "",
            "pool_node": True,
            "deployment": deployment(node.endpoint, node.tier),
        }
        for name, node in config.nodes.items()
    )
    print_json({"path": str(resolved.path), "profiles": profiles})
    return 0
