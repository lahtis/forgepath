from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from coding_agent.core.audit import audit_log_from_config
from coding_agent.core.config import AgentConfig, resolve_config_path
from coding_agent.core.engine import AgentEvent, CodingAgentEngine
from coding_agent.core.router import ModelRouter

from ._helpers import EXIT_AGENT, EXIT_CONFIG, EXIT_INTERRUPTED, EXIT_REPO, emit_json_event, save_diff, setup_logging

logger = logging.getLogger("coding_agent")


def add_run_arguments(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    parser.add_argument(
        "prompt",
        nargs="?",
        type=str,
        help="Task or instruction for the agent (or read from stdin when piped)",
    )
    parser.add_argument("--repo", type=str, default=".", help="Path to a Git repository (default: .)")
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help=(
            "Path to config.toml (default: ./config.toml, <repo>/config.toml, "
            "or global XDG config)"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate a plan and proposed diff without creating a branch or applying changes",
    )
    parser.add_argument(
        "--no-branch",
        action="store_true",
        help="Do not automatically create/switch to an agent branch before applying changes",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show more detailed logging (debug)",
    )
    parser.add_argument(
        "--save-diff",
        type=str,
        default=None,
        help="Save the latest generated/proposed diff to the given file",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output agent events as JSON Lines (one JSON object per event) to stdout",
    )
    parser.add_argument(
        "--tool-loop",
        action="store_true",
        help="Use experimental tool-calling loop (opt-in, J2 path) instead of diff-only flow",
    )
    parser.add_argument(
        "--orchestrate",
        action="store_true",
        help="Use role-based orchestrator (J5 skeleton: planner/coder/reviewer) for diff workflow",
    )
    parser.add_argument(
        "--audit-log",
        type=str,
        default=None,
        help="Append audit events (tool calls/mutations/apply/branch) as JSONL to this file",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Ask for confirmation before applying git diff (interactive mode only; dry-run skips prompt)",
    )
    parser.add_argument(
        "--edit-mode",
        action="store_true",
        help="Use targeted edit-mode (JSON edits to existing files) instead of unified diff in orchestrated diff workflow. Requires clean working tree for apply. Opt-in.",
    )
    return parser


def build_run_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coding-agent",
        description="Local Git coding agent (OpenAI-compatible endpoints, config.toml)",
    )
    return add_run_arguments(parser)


def run_with_args(args: argparse.Namespace) -> int:
    setup_logging(getattr(args, "verbose", False))

    if getattr(args, "confirm", False):
        if getattr(args, "json", False):
            msg = "error: --confirm cannot be combined with --json"
            print(msg, file=sys.stderr)
            return EXIT_CONFIG
        if not sys.stdin.isatty():
            msg = "error: --confirm requires an interactive terminal"
            print(msg, file=sys.stderr)
            return EXIT_CONFIG

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        msg = f"Error: {repo_path} is not a Git repository."
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            print(msg, file=sys.stderr)
        return EXIT_REPO

    resolved_config = resolve_config_path(args.config, repo_path=repo_path)
    config_path = resolved_config.path
    logger.debug("Resolved configuration: %s (source=%s)", config_path, resolved_config.source)
    try:
        config = AgentConfig.load(config_path)
    except Exception as e:
        msg = f"Error loading configuration ({config_path}): {e}"
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            print(msg, file=sys.stderr)
        return EXIT_CONFIG

    prompt = args.prompt
    if (prompt is None or prompt == "-") and not sys.stdin.isatty():
        prompt = sys.stdin.read().strip()
    if not prompt:
        msg = "Error: prompt is required (argument or stdin)."
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            print(msg, file=sys.stderr)
        return EXIT_CONFIG

    router = ModelRouter.from_config(config)
    audit_log = audit_log_from_config(config, cli_path=getattr(args, "audit_log", None))
    engine = CodingAgentEngine(repo_path, router, config=config, audit_log=audit_log, confirm=bool(getattr(args, "confirm", False)))

    tool_loop = bool(getattr(args, "tool_loop", False) or getattr(config, "tool_loop_default", False))
    orchestrate = bool(getattr(args, "orchestrate", False))

    if not args.json:
        print("=== Coding agent running ===")
        print(f"Repository:   {repo_path}")
        print(f"Configuration:{config_path} ({resolved_config.source})")
        print(f"Task:         {prompt}")
        if args.dry_run:
            print("Mode:         dry-run (no working tree changes)")
        elif args.no_branch:
            print("Mode:         apply without automatic agent branch")
        if orchestrate:
            mode = "edit-mode" if getattr(args, "edit_mode", False) else "diff"
            print(f"Engine:       orchestrator (J5 role-based {mode} workflow)")
        elif tool_loop:
            print("Engine:       tool-loop (experimental)")
        print()

    last_diff: str | None = None
    try:
        if orchestrate and not tool_loop:
            from coding_agent.core.orchestrator import orchestrate_diff_task

            def _run_orchestrated():
                emitted: list[AgentEvent] = []

                def on_event(typ: str, message: str, data: str = ""):
                    emitted.append(AgentEvent(typ, message, data))

                result = orchestrate_diff_task(
                    prompt,
                    engine,
                    dry_run=args.dry_run,
                    no_branch=args.no_branch,
                    confirm=bool(getattr(args, "confirm", False)),
                    edit_mode=bool(getattr(args, "edit_mode", False)),
                    on_event=on_event,
                )
                # events already emitted via callback in order; but we need to yield them in loop below
                return emitted, result

            emitted_events, orch_result = _run_orchestrated()
            event_iter = iter(emitted_events)
        else:
            event_iter = engine.run_task(
                prompt,
                dry_run=args.dry_run,
                no_branch=args.no_branch,
                tool_loop=tool_loop,
                confirm=bool(getattr(args, "confirm", False)),
            )

        for event in event_iter:
            logger.debug("event=%s message=%s", event.type, event.message)
            if event.type == "patch" and event.data:
                last_diff = event.data

            if args.json:
                emit_json_event(event)
                if event.type == "error":
                    if args.save_diff and last_diff is not None:
                        try:
                            save_diff(args.save_diff, last_diff)
                        except Exception:
                            pass
                    return EXIT_AGENT
                if event.type == "success" and args.save_diff and last_diff is not None:
                    save_diff(args.save_diff, last_diff)
                continue

            if event.type == "status":
                print(f"⚙️ {event.message}")
            elif event.type == "plan":
                print(f"\n📋 **Plan:**\n{event.message}\n")
            elif event.type == "patch":
                print(f"\n📝 **Diff:**\n{event.data}\n")
            elif event.type == "success":
                print(f"\n✅ {event.message}")
                if args.save_diff and last_diff is not None:
                    save_diff(args.save_diff, last_diff)
                    print(f"💾 Diff saved: {args.save_diff}")
            elif event.type == "error":
                print(f"\n❌ {event.message}", file=sys.stderr)
                if args.save_diff and last_diff is not None:
                    try:
                        save_diff(args.save_diff, last_diff)
                        print(f"💾 Last diff saved: {args.save_diff}", file=sys.stderr)
                    except Exception:
                        pass
                return EXIT_AGENT
    except KeyboardInterrupt:
        if args.json:
            emit_json_event(AgentEvent("error", "Interrupted by user."))
        else:
            print("\nInterrupted by user.", file=sys.stderr)
        return EXIT_INTERRUPTED
    return 0
