from __future__ import annotations

import contextvars
import json
import os
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


_current_trace: contextvars.ContextVar[Optional["TraceContext"]] = contextvars.ContextVar(
    "coding_agent_current_trace", default=None
)


def _now_ms() -> float:
    return time.perf_counter() * 1000.0


def _trace_sink_path() -> str | None:
    path = os.environ.get("CODING_AGENT_TRACE_FILE", "").strip()
    return path or None


def _emit(record: dict[str, Any]) -> None:
    line = json.dumps(record, default=str, ensure_ascii=False)
    sink = _trace_sink_path()
    try:
        if sink:
            with open(sink, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        else:
            print(line, file=sys.stderr, flush=True)
    except Exception:
        # Observability must never break the agent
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
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class TraceContext:
    request_id: str
    records: list[LLMCallRecord] = field(default_factory=list)

    def record(self, rec: LLMCallRecord) -> None:
        self.records.append(rec)
        _emit(asdict(rec))

    def summary(self) -> dict[str, Any]:
        return {
            "event": "trace_summary",
            "request_id": self.request_id,
            "total_calls": len(self.records),
            "total_latency_ms": round(sum(r.latency_ms for r in self.records), 2),
            "failovers": sum(1 for r in self.records if r.outcome == "failover"),
            "errors": sum(1 for r in self.records if r.outcome == "error"),
            "cooldown_skips": sum(1 for r in self.records if r.outcome == "cooldown_skip"),
            "providers_used": list(dict.fromkeys(r.provider for r in self.records)),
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
    def __init__(self, role: str, provider: str, model: str, attempt: int = 1, request_id: str | None = None):
        ctx = get_current_trace()
        rid = request_id or (ctx.request_id if ctx else "no-request")
        self.record = LLMCallRecord(request_id=rid, role=role, provider=provider, model=model, attempt=attempt)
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
