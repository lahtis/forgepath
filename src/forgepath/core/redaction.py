"""Centralized redaction/masking helpers.

Use these helpers for logs, traces, audit, config diagnostics, and error details.
They are best-effort: redaction must never raise for normal data shapes.
"""

from __future__ import annotations

import os
import re
from typing import Any

SENSITIVE_KEY_PARTS = (
    "key",
    "token",
    "secret",
    "password",
    "passwd",
    "authorization",
    "cookie",
    "session",
    "credential",
    "private_key",
    "apikey",
    "api_key",
    "bearer",
    "auth",
)
SENSITIVE_DATA_KEYS = {
    "body",
    "payload",
    "data",
    "headers",
    "content",
    "old_string",
    "new_string",
    "workspace_edit",
    "rename_result",
    "response_body",
    "request_body",
    "prompt",
    "messages",
}
NON_SENSITIVE_KEYS = {
    "api_key_env",
    "input_tokens",
    "output_tokens",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "max_tokens",
    "max_context_tokens",
    "estimated_input_tokens",
    "max_tool_schema_tokens",
    "ttft_ms",
    "token_count",
    "tokens",
}

_SECRET_TEXT_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(
        r"(?i)(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)\b\s*[:=]\s*[\"']?)[^\s\"',;}]+"
    ),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
)

def clear_redaction_caches() -> None:
    # Kept for API compatibility; env secrets are scanned on demand.
    return None


def _cached_env_secrets() -> list[str]:
    secrets: list[str] = []
    for key, value in os.environ.items():
        if not value or len(value) < 8:
            continue
        lk = key.lower()
        if any(part in lk for part in ("key", "token", "secret", "password", "credential", "auth")):
            secrets.append(value)
    return sorted(set(secrets), key=len, reverse=True)


def is_sensitive_key(key: str) -> bool:
    lk = str(key or "").lower()
    if lk in NON_SENSITIVE_KEYS:
        return False
    if lk in SENSITIVE_DATA_KEYS:
        return True
    return any(part in lk for part in SENSITIVE_KEY_PARTS)


def redact_extra_body_keys(value: Any, depth: int = 0) -> Any:
    """Redact extra_body values but preserve key names."""
    if depth > 6:
        return "[truncated]"
    if isinstance(value, dict):
        return {str(k): redact_extra_body_keys(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return ["[REDACTED]" for _ in value[:50]]
    return "[REDACTED]"


def scrub_secret_text(
    text: str,
    extra_secrets: list[str] | None = None,
    *,
    scan_env: bool = True,
    secret_placeholder: str = "[REDACTED_SECRET]",
    env_placeholder: str = "[REDACTED_SECRET]",
) -> str:
    if not isinstance(text, str) or not text:
        return text
    out = text
    if scan_env:
        for secret in _cached_env_secrets():
            out = out.replace(secret, env_placeholder)
    secrets = [s for s in (extra_secrets or []) if isinstance(s, str) and len(s) >= 8]
    for secret in sorted(set(secrets), key=len, reverse=True):
        out = out.replace(secret, secret_placeholder)
    for pattern in _SECRET_TEXT_PATTERNS:
        out = pattern.sub(lambda m: (m.group(1) + "[REDACTED]") if m.lastindex else "[REDACTED]", out)
    return out


def redact_value(key: str, value: Any, *, tool_name: str | None = None) -> Any:
    """Audit-style redaction summary for argument values."""
    k = str(key or "").lower()
    if k == "extra_body" and isinstance(value, dict):
        return redact_extra_body_keys(value)
    if is_sensitive_key(k):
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
        value = scrub_secret_text(value)
        if len(value) > 160:
            return value[:80] + f"...(+{len(value) - 80} chars)"
        return value
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return f"[list len={len(value)}]"
    if isinstance(value, dict):
        return f"[dict keys={len(value)}]"
    return str(type(value).__name__)


def redact_mapping(
    obj: Any,
    depth: int = 0,
    *,
    quota: bool = False,
    quota_keys: set[str] | frozenset[str] | None = None,
    max_depth: int = 6,
    max_list: int = 50,
    max_str: int = 4000,
    redact_secrets_in_strings: bool = False,
    extra_secrets: list[str] | None = None,
) -> Any:
    """Recursively redact sensitive keys and optionally scrub secret strings."""
    if depth > max_depth:
        return "[truncated]"
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        qkeys = quota_keys or set()
        for k, v in obj.items():
            ks = str(k)
            lk = ks.lower()
            token_counts_shape = (
                lk == "tokens"
                and isinstance(v, dict)
                and v.keys() == {"input_tokens", "output_tokens", "total_tokens"}
            )
            token_counts = token_counts_shape and all(type(n) is int or n is None for n in v.values())
            if lk == "extra_body" and isinstance(v, dict):
                out[ks] = redact_extra_body_keys(v, depth + 1)
            elif token_counts_shape and not token_counts:
                out[ks] = "[REDACTED]"
            elif is_sensitive_key(lk) and not (token_counts or (quota and k in qkeys)):
                out[ks] = "[REDACTED]"
            else:
                out[ks] = redact_mapping(
                    v,
                    depth + 1,
                    quota=quota or (depth == 0 and lk == "rate_limits"),
                    quota_keys=quota_keys,
                    max_depth=max_depth,
                    max_list=max_list,
                    max_str=max_str,
                    redact_secrets_in_strings=redact_secrets_in_strings,
                    extra_secrets=extra_secrets,
                )
        return out
    if isinstance(obj, list):
        return [
            redact_mapping(
                v,
                depth + 1,
                quota=quota,
                quota_keys=quota_keys,
                max_depth=max_depth,
                max_list=max_list,
                max_str=max_str,
                redact_secrets_in_strings=redact_secrets_in_strings,
                extra_secrets=extra_secrets,
            )
            for v in obj[:max_list]
        ]
    if isinstance(obj, str):
        text = scrub_secret_text(obj, extra_secrets=extra_secrets) if redact_secrets_in_strings else obj
        if len(text) > max_str:
            return text[:max_str] + "...(truncated)"
        return text
    return obj
