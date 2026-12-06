from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .errors.classify import (
    PROVIDER_CONCURRENCY_LIMIT,
    PROVIDER_DAILY_LIMIT,
    PROVIDER_QUOTA,
    PROVIDER_RATE_LIMIT,
)

COOLDOWN_EVENTS = ("circuit_open", "cooldown")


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


def _stats(values: list[float]) -> dict[str, Any]:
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


def is_call_record(obj: dict[str, Any]) -> bool:
    # trace_span emits LLMCallRecord dicts (no "event" key), with role/provider/outcome
    if obj.get("event") == "trace_summary":
        return False
    return isinstance(obj, dict) and "role" in obj and "provider" in obj and "outcome" in obj


def parse_trace_records(lines: Iterable[str | bytes]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict):
            records.append(obj)
    return records


def load_trace_records(path: str | Path) -> list[dict[str, Any]]:
    with Path(path).open("r", encoding="utf-8") as source:
        return parse_trace_records(source)


def _milliseconds(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _token_count(value: Any) -> int | None:
    if type(value) is not int and not isinstance(value, str):
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if number >= 0 else None


def _new_group() -> dict[str, Any]:
    return {
        "calls": 0, "errors": 0, "failovers": 0, "cooldown_skips": 0, "rate_limit_skips": 0,
        "rate_limit_429": 0, "http_429": 0, "quota_errors": 0, "capacity_errors": 0,
        "cooldown_events": 0, "latencies": [], "ttfts": [],
        "input_tokens": None, "output_tokens": None,
    }


def aggregate_trace(path: str | Path) -> dict[str, Any]:
    return aggregate_trace_records(load_trace_records(path), path=path)


def aggregate_trace_records(records: list[dict[str, Any]], *, path: str | Path) -> dict[str, Any]:
    calls = [r for r in records if is_call_record(r)]
    summaries = [r for r in records if r.get("event") == "trace_summary"]
    request_ids = []
    seen_req = set()
    for r in records:
        rid = r.get("request_id")
        if isinstance(rid, str) and rid and rid not in seen_req:
            seen_req.add(rid)
            request_ids.append(rid)

    by_provider: dict[str, dict[str, Any]] = defaultdict(_new_group)
    by_node: dict[str, dict[str, Any]] = defaultdict(_new_group)
    totals = _new_group()
    by_selection: dict[str, int] = defaultdict(int)
    by_outcome: dict[str, int] = defaultdict(int)
    by_role: dict[str, int] = defaultdict(int)
    escalations_total = 0
    escalations_by_reason: dict[str, int] = defaultdict(int)
    escalations_by_provider: dict[str, int] = defaultdict(int)
    escalations_by_failure_class: dict[str, int] = defaultdict(int)
    escalations_by_outcome: dict[str, int] = defaultdict(int)
    escalations_by_escalated_to: dict[str, int] = defaultdict(int)
    fallbacks_total = 0
    fallbacks_by_reason: dict[str, int] = defaultdict(int)
    fallbacks_by_outcome: dict[str, int] = defaultdict(int)
    model_sync_suggestions_total = 0
    model_sync_suggestions_by_provider: dict[str, int] = defaultdict(int)
    model_sync_suggestions_by_reason: dict[str, int] = defaultdict(int)

    for c in calls:
        prov = str(c.get("provider") or "unknown")
        node = c.get("node")
        outcome = str(c.get("outcome") or "unknown")
        sel = str(c.get("selection_path") or "unknown")
        role = str(c.get("role") or "unknown")
        by_outcome[outcome] += 1
        by_selection[sel] += 1
        by_role[role] += 1
        lat = _milliseconds(c.get("latency_ms"))
        ttft = _milliseconds(c.get("ttft_ms"))
        in_t = _token_count(c.get("input_tokens"))
        out_t = _token_count(c.get("output_tokens"))
        http_status = c.get("http_status")
        meta = c.get("meta")
        meta = meta if isinstance(meta, dict) else {}
        failure_class = meta.get("failure_class")
        rate_limited = failure_class in (PROVIDER_RATE_LIMIT, PROVIDER_CONCURRENCY_LIMIT)
        if failure_class is None:
            err_code = str(c.get("error_code") or "").lower()
            err_type = str(c.get("error_type") or "").lower()
            rate_limited = http_status in (429, "429") or "rate_limit" in err_code or "rate_limit" in err_type
        groups = [totals, by_provider[prov]]
        if node:
            groups.append(by_node[str(node)])
        for g in groups:
            g["calls"] += 1
            if outcome == "error":
                g["errors"] += 1
            elif outcome == "failover":
                g["failovers"] += 1
            elif outcome == "cooldown_skip":
                g["cooldown_skips"] += 1
            if meta.get("response_http_status", http_status) in (429, "429"):
                g["http_429"] += 1
            if rate_limited:
                g["rate_limit_429"] += 1
            if rate_limited or failure_class in (PROVIDER_QUOTA, PROVIDER_DAILY_LIMIT):
                g["quota_errors"] += 1
            if meta.get("provider_capacity") is True:
                g["capacity_errors"] += 1
            if lat is not None:
                g["latencies"].append(lat)
            if ttft is not None:
                g["ttfts"].append(ttft)
            if in_t is not None:
                g["input_tokens"] = (g["input_tokens"] or 0) + in_t
            if out_t is not None:
                g["output_tokens"] = (g["output_tokens"] or 0) + out_t

    event_counts = {
        **dict.fromkeys(COOLDOWN_EVENTS, "cooldown_events"),
        "provider_cooldown_skip": "cooldown_skips", "provider_rate_limit_skip": "rate_limit_skips",
    }
    for r in records:
        ev = str(r.get("event") or "")
        if ev in event_counts:
            prov = str(r.get("provider") or "unknown")
            by_provider[prov][event_counts[ev]] += 1
            node = r.get("node")
            if node:
                by_node[str(node)][event_counts[ev]] += 1
        elif ev == "provider_escalation":
            escalations_total += 1
            reason = str(r.get("reason") or r.get("fallback_reason") or "unknown")
            prov = str(r.get("provider") or "unknown")
            failure_class = str(r.get("failure_class") or reason or "unknown")
            outcome = str(r.get("outcome") or "unknown")
            escalated_to = str(r.get("escalated_to") or "none")
            escalations_by_reason[reason] += 1
            escalations_by_provider[prov] += 1
            escalations_by_failure_class[failure_class] += 1
            escalations_by_outcome[outcome] += 1
            escalations_by_escalated_to[escalated_to] += 1
        elif ev == "orchestrate_fallback":
            fallbacks_total += 1
            reason = str(r.get("reason") or r.get("fallback_reason") or "unknown")
            outcome = str(r.get("outcome") or "unknown")
            fallbacks_by_reason[reason] += 1
            fallbacks_by_outcome[outcome] += 1
        elif ev == "model_sync_suggestion":
            model_sync_suggestions_total += 1
            prov = str(r.get("provider") or "unknown")
            reason = str(r.get("failure_class") or r.get("error_code") or "unknown")
            model_sync_suggestions_by_provider[prov] += 1
            model_sync_suggestions_by_reason[reason] += 1

    def compact(g: dict[str, Any]) -> dict[str, Any]:
        in_t, out_t = g["input_tokens"], g["output_tokens"]
        return {
            "calls": g["calls"],
            "errors": g["errors"],
            "failovers": g["failovers"],
            "cooldown_skips": g["cooldown_skips"],
            "rate_limit_skips": g["rate_limit_skips"],
            "rate_limit_429": g["rate_limit_429"],
            "http_429": g["http_429"],
            "quota_errors": g["quota_errors"],
            "capacity_errors": g["capacity_errors"],
            "cooldown_events": g["cooldown_events"],
            "error_rate": round((g["errors"] / g["calls"]) if g["calls"] else 0.0, 4),
            "latency": _stats(g["latencies"]),
            "ttft": _stats(g["ttfts"]),
            "tokens": {
                "input_tokens": in_t,
                "output_tokens": out_t,
                "total_tokens": (in_t or 0) + (out_t or 0) if in_t is not None or out_t is not None else None,
            },
        }

    overall = compact(totals)

    return {
        "file": str(path),
        "requests": len(request_ids) if request_ids else (len(summaries) or (1 if calls else 0)),
        "request_ids": request_ids[:50],
        "call_records": len(calls),
        "trace_summaries": len(summaries),
        "outcomes": dict(sorted(by_outcome.items())),
        "roles": dict(sorted(by_role.items())),
        "selection_paths": dict(sorted(by_selection.items())),
        "latency": overall["latency"],
        "ttft": overall["ttft"],
        "ttft_note": "TTFT values may be total-latency proxies for non-streaming calls (ttft_kind=total_proxy) unless provider reports true TTFT.",
        "tokens": overall["tokens"],
        "by_provider": {k: compact(v) for k, v in sorted(by_provider.items())},
        "by_node": {k: compact(v) for k, v in sorted(by_node.items())},
        "escalations": {
            "total": escalations_total,
            "by_reason": dict(sorted(escalations_by_reason.items())),
            "by_provider": dict(sorted(escalations_by_provider.items())),
            "by_failure_class": dict(sorted(escalations_by_failure_class.items())),
            "by_outcome": dict(sorted(escalations_by_outcome.items())),
            "by_escalated_to": dict(sorted(escalations_by_escalated_to.items())),
        },
        "fallbacks": {
            "total": fallbacks_total,
            "by_reason": dict(sorted(fallbacks_by_reason.items())),
            "by_outcome": dict(sorted(fallbacks_by_outcome.items())),
        },
        "model_sync_suggestions": {
            "total": model_sync_suggestions_total,
            "by_provider": dict(sorted(model_sync_suggestions_by_provider.items())),
            "by_reason": dict(sorted(model_sync_suggestions_by_reason.items())),
        },
    }


def format_trace_report(report: dict[str, Any]) -> str:
    lines = []
    lines.append(f"Trace report: {report.get('file')}")
    lines.append(f"Requests: {report.get('requests')}  Call records: {report.get('call_records')}  Summaries: {report.get('trace_summaries')}")
    lat = report.get("latency") or {}
    lines.append(f"Latency (ms): avg={lat.get('avg_ms')} p50={lat.get('p50_ms')} p95={lat.get('p95_ms')} min={lat.get('min_ms')} max={lat.get('max_ms')}")
    ttft = report.get("ttft") or {}
    lines.append(f"TTFT (ms):    avg={ttft.get('avg_ms')} p50={ttft.get('p50_ms')} p95={ttft.get('p95_ms')} min={ttft.get('min_ms')} max={ttft.get('max_ms')}")
    lines.append(f"TTFT note: {report.get('ttft_note')}")
    tok = report.get("tokens") or {}
    lines.append(f"Tokens: input={tok.get('input_tokens')} output={tok.get('output_tokens')} total={tok.get('total_tokens')}")
    lines.append(f"Outcomes: {json.dumps(report.get('outcomes', {}), ensure_ascii=False)}")
    lines.append(f"Selection paths: {json.dumps(report.get('selection_paths', {}), ensure_ascii=False)}")
    lines.append(f"Roles: {json.dumps(report.get('roles', {}), ensure_ascii=False)}")
    esc = report.get("escalations") or {}
    fb = report.get("fallbacks") or {}
    lines.append(
        f"Escalations: total={esc.get('total', 0)} by_reason={json.dumps(esc.get('by_reason', {}), ensure_ascii=False)} by_provider={json.dumps(esc.get('by_provider', {}), ensure_ascii=False)} by_failure_class={json.dumps(esc.get('by_failure_class', {}), ensure_ascii=False)} by_outcome={json.dumps(esc.get('by_outcome', {}), ensure_ascii=False)} by_escalated_to={json.dumps(esc.get('by_escalated_to', {}), ensure_ascii=False)}"
    )
    lines.append(
        f"Fallbacks: total={fb.get('total', 0)} by_reason={json.dumps(fb.get('by_reason', {}), ensure_ascii=False)} by_outcome={json.dumps(fb.get('by_outcome', {}), ensure_ascii=False)}"
    )
    mss = report.get("model_sync_suggestions") or {}
    lines.append(
        f"Model sync suggestions: total={mss.get('total', 0)} by_provider={json.dumps(mss.get('by_provider', {}), ensure_ascii=False)} by_reason={json.dumps(mss.get('by_reason', {}), ensure_ascii=False)}"
    )

    lines.append("\nQuota summary (per provider):")
    by_prov = report.get("by_provider") or {}
    if not by_prov:
        lines.append("- (none)")
    else:
        for name, v in by_prov.items():
            lines.append(
                f"- {name}: calls={v.get('calls')} http_429={v.get('http_429', 0)} "
                f"quota_errors={v.get('quota_errors', 0)} capacity_errors={v.get('capacity_errors', 0)} "
                f"cooldown_events={v.get('cooldown_events', 0)}"
            )

    def _section(title: str, data: dict[str, Any]):
        if not data:
            lines.append(f"\n{title}: (none)")
            return
        lines.append(f"\n{title}:")
        for name, v in data.items():
            latency = v.get("latency") or {}
            ttft = v.get("ttft") or {}
            tokens = v.get("tokens") or {}
            lines.append(
                f"- {name}: calls={v.get('calls')} errors={v.get('errors')} failovers={v.get('failovers')} cooldown_skips={v.get('cooldown_skips')} "
                f"429/rate_limit={v.get('rate_limit_429', 0)} rate_limit_skips={v.get('rate_limit_skips', 0)} cooldown_events={v.get('cooldown_events', 0)} "
                f"error_rate={v.get('error_rate')} lat_avg={latency.get('avg_ms')} lat_p95={latency.get('p95_ms')} ttft_avg={ttft.get('avg_ms')} "
                f"tokens_in={tokens.get('input_tokens')} tokens_out={tokens.get('output_tokens')} tokens_total={tokens.get('total_tokens')}"
            )

    _section("By provider", report.get("by_provider") or {})
    _section("By node", report.get("by_node") or {})
    return "\n".join(lines)
