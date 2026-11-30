from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .utils.env import get_env


@dataclass
class AuditEvent:
    timestamp: str
    request_id: str | None
    event_type: str  # tool_call | mutation | apply | branch | info
    tool: str | None = None
    args_summary: str = ""
    outcome: str = "success"  # success | error | blocked | skipped
    source: str | None = None
    error_type: str | None = None
    duration_ms: int | None = None
    details: dict[str, Any] | None = None


_SENSITIVE_KEY_PARTS = (
    "key", "token", "secret", "password", "passwd", "authorization", "cookie",
    "session", "credential", "private_key", "apikey", "api_key", "bearer", "auth",
)
_SENSITIVE_DATA_KEYS = {"body", "payload", "data", "headers", "content", "old_string", "new_string", "workspace_edit", "rename_result"}


def _is_sensitive_key(key: str) -> bool:
    k = (key or "").lower()
    return any(s in k for s in _SENSITIVE_KEY_PARTS) or k in _SENSITIVE_DATA_KEYS


def _redact_extra_body_keys(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "[truncated]"
    if isinstance(value, dict):
        return {str(k): _redact_extra_body_keys(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return ["[REDACTED]" for _ in value[:50]]
    return "[REDACTED]"


def _redact_value(key: str, value: Any, *, tool_name: str | None = None) -> Any:
    k = (key or "").lower()
    if k == "extra_body" and isinstance(value, dict):
        return _redact_extra_body_keys(value)
    # Never log potential secrets/credentials or raw request/file bodies/content by key.
    if _is_sensitive_key(k):
        if isinstance(value, str):
            return f"[REDACTED len={len(value)}]"
        if isinstance(value, (list, dict)):
            try:
                size = len(value)
            except Exception:
                size = "?"
            return f"[REDACTED {type(value).__name__} size={size}]"
        return "[REDACTED]"
    if isinstance(value, str):
        # Keep useful context but avoid large payloads (including possible sensitive prefixes)
        if len(value) > 160:
            return value[:80] + f"...(+{len(value)-80} chars)"
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return f"[list len={len(value)}]"
    if isinstance(value, dict):
        return f"[dict keys={len(value)}]"
    return str(type(value).__name__)


def _tool_specific_summary(tool_name: str | None, args: dict[str, Any]) -> dict[str, Any] | None:
    t = (tool_name or "").lower()
    if t == "write_file":
        content = args.get("content")
        out = {"path": args.get("path")}
        if isinstance(content, str):
            out["content_chars"] = len(content)
            out["content_lines"] = content.count("\n") + (1 if content else 0)
        return out
    if t == "edit_file":
        old_s = args.get("old_string")
        new_s = args.get("new_string")
        out = {"path": args.get("path")}
        if isinstance(old_s, str):
            out["old_chars"] = len(old_s)
            out["old_lines"] = old_s.count("\n") + (1 if old_s else 0)
        if isinstance(new_s, str):
            out["new_chars"] = len(new_s)
            out["new_lines"] = new_s.count("\n") + (1 if new_s else 0)
        return out
    if t == "lsp_apply_workspace_edit":
        edit = args.get("workspace_edit")
        rename = args.get("rename_result")
        out: dict[str, Any] = {}
        obj = edit if isinstance(edit, dict) else (rename if isinstance(rename, dict) else None)
        if isinstance(obj, dict):
            changes = obj.get("changes") if isinstance(obj.get("changes"), dict) else {}
            doc_changes = obj.get("documentChanges") if isinstance(obj.get("documentChanges"), list) else []
            out["files_changed"] = len(changes) if isinstance(changes, dict) else 0
            out["document_changes"] = len(doc_changes)
        else:
            out["has_workspace_edit"] = edit is not None
            out["has_rename_result"] = rename is not None
        return out
    if t in {"run_shell", "run_tests", "run_linter", "run_typecheck", "run_tsc", "run_eslint"}:
        # Inputs only; outputs are never logged here. Keep command/path but bounded.
        out = {}
        for k in ("command", "argv", "path", "cwd", "timeout", "shell", "max_output_chars"):
            if k in args:
                v = args.get(k)
                if k == "command" and isinstance(v, str) and len(v) > 240:
                    out[k] = v[:160] + f"...(+{len(v)-160} chars)"
                elif k == "argv" and isinstance(v, list):
                    out[k] = [str(x)[:120] for x in v[:20]]
                else:
                    out[k] = _redact_value(k, v, tool_name=tool_name)
        return out
    return None


def summarize_args(args: dict[str, Any] | None, max_items: int = 12, *, tool_name: str | None = None) -> str:
    if not isinstance(args, dict) or not args:
        return "{}"
    specific = _tool_specific_summary(tool_name, args)
    if specific is not None:
        items = [f"{k}={specific[k]!r}" for k in list(specific.keys())[:max_items]]
        s = ", ".join(items)
        if len(s) > 500:
            s = s[:500] + "...(truncated)"
        return "{" + s + "}"

    items = []
    for i, (k, v) in enumerate(args.items()):
        if i >= max_items:
            items.append(f"...(+{len(args)-max_items} more)")
            break
        items.append(f"{k}={_redact_value(str(k), v, tool_name=tool_name)!r}")
    s = ", ".join(items)
    if len(s) > 500:
        s = s[:500] + "...(truncated)"
    return "{" + s + "}"


class AuditLog:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path).expanduser() if path else None
        self._lock = threading.Lock()
        if self.path is not None:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                # Best-effort: keep path configured, writes may fail later and are ignored
                pass

    @property
    def enabled(self) -> bool:
        return self.path is not None

    def record(self, event: AuditEvent) -> None:
        if self.path is None:
            return
        try:
            line = json.dumps(asdict(event), ensure_ascii=False)
            with self._lock:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except OSError:
            # Best-effort: audit logging must never break agent execution
            return
        except Exception:
            return


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_request_id() -> str | None:
    try:
        from .observability import get_current_trace

        ctx = get_current_trace()
        return ctx.request_id if ctx else None
    except Exception:
        return None


def audit_log_from_config(config: Any = None, cli_path: str | None = None) -> AuditLog | None:
    path = cli_path
    if not path and config is not None:
        path = getattr(config, "audit_log_path", None)
    if not path:
        # optional env override (useful in CI/automation)
        path = get_env("FORGEPATH_AUDIT_LOG")
    return AuditLog(path) if path else None
