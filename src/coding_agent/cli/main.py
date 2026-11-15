import argparse
import json
import logging
import sys
from pathlib import Path

from coding_agent.core.config import AgentConfig
from coding_agent.core.engine import AgentEvent, CodingAgentEngine
from coding_agent.core.router import ModelRouter

EXIT_CONFIG = 2
EXIT_REPO = 3
EXIT_AGENT = 4
EXIT_INTERRUPTED = 130

logger = logging.getLogger("coding_agent")


def _resolve_config_path(repo_path: Path, config_arg: str | None) -> Path:
    if config_arg:
        p = Path(config_arg)
        return p if p.is_absolute() else (Path.cwd() / p)
    cwd_config = Path.cwd() / "config.toml"
    if cwd_config.is_file():
        return cwd_config
    repo_config = repo_path / "config.toml"
    if repo_config.is_file():
        return repo_config
    return cwd_config


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Local Git coding agent (OpenAI-compatible endpoints, config.toml)"
    )
    parser.add_argument("prompt", type=str, help="Task or instruction for the agent")
    parser.add_argument("--repo", type=str, default=".", help="Path to a Git repository (default: .)")
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to config.toml (default: ./config.toml or <repo>/config.toml)",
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
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    def emit_json_event(event: AgentEvent) -> None:
        obj = {"type": event.type, "message": event.message, "data": event.data}
        print(json.dumps(obj, ensure_ascii=False), flush=True)

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        msg = f"Error: {repo_path} is not a Git repository."
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            print(msg, file=sys.stderr)
        sys.exit(EXIT_REPO)

    config_path = _resolve_config_path(repo_path, args.config).resolve()
    try:
        config = AgentConfig.load(config_path)
    except Exception as e:
        msg = f"Error loading configuration ({config_path}): {e}"
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            print(msg, file=sys.stderr)
        sys.exit(EXIT_CONFIG)

    router = ModelRouter.from_config(config)
    engine = CodingAgentEngine(repo_path, router)

    if not args.json:
        print("=== Coding agent running ===")
        print(f"Repository:   {repo_path}")
        print(f"Configuration:{config_path}")
        print(f"Task:         {args.prompt}")
        if args.dry_run:
            print("Mode:         dry-run (no working tree changes)")
        elif args.no_branch:
            print("Mode:         apply without automatic agent branch")
        print()

    last_diff: str | None = None
    try:
        for event in engine.run_task(args.prompt, dry_run=args.dry_run, no_branch=args.no_branch):
            logger.debug("event=%s message=%s", event.type, event.message)
            if event.type == "patch" and event.data:
                last_diff = event.data

            if args.json:
                emit_json_event(event)
                if event.type == "error":
                    if args.save_diff and last_diff is not None:
                        try:
                            out = Path(args.save_diff)
                            out.parent.mkdir(parents=True, exist_ok=True)
                            out.write_text(last_diff if last_diff.endswith("\n") else last_diff + "\n", encoding="utf-8")
                        except Exception:
                            pass
                    sys.exit(EXIT_AGENT)
                if event.type == "success" and args.save_diff and last_diff is not None:
                    out = Path(args.save_diff)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(last_diff if last_diff.endswith("\n") else last_diff + "\n", encoding="utf-8")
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
                    out = Path(args.save_diff)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_text(last_diff if last_diff.endswith("\n") else last_diff + "\n", encoding="utf-8")
                    print(f"💾 Diff saved: {out}")
            elif event.type == "error":
                print(f"\n❌ {event.message}", file=sys.stderr)
                if args.save_diff and last_diff is not None:
                    try:
                        out = Path(args.save_diff)
                        out.parent.mkdir(parents=True, exist_ok=True)
                        out.write_text(last_diff if last_diff.endswith("\n") else last_diff + "\n", encoding="utf-8")
                        print(f"💾 Last diff saved: {out}", file=sys.stderr)
                    except Exception:
                        pass
                sys.exit(EXIT_AGENT)
    except KeyboardInterrupt:
        if args.json:
            emit_json_event(AgentEvent("error", "Interrupted by user."))
        else:
            print("\nInterrupted by user.", file=sys.stderr)
        sys.exit(EXIT_INTERRUPTED)


if __name__ == "__main__":
    main()
