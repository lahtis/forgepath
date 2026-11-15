from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from coding_agent.core.config import (
    AgentConfig,
    CONFIG_FILENAME,
    default_config_dict,
    get_global_config_path,
    masked_config_dict,
    resolve_config_path,
    write_config_file,
)

from ._helpers import EXIT_CONFIG


def add_config_parser(subparsers: argparse._SubParsersAction) -> None:
    p_config = subparsers.add_parser("config", help="Manage coding-agent configuration")
    sub = p_config.add_subparsers(dest="config_command", required=True)

    p_path = sub.add_parser("path", help="Show configuration paths and resolved source")
    p_path.add_argument("--repo", type=str, default=".", help="Repository path for local resolution")
    p_path.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_path.set_defaults(func=cmd_path)

    p_show = sub.add_parser("show", help="Show effective configuration (secrets masked)")
    p_show.add_argument("--repo", type=str, default=".", help="Repository path for resolution")
    p_show.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_show.add_argument("--json", action="store_true", help="Output as JSON")
    p_show.set_defaults(func=cmd_show)

    p_validate = sub.add_parser("validate", help="Validate resolved configuration")
    p_validate.add_argument("--repo", type=str, default=".", help="Repository path for resolution")
    p_validate.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_validate.set_defaults(func=cmd_validate)

    p_init = sub.add_parser("init", help="Create a starter config.toml")
    target = p_init.add_mutually_exclusive_group()
    target.add_argument("--global", dest="global_", action="store_true", help="Write to global XDG config path")
    target.add_argument("--repo", type=str, default=None, help="Write to <repo>/config.toml")
    target.add_argument("--path", type=str, default=None, help="Write to an explicit path")
    p_init.add_argument("--force", action="store_true", help="Overwrite if file exists")
    p_init.set_defaults(func=cmd_init)


def _resolve(args: argparse.Namespace):
    repo = getattr(args, "repo", ".") or "."
    return resolve_config_path(getattr(args, "config", None), repo_path=Path(repo).resolve())


def cmd_path(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    global_path = get_global_config_path()
    cwd_path = (Path.cwd() / CONFIG_FILENAME).resolve()
    repo_path = (Path(getattr(args, "repo", ".") or ".").resolve() / CONFIG_FILENAME)
    print(f"cwd:      {cwd_path}")
    print(f"repo:     {repo_path}")
    print(f"global:   {global_path}")
    print(f"resolved: {resolved.path} (source={resolved.source})")
    if getattr(args, "config", None):
        print(f"explicit: {getattr(args, 'config')}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        AgentConfig.load(resolved.path)
    except Exception as e:
        print(f"invalid: {resolved.path} ({resolved.source}): {e}", file=sys.stderr)
        return EXIT_CONFIG
    print(f"valid: {resolved.path} (source={resolved.source})")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        print(f"error: failed to load {resolved.path} ({resolved.source}): {e}", file=sys.stderr)
        return EXIT_CONFIG
    effective = masked_config_dict(cfg)
    payload = {"source": resolved.source, "path": str(resolved.path), "config": effective}
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"# Effective configuration (source={resolved.source}, path={resolved.path})")
    # simple readable output
    for section in ("providers", "roles", "agent"):
        print(f"[{section}]")
        val = effective.get(section)
        print(json.dumps(val, ensure_ascii=False, indent=2))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    if getattr(args, "global_", False):
        target = get_global_config_path()
    elif getattr(args, "path", None):
        target = Path(args.path)
        if not target.is_absolute():
            target = Path.cwd() / target
    elif getattr(args, "repo", None):
        target = Path(args.repo).resolve() / CONFIG_FILENAME
    else:
        target = Path.cwd() / CONFIG_FILENAME
    target = target.resolve()
    if target.exists() and not getattr(args, "force", False):
        print(f"error: config already exists: {target} (use --force to overwrite)", file=sys.stderr)
        return EXIT_CONFIG
    try:
        write_config_file(target, default_config_dict())
    except Exception as e:
        print(f"error: failed to write config {target}: {e}", file=sys.stderr)
        return EXIT_CONFIG
    print(f"created: {target}")
    return 0
