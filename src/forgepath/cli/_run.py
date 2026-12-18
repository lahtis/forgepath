from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.request
from pathlib import Path

from forgepath.core.audit import audit_log_from_config
from forgepath.core.config import AgentConfig, resolve_config_path
from forgepath.core.engine import AgentEvent, ForgepathEngine
from forgepath.core.model_sync import model_in_list, suggest_available_model
from forgepath.core.observability import record_event
from forgepath.core.router import ModelRouter
from forgepath.core.utils import (
    is_allowed_local_url,
    is_safe_url,
    safe_local_urlopen,
    safe_urlopen,
)
from forgepath.core.utils.env import get_env
from forgepath.core.utils.safe_local_http import model_local_http_options

from ._helpers import (
    EXIT_AGENT,
    EXIT_CONFIG,
    EXIT_INTERRUPTED,
    EXIT_REPO,
    emit_json_event,
    eprint,
    save_diff,
    setup_logging,
)

logger = logging.getLogger("forgepath")


def _warn(msg: str) -> None:
    eprint(f"⚠️  {msg}")


def _validate_provider_models(config: AgentConfig) -> None:
    """Startup check: warn if configured models are not listed by provider /models."""
    trace_progress = bool(get_env("FORGEPATH_TRACE_FILE", "").strip())
    for name, p in (config.providers or {}).items():
        base_url = str(getattr(p, "base_url", "") or "").rstrip("/")
        model = str(getattr(p, "model", "") or "").strip()
        if not base_url or not model:
            continue
        url = base_url + "/models"
        api_key_env = str(getattr(p, "api_key_env", "") or "").strip()
        api_key = os.environ.get(api_key_env, "").strip() if api_key_env else ""
        headers = {"Accept": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        if trace_progress:
            record_event("provider_models_check", phase="running", provider=name, model=model, timestamp=time.time())
        try:
            local_options = model_local_http_options(url, config.lan_allowlist)
            if is_allowed_local_url(url, **local_options):
                resp_cm = safe_local_urlopen(req, timeout=5.0, **local_options)
            elif is_safe_url(url):
                resp_cm = safe_urlopen(req, timeout=5.0)
            else:
                _warn(f"Config check: skipping provider '{name}' model validation (URL not allowed: {url})")
                continue
            with resp_cm as resp:
                raw = resp.read(1024 * 1024)
            data = json.loads(raw.decode("utf-8", errors="replace"))
            ids: set[str] = set()
            if isinstance(data, dict):
                for item in data.get("data", []) or []:
                    if isinstance(item, dict) and item.get("id"):
                        ids.add(str(item["id"]))
                for item in data.get("models", []) or []:
                    if isinstance(item, dict):
                        for k in ("id", "name", "model"):
                            if item.get(k):
                                ids.add(str(item[k]))
            if ids and not model_in_list(model, sorted(ids)):
                hint = ""
                suggestion = suggest_available_model(model, sorted(ids))
                if suggestion:
                    hint = f" Suggested replacement: '{suggestion}'."
                _warn(
                    f"Config check: provider '{name}' model '{model}' not found in {url}. "
                    f"Available (sample): {', '.join(sorted(ids)[:8])}.{hint}"
                )
        except Exception as e:
            detail = str(e)
            if len(detail) > 160:
                detail = detail[:160] + "..."
            _warn(f"Config check: could not validate provider '{name}' model '{model}' via {url}: {detail}")
        finally:
            if trace_progress:
                record_event("provider_models_check", phase="finished", provider=name, model=model, timestamp=time.time())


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
        "--limits-file", action="append", type=Path, default=[],
        help="Override one provider's quota catalog for this run; repeat for other providers",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Generate a plan and proposed diff without creating a branch or applying changes",
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip the lightweight post-apply verification gate in the default diff path",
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
        "--tester-model",
        action="store_true",
        help="Use the configured Tester model to summarize local test results during orchestration",
    )
    parser.add_argument(
        "--mcp-context", type=Path, metavar="FILE",
        help="Fetch explicit read-only MCP calls from a JSON file before --orchestrate",
    )
    parser.add_argument(
        "--atlas",
        type=Path,
        metavar="ATLAS_PY",
        help="Use a trusted local Code Atlas installation to find related Python files in the diff workflow",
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
    parser.add_argument("--enable-typecheck", action="store_true", help="Enable optional pyright/basedpyright tool (overrides config tools.optional.pyright=enabled).")
    parser.add_argument("--disable-typecheck", action="store_true", help="Disable optional pyright/basedpyright tool.")
    parser.add_argument("--enable-jedi", action="store_true", help="Enable optional jedi navigation tools.")
    parser.add_argument("--disable-jedi", action="store_true", help="Disable optional jedi navigation tools.")
    parser.add_argument("--enable-libcst", action="store_true", help="Enable optional LibCST tool.")
    parser.add_argument("--disable-libcst", action="store_true", help="Disable optional LibCST tool.")
    parser.add_argument("--enable-optional-tool", action="append", default=[], metavar="NAME", help="Enable optional tool by name (jedi,pyright,typecheck,libcst). Repeatable.")
    parser.add_argument("--disable-optional-tool", action="append", default=[], metavar="NAME", help="Disable optional tool by name. Repeatable.")
    return parser


def build_run_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="forgepath",
        description="Local Git coding agent (OpenAI-compatible endpoints, config.toml)",
        epilog=(
            "Use forgepath audit --help for source, dependency, and Git secret scans. "
            "See forgepath status --help and forgepath monitor --help for trace views."
        ),
    )
    return add_run_arguments(parser)


def _read_mcp_context(path: Path) -> list[tuple[str, dict]]:
    with path.open("rb") as source:
        payload = source.read(65537)
    if len(payload) > 65536:
        raise ValueError("MCP context file exceeds 64 KiB")
    try:
        requests = json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise ValueError("MCP context file must contain valid JSON") from exc
    if not isinstance(requests, list) or not 1 <= len(requests) <= 8:
        raise ValueError("MCP context file must contain between one and eight calls")
    calls = []
    for request in requests:
        if not isinstance(request, dict) or request.keys() - {"tool", "arguments"}:
            raise ValueError("Each MCP context call must contain a tool and optional arguments")
        name, arguments = request.get("tool"), request.get("arguments", {})
        if not isinstance(name, str) or not name.startswith("mcp.") or not isinstance(arguments, dict):
            raise ValueError("MCP context calls require an MCP tool name and an arguments object")
        calls.append((name, arguments))
    return calls


def run_with_args(args: argparse.Namespace) -> int:
    setup_logging(getattr(args, "verbose", False))

    if getattr(args, "confirm", False):
        if getattr(args, "json", False):
            msg = "error: --confirm cannot be combined with --json"
            eprint(msg)
            return EXIT_CONFIG
        if not sys.stdin.isatty():
            msg = "error: --confirm requires an interactive terminal"
            eprint(msg)
            return EXIT_CONFIG

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        msg = f"Error: {repo_path} is not a Git repository."
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            eprint(msg)
        return EXIT_REPO

    resolved_config = resolve_config_path(args.config, repo_path=repo_path)
    config_path = resolved_config.path
    logger.debug("Resolved configuration: %s (source=%s)", config_path, resolved_config.source)
    try:
        config = AgentConfig.load(config_path)
        limit_files = tuple(path.expanduser() for path in getattr(args, "limits_file", ()))
        if limit_files:
            router = ModelRouter.from_config(config, limit_files=limit_files)
    except Exception as e:
        msg = f"Error loading configuration ({config_path}): {e}"
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            eprint(msg)
        return EXIT_CONFIG

    # CLI overrides for optional tools (5.7)
    if getattr(args, "enable_typecheck", False):
        config.optional_tools_pyright = "enabled"
    if getattr(args, "disable_typecheck", False):
        config.optional_tools_pyright = "disabled"
    if getattr(args, "enable_jedi", False):
        config.optional_tools_jedi = "enabled"
    if getattr(args, "disable_jedi", False):
        config.optional_tools_jedi = "disabled"
    if getattr(args, "enable_libcst", False):
        config.optional_tools_libcst = "enabled"
    if getattr(args, "disable_libcst", False):
        config.optional_tools_libcst = "disabled"

    def _apply_optional_tool_names(values: list[str], mode: str) -> str | None:
        mapping = {"jedi": "optional_tools_jedi", "pyright": "optional_tools_pyright", "typecheck": "optional_tools_pyright", "libcst": "optional_tools_libcst"}
        for raw in values or []:
            for name in str(raw).split(","):
                n = name.strip().lower()
                if not n:
                    continue
                attr = mapping.get(n)
                if not attr:
                    return f"Unknown optional tool: {name}. Expected jedi, pyright/typecheck, or libcst."
                setattr(config, attr, mode)
        return None

    err = _apply_optional_tool_names(getattr(args, "enable_optional_tool", []), "enabled")
    err = err or _apply_optional_tool_names(getattr(args, "disable_optional_tool", []), "disabled")
    if err:
        if args.json:
            emit_json_event(AgentEvent("error", err))
        else:
            eprint(f"Error: {err}")
        return EXIT_CONFIG

    prompt = args.prompt
    if (prompt is None or prompt == "-") and not sys.stdin.isatty():
        prompt = sys.stdin.read().strip()
    if not prompt:
        msg = "Error: prompt is required (argument or stdin)."
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            eprint(msg)
        return EXIT_CONFIG

    tool_loop = bool(getattr(args, "tool_loop", False) or getattr(config, "tool_loop_default", False))
    tester_model = bool(getattr(args, "tester_model", False))
    orchestrate = bool(getattr(args, "orchestrate", False)) or tester_model
    if tester_model:
        tool_loop = False
    context_file = getattr(args, "mcp_context", None)
    mcp_context = []
    if context_file is not None:
        try:
            if not orchestrate or tool_loop:
                raise ValueError("--mcp-context requires --orchestrate with tool-loop disabled")
            mcp_context = _read_mcp_context(context_file)
        except (OSError, ValueError) as exc:
            msg = f"Error: {exc}"
            if args.json:
                emit_json_event(AgentEvent("error", msg))
            else:
                eprint(msg)
            return EXIT_CONFIG
    atlas_path = getattr(args, "atlas", None)
    if atlas_path and tool_loop:
        msg = "Error: --atlas requires the diff workflow. Disable tool-loop mode to use Atlas."
        if args.json:
            emit_json_event(AgentEvent("error", msg))
        else:
            eprint(msg)
        return EXIT_CONFIG

    _validate_provider_models(config)

    if not limit_files:
        router = ModelRouter.from_config(config)
    audit_log = audit_log_from_config(config, cli_path=getattr(args, "audit_log", None))
    import signal
    import threading

    cancel_event = threading.Event()
    prev_sigint = signal.getsignal(signal.SIGINT)

    def _sigint_handler(signum, frame):
        if cancel_event.is_set():
            # Second Ctrl+C: force interrupt
            raise KeyboardInterrupt()
        cancel_event.set()
        msg = "Cancellation requested; finishing current step cleanly. Press Ctrl+C again to force interrupt."
        if args.json:
            emit_json_event(AgentEvent("status", msg))
        else:
            eprint(f"\n{msg}", flush=True)

    try:
        signal.signal(signal.SIGINT, _sigint_handler)
    except Exception:
        prev_sigint = None

    engine = ForgepathEngine(
        repo_path, router, config=config, audit_log=audit_log,
        confirm=bool(getattr(args, "confirm", False)), atlas_path=atlas_path,
        cancel_event=cancel_event,
    )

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
    from forgepath.core.tools.exec import set_output_callback

    def _stream_output(stream: str, line: str) -> None:
        if args.json:
            emit_json_event(AgentEvent("status", f"subprocess:{stream}", line))
        else:
            prefix = "stdout" if stream == "stdout" else "stderr"
            eprint(f"[{prefix}] {line}", flush=True)

    set_output_callback(_stream_output)
    try:
        if orchestrate and not tool_loop:
            from forgepath.core.orchestrator import orchestrate_diff_task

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
                    **({"tester_model": True, "enable_tester": True} if tester_model else {}),
                    on_event=on_event,
                    **({"mcp_context": mcp_context} if mcp_context else {}),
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
                no_verify=bool(getattr(args, "no_verify", False)),
            )

        _delta_open = False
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

            if event.type == "delta":
                if event.data:
                    print(event.data, end="", flush=True)
                    _delta_open = True
                continue
            if _delta_open:
                print()
                _delta_open = False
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
                eprint(f"\n❌ {event.message}")
                if args.save_diff and last_diff is not None:
                    try:
                        save_diff(args.save_diff, last_diff)
                        eprint(f"💾 Last diff saved: {args.save_diff}")
                    except Exception:
                        pass
                return EXIT_AGENT
    except KeyboardInterrupt:
        if args.json:
            emit_json_event(AgentEvent("error", "Interrupted by user."))
        else:
            eprint("\nInterrupted by user.")
        return EXIT_INTERRUPTED
    finally:
        set_output_callback(None)
        if getattr(getattr(config, "mcp", None), "enabled", False):
            from forgepath.core.mcp.integration import get_default_mcp_connection_manager

            get_default_mcp_connection_manager().close_all()
        try:
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)
        except Exception:
            pass
    return 0
