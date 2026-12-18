from __future__ import annotations

import contextvars
import json
import os
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from threading import Lock
from typing import Any

from .rate_limits import QUOTA_TRACE_KEYS, QuotaSnapshot
from .redaction import is_sensitive_key, redact_extra_body_keys, redact_mapping, scrub_secret_text
from .utils.env import get_env

_current_trace: contextvars.ContextVar[TraceContext | None] = contextvars.ContextVar(
    "forgepath_current_trace", default=None
)
_trace_write_lock = Lock()
_trace_capture: contextvars.ContextVar[Callable[[dict[str, Any]], None] | None] = contextvars.ContextVar(
    "forgepath_trace_capture", default=None,
)


@contextmanager
def capture_routing_trace(callback: Callable[[dict[str, Any]], None]) -> Iterator[None]:
    """Route trace events to a local consumer without emitting LLM I/O or production traces."""
    capture = _trace_capture.set(callback)
    trace = _current_trace.set(None)
    try:
        yield
    finally:
        _current_trace.reset(trace)
        _trace_capture.reset(capture)



def _now_ms() -> float:
    return time.perf_counter() * 1000.0


def _trace_sink_path() -> str | None:
    path = get_env("FORGEPATH_TRACE_FILE", "").strip()
    return path or None


def _llm_io_sink_path() -> str | None:
    path = get_env("FORGEPATH_LLM_IO_FILE", "").strip()
    return path or None


# Backward-compatible aliases
_is_sensitive_key = is_sensitive_key
_redact_extra_body_keys = redact_extra_body_keys


def _redact(obj: Any, depth: int = 0, *, quota: bool = False) -> Any:
    return redact_mapping(
        obj,
        depth,
        quota=quota,
        quota_keys=QUOTA_TRACE_KEYS,
        max_depth=6,
        max_list=50,
        max_str=4000,
        redact_secrets_in_strings=True,
    )


def _redact_llm_io(obj: Any, api_key: str = "", depth: int = 0) -> Any:
    """Redact secret fields and common credential strings from opt-in LLM I/O logs."""
    if depth > 12:
        return "[truncated]"
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if str(k) == "extra_body" and isinstance(v, dict):
                out[k] = redact_extra_body_keys(v, 0)
            elif is_sensitive_key(str(k)):
                out[k] = "[REDACTED]"
            else:
                out[k] = _redact_llm_io(v, api_key, depth + 1)
        return out
    if isinstance(obj, list):
        return [_redact_llm_io(v, api_key, depth + 1) for v in obj]
    if isinstance(obj, str):
        secrets = [api_key] if api_key else []
        return scrub_secret_text(
            obj,
            extra_secrets=secrets,
            scan_env=True,
            secret_placeholder="[REDACTED_API_KEY]",
            env_placeholder="[REDACTED_ENV_SECRET]",
        )
    return obj


def record_llm_io(*, phase: str, api_key: str = "", **fields: Any) -> None:
    """Write full, secret-redacted provider messages/responses when explicitly enabled."""
    if _trace_capture.get() is not None:
        return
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
    if (capture := _trace_capture.get()) is not None:
        capture(safe_record)
        return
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
        context_window: int | None = None,
        response_reserve: int | None = None,
        response_reserve_source: str | None = None,
        input_limit: int | None = None,
        estimated_input_tokens: int | None = None,
        trimmed_context: dict[str, int] | None = None,
        node_tags: list[str] | None = None,
        node_rpm_limit: int | None = None,
        node_rpm_remaining: int | None = None,
        node_rpm_next_at: float | None = None,
        node_rpm_scope: str | None = None,
        node_rpm_db: str | None = None,
        context_window_source: dict[str, Any] | None = None,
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
        if context_window is not None and response_reserve is not None:
            self.record.meta.update(context_window=context_window, response_reserve=response_reserve)
        if response_reserve_source is not None:
            self.record.meta["response_reserve_source"] = response_reserve_source
        if input_limit is not None:
            self.record.meta["input_limit"] = input_limit
        if context_window_source is not None:
            self.record.meta["context_window_source"] = context_window_source
        if estimated_input_tokens is not None:
            self.record.meta.update(estimated_input_tokens=estimated_input_tokens, trimmed_context=trimmed_context or {})
        if node_tags is not None:
            self.record.meta.update(
                node_tags=node_tags, node_rpm_limit=node_rpm_limit,
                node_rpm_remaining=node_rpm_remaining, node_rpm_next_at=node_rpm_next_at,
                node_rpm_scope=node_rpm_scope, node_rpm_db=node_rpm_db,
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
        if _trace_sink_path() or get_env("FORGEPATH_TRACE_MODEL_START", "") == "1":
            record_event(
                "model_call_started", role=self.record.role, provider=self.record.provider,
                model=self.record.model, attempt=self.record.attempt, timestamp=self.record.timestamp,
                meta=self.record.meta,
            )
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


def record_context_trim(repo_path: str, role: str, omitted: list[dict[str, Any]]) -> None:
    """Persist omitted context paths/ranges locally for run investigation (no source code)."""
    if not omitted:
        return
    try:
        import hashlib
        import time as _time
        from pathlib import Path as _Path

        from .redaction import scrub_secret_text

        root = _Path.home() / ".cache" / "forgepath" / "context_trim"
        root.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(str(repo_path).encode("utf-8", errors="ignore")).hexdigest()[:16]
        path = root / f"{name}.jsonl"
        record = {
            "ts": _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
            "repo": str(repo_path),
            "role": role,
            "omitted": omitted,
        }
        line = scrub_secret_text(json.dumps(record, ensure_ascii=False))
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        return
