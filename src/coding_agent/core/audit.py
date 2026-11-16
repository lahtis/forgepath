from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class AuditEvent:
    timestamp: str
    request_id: str | None
    event_type: str  # tool_call | mutation | apply | branch | info
    tool: str | None = None
    args_summary: str = ""
    outcome: str = "success"  # success | error | blocked
    source: str | None = None
    details: dict[str, Any] | None = None


def _redact_value(key: str, value: Any) -> Any:
    k = (key or "").lower()
    if any(s in k for s in ("key", "token", "secret", "password", "authorization", "cookie")):
        return "[REDACTED]"
    if isinstance(value, str):
        if len(value) > 200:
            return value[:120] + f"...(+{len(value)-120} chars)"
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return f"[list len={len(value)}]"
    if isinstance(value, dict):
        return f"[dict keys={len(value)}]"
    return str(type(value).__name__)


def summarize_args(args: dict[str, Any] | None, max_items: int = 12) -> str:
    if not isinstance(args, dict) or not args:
        return "{}"
    items = []
    for i, (k, v) in enumerate(args.items()):
        if i >= max_items:
            items.append(f"...(+{len(args)-max_items} more)")
            break
        items.append(f"{k}={_redact_value(str(k), v)!r}")
    s = ", ".join(items)
    if len(s) > 500:
        s = s[:500] + "...(truncated)"
    return "{" + s + "}"


class AuditLog:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path).expanduser() if path else None

    @property
    def enabled(self) -> bool:
        return self.path is not None

    def record(self, event: AuditEvent) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
        except Exception:
            # Audit logging must never break tool execution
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
        path = os.environ.get("CODING_AGENT_AUDIT_LOG")
    return AuditLog(path) if path else None
