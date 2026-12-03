from __future__ import annotations

import argparse
from pathlib import Path

from forgepath.core.config import AgentConfig, resolve_config_path
from forgepath.core.skills import SkillRegistry

from ._helpers import EXIT_CONFIG, eprint, print_json, scrub_cli_text


def add_skills_parser(subparsers: argparse._SubParsersAction) -> None:
    skills = subparsers.add_parser("skills", help="Inspect local Agent Skills")
    commands = skills.add_subparsers(dest="skills_command", required=True)
    listing = commands.add_parser("list", help="List skill metadata without loading instructions")
    listing.add_argument("--repo", default=".", help="Repository path for configuration resolution")
    listing.add_argument("--config", help="Explicit config path")
    listing.add_argument("--json", action="store_true", help="Output as JSON")
    listing.set_defaults(func=cmd_list)


def cmd_list(args: argparse.Namespace) -> int:
    resolved = resolve_config_path(args.config, repo_path=Path(args.repo).resolve())
    try:
        cfg = AgentConfig.load(resolved.path, read_dotenv=False)
        directory = cfg.skills.resolve_directory(resolved.path.parent)
        registry = SkillRegistry.discover(directory)
    except (OSError, RuntimeError, ValueError) as exc:
        eprint(f"error: {exc}")
        return EXIT_CONFIG

    skills = [
        {
            "name": item.name,
            "description": item.description,
            "path": str(item.path),
            "roles": [role for role, names in cfg.skills.roles.items() if item.name in names],
        }
        for item in registry.skills.values()
    ]
    if args.json:
        print_json({
            "directory": str(directory) if directory is not None else None,
            "skills": skills, "errors": registry.errors,
        })
    else:
        if not skills:
            print("No skills discovered." if directory is not None else "No skills.directory configured.")
        for item in skills:
            roles = ", ".join(item["roles"]) or "unassigned"
            summary = " ".join(item["description"].split())
            print(scrub_cli_text("".join(
                ch for ch in f"{item['name']} [{roles}]  {summary}  ({item['path']})" if ch.isprintable()
            )))
        for error in registry.errors.values():
            eprint("warning: " + "".join(ch for ch in error if ch.isprintable()))
    return 0
