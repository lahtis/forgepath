from __future__ import annotations

import contextvars
import json
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from threading import Lock
from typing import Any, Optional

from .rate_limits import QUOTA_TRACE_KEYS, QuotaSnapshot
from .utils.env import get_env


_current_trace: contextvars.ContextVar[Optional["TraceContext"]] = contextvars.ContextVar(
    "forgepath_current_trace", default=None
)
_trace_write_lock = Lock()


def _now_ms() -> float:
    return time.perf_counter() * 1000.0


def _trace_sink_path() -> str | None:
    path = get_env("FORGEPATH_TRACE_FILE", "").strip()
    return path or None


def _llm_io_sink_path() -> str | None:
    path = get_env("FORGEPATH_LLM_IO_FILE", "").strip()
    return path or None


_SENSITIVE_KEYS_EXACT = {
    "authorization",
    "key",
    "api_key",
    "apikey",
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "secret",
    "password",
    "bearer",
    "cookie",
    "set-cookie",
}
_SENSITIVE_KEYS_SUBSTR = ("api_key", "api-key", "apikey", "token", "secret", "password", "authorization", "cookie")
_NON_SENSITIVE_KEYS = {"input_tokens", "output_tokens", "prompt_tokens", "completion_tokens", "total_tokens", "max_tokens", "ttft_ms"}


def _is_sensitive_key(key: str) -> bool:
    lk = str(key).lower()
    if lk in _NON_SENSITIVE_KEYS:
        return False
    if lk in _SENSITIVE_KEYS_EXACT:
        return True
    return any(s in lk for s in _SENSITIVE_KEYS_SUBSTR)


def _redact_extra_body_keys(obj: Any, depth: int = 0) -> Any:
    """Redact extra_body values but preserve key names for audit/trace."""
    if depth > 6:
        return "[truncated]"
    if isinstance(obj, dict):
        return {str(k): _redact_extra_body_keys(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return ["[REDACTED]" for _ in obj[:50]]
    return "[REDACTED]"


def _redact(obj: Any, depth: int = 0, *, quota: bool = False) -> Any:
    if depth > 6:
        return "[truncated]"
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            token_counts = (
                k == "tokens" and isinstance(v, dict)
                and v.keys() == {"input_tokens", "output_tokens", "total_tokens"}
                and all(type(n) is int or n is None for n in v.values())
            )
            if str(k) == "extra_body" and isinstance(v, dict):
                out[k] = _redact_extra_body_keys(v, depth + 1)
            elif _is_sensitive_key(str(k)) and not (token_counts or (quota and k in QUOTA_TRACE_KEYS)):
                out[k] = "[REDACTED]"
            else:
                out[k] = _redact(v, depth + 1, quota=quota or (depth == 0 and k == "rate_limits"))
        return out
    if isinstance(obj, list):
        return [_redact(v, depth + 1) for v in obj[:50]]
    if isinstance(obj, str) and len(obj) > 4000:
        return obj[:4000] + "...(truncated)"
    return obj


_SECRET_TEXT_PATTERNS = (
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"),
    re.compile(r"(?i)(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)\b\s*[:=]\s*[\"']?)[^\s\"',;}]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
)


def _redact_llm_io(obj: Any, api_key: str = "", depth: int = 0) -> Any:
    """Redact secret fields and common credential strings from opt-in LLM I/O logs."""
    if depth > 12:
        return "[truncated]"
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if str(k) == "extra_body" and isinstance(v, dict):
                out[k] = _redact_extra_body_keys(v, 0)
            elif _is_sensitive_key(str(k)):
                out[k] = "[REDACTED]"
            else:
                out[k] = _redact_llm_io(v, api_key, depth + 1)
        return out
    if isinstance(obj, list):
        return [_redact_llm_io(v, api_key, depth + 1) for v in obj]
    if isinstance(obj, str):
        text = obj
        env_secrets = [
            value for key, value in os.environ.items()
            if value and any(part in key.lower() for part in ("key", "token", "secret", "password", "credential"))
        ]
        for secret in sorted(env_secrets, key=len, reverse=True):
            if len(secret) >= 8:
                text = text.replace(secret, "[REDACTED_ENV_SECRET]")
        if api_key:
            text = text.replace(api_key, "[REDACTED_API_KEY]")
        for pattern in _SECRET_TEXT_PATTERNS:
            text = pattern.sub(lambda m: (m.group(1) + "[REDACTED]") if m.lastindex else "[REDACTED]", text)
        return text
    return obj


def record_llm_io(*, phase: str, api_key: str = "", **fields: Any) -> None:
    """Write full, secret-redacted provider messages/responses when explicitly enabled."""
    sink = _llm_io_sink_path()
    if not sink:
        return
    record = {"event": "llm_io", "phase": phase, **fields}
    safe_record = _redact_llm_io(record, api_key=api_key)
    try:
        path = os.path.expanduser(sink)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(json.dumps(safe_record, default=str, ensure_ascii=False) + "\n")
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
    except Exception:
        # Debug logging must never break a model request.
        return


def _emit(record: dict[str, Any]) -> None:
    safe_record = _redact(record)
    line = json.dumps(safe_record, default=str, ensure_ascii=False)
    sink = _trace_sink_path()
    with _trace_write_lock:
        try:
            if sink:
                with open(sink, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            else:
                print(line, file=sys.stderr, flush=True)
        except Exception:
            # Observability must never break the agent.
            try:
                print(line, file=sys.stderr, flush=True)
            except Exception:
                pass


@dataclass
class LLMCallRecord:
    request_id: str
    role: str
    provider: str
    model: str
    attempt: int = 1
    latency_ms: float = 0.0
    ttft_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error_type: str | None = None
    error_code: str | None = None
    http_status: int | None = None
    outcome: str = "success"  # success | failover | error | cooldown_skip
    selection_path: str | None = None  # role_specific | chain | role_fallback | node | node_fallback
    node: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    rate_limits: dict[str, Any] | None = None


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    vals = sorted(values)
    if len(vals) == 1:
        return round(vals[0], 2)
    k = (len(vals) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(vals) - 1)
    if f == c:
        return round(vals[f], 2)
    return round(vals[f] + (vals[c] - vals[f]) * (k - f), 2)


def _latency_stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "avg_ms": None, "p50_ms": None, "p95_ms": None, "min_ms": None, "max_ms": None}
    return {
        "count": len(values),
        "avg_ms": round(sum(values) / len(values), 2),
        "p50_ms": _percentile(values, 50),
        "p95_ms": _percentile(values, 95),
        "min_ms": round(min(values), 2),
        "max_ms": round(max(values), 2),
    }


def _token_totals(records: list[LLMCallRecord]) -> dict[str, int | None]:
    in_sum = 0
    out_sum = 0
    have_in = False
    have_out = False
    for r in records:
        if r.input_tokens is not None:
            in_sum += int(r.input_tokens)
            have_in = True
        if r.output_tokens is not None:
            out_sum += int(r.output_tokens)
            have_out = True
    inp = in_sum if have_in else None
    out = out_sum if have_out else None
    total = (in_sum + out_sum) if (have_in or have_out) else None
    return {"input_tokens": inp, "output_tokens": out, "total_tokens": total}


@dataclass
class TraceContext:
    request_id: str
    records: list[LLMCallRecord] = field(default_factory=list)

    def record(self, rec: LLMCallRecord) -> None:
        self.records.append(rec)
        _emit(asdict(rec))

    def summary(self) -> dict[str, Any]:
        latencies = [float(r.latency_ms) for r in self.records if r.latency_ms is not None]
        ttfts = [float(r.ttft_ms) for r in self.records if r.ttft_ms is not None]
        by_selection: dict[str, int] = {}
        by_provider: dict[str, dict[str, Any]] = {}
        by_node: dict[str, dict[str, Any]] = {}
        for r in self.records:
            sp = str(r.selection_path or "unknown")
            by_selection[sp] = by_selection.get(sp, 0) + 1
            prov = str(r.provider or "unknown")
            p = by_provider.setdefault(prov, {"calls": 0, "errors": 0, "failovers": 0, "cooldown_skips": 0, "latencies": [], "ttfts": [], "input_tokens": 0, "output_tokens": 0, "has_input_tokens": False, "has_output_tokens": False})
            p["calls"] += 1
            if r.outcome == "error":
                p["errors"] += 1
            elif r.outcome == "failover":
                p["failovers"] += 1
            elif r.outcome == "cooldown_skip":
                p["cooldown_skips"] += 1
            p["latencies"].append(float(r.latency_ms or 0.0))
            if r.ttft_ms is not None:
                p["ttfts"].append(float(r.ttft_ms))
            if r.input_tokens is not None:
                p["input_tokens"] += int(r.input_tokens)
                p["has_input_tokens"] = True
            if r.output_tokens is not None:
                p["output_tokens"] += int(r.output_tokens)
                p["has_output_tokens"] = True
            if r.node:
                nkey = str(r.node)
                n = by_node.setdefault(nkey, {"calls": 0, "errors": 0, "failovers": 0, "cooldown_skips": 0, "latencies": [], "ttfts": [], "input_tokens": 0, "output_tokens": 0, "has_input_tokens": False, "has_output_tokens": False})
                n["calls"] += 1
                if r.outcome == "error":
                    n["errors"] += 1
                elif r.outcome == "failover":
                    n["failovers"] += 1
                elif r.outcome == "cooldown_skip":
                    n["cooldown_skips"] += 1
                n["latencies"].append(float(r.latency_ms or 0.0))
                if r.ttft_ms is not None:
                    n["ttfts"].append(float(r.ttft_ms))
                if r.input_tokens is not None:
                    n["input_tokens"] += int(r.input_tokens)
                    n["has_input_tokens"] = True
                if r.output_tokens is not None:
                    n["output_tokens"] += int(r.output_tokens)
                    n["has_output_tokens"] = True

        def _compact_group(g: dict[str, Any]) -> dict[str, Any]:
            return {
                "calls": g["calls"],
                "errors": g["errors"],
                "failovers": g["failovers"],
                "cooldown_skips": g["cooldown_skips"],
                "error_rate": round((g["errors"] / g["calls"]) if g["calls"] else 0.0, 4),
                "latency": _latency_stats(g["latencies"]),
                "ttft": _latency_stats(g["ttfts"]),
                "tokens": {
                    "input_tokens": g["input_tokens"] if g["has_input_tokens"] else None,
                    "output_tokens": g["output_tokens"] if g["has_output_tokens"] else None,
                    "total_tokens": (g["input_tokens"] + g["output_tokens"]) if (g["has_input_tokens"] or g["has_output_tokens"]) else None,
                },
            }

        return {
            "event": "trace_summary",
            "request_id": self.request_id,
            "total_calls": len(self.records),
            "total_latency_ms": round(sum(latencies), 2),
            "latency": _latency_stats(latencies),
            "ttft": _latency_stats(ttfts),
            "failovers": sum(1 for r in self.records if r.outcome == "failover"),
            "errors": sum(1 for r in self.records if r.outcome == "error"),
            "cooldown_skips": sum(1 for r in self.records if r.outcome == "cooldown_skip"),
            "providers_used": list(dict.fromkeys(r.provider for r in self.records)),
            "tokens": _token_totals(self.records),
            "selection_paths": dict(sorted(by_selection.items())),
            "by_provider": {k: _compact_group(v) for k, v in sorted(by_provider.items())},
            "by_node": {k: _compact_group(v) for k, v in sorted(by_node.items())},
        }


def start_request(request_id: str | None = None) -> TraceContext:
    ctx = TraceContext(request_id=request_id or uuid.uuid4().hex[:12])
    _current_trace.set(ctx)
    return ctx


def get_current_trace() -> TraceContext | None:
    return _current_trace.get()


def end_request() -> dict[str, Any] | None:
    ctx = _current_trace.get()
    if not ctx:
        return None
    summary = ctx.summary()
    _emit(summary)
    _current_trace.set(None)
    return summary


class trace_span:
    def __init__(
        self,
        role: str,
        provider: str,
        model: str,
        attempt: int = 1,
        request_id: str | None = None,
        selection_path: str | None = None,
        node: str | None = None,
    ):
        ctx = get_current_trace()
        rid = request_id or (ctx.request_id if ctx else "no-request")
        self.record = LLMCallRecord(
            request_id=rid,
            role=role,
            provider=provider,
            model=model,
            attempt=attempt,
            selection_path=selection_path,
            node=node,
        )
        self._start = 0.0
        self._auto_created = False

    def __enter__(self):
        ctx = get_current_trace()
        if ctx is None:
            start_request()
            self._auto_created = True
            ctx = get_current_trace()
        if ctx:
            self.record.request_id = ctx.request_id
        self._start = _now_ms()
        return self

    def set_usage(self, input_tokens: int | None = None, output_tokens: int | None = None) -> None:
        self.record.input_tokens = input_tokens
        self.record.output_tokens = output_tokens

    def set_ttft(self, ttft_ms: float | None) -> None:
        self.record.ttft_ms = ttft_ms

    def set_rate_limits(self, snapshot: QuotaSnapshot, headers: dict[str, str], api_key: str) -> None:
        self.record.rate_limits = {
            **snapshot.trace_fields(),
            "raw_headers": {
                name: _redact_llm_io(value, api_key=api_key) for name, value in headers.items()
            },
        }

    def set_error(self, error_type: str | None = None, error_code: str | None = None, http_status: int | None = None, outcome: str = "error") -> None:
        self.record.error_type = error_type
        self.record.error_code = error_code
        self.record.http_status = http_status
        self.record.outcome = outcome

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.record.latency_ms = round(_now_ms() - self._start, 2)
        if exc_type is not None and self.record.outcome == "success":
            self.record.error_type = exc_type.__name__
            self.record.outcome = "error"
        # Step 4 (best-effort): non-streaming provider path currently has no true TTFT hook.
        # Use total latency as a transparent proxy when ttft_ms is unavailable.
        if self.record.ttft_ms is None and self.record.latency_ms is not None:
            self.record.ttft_ms = float(self.record.latency_ms)
            self.record.meta.setdefault("ttft_kind", "total_proxy")
        ctx = get_current_trace()
        if ctx is not None:
            ctx.record(self.record)
        if self._auto_created:
            end_request()
        return False


def record_event(event: str, **fields: Any) -> None:
    ctx = get_current_trace()
    payload = {"event": event, "request_id": ctx.request_id if ctx else None, **fields}
    _emit(payload)
