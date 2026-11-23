from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any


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


def _is_call_record(obj: dict[str, Any]) -> bool:
    # trace_span emits LLMCallRecord dicts (no "event" key), with role/provider/outcome
    if obj.get("event") in {"trace_summary"}:
        return False
    return isinstance(obj, dict) and "role" in obj and "provider" in obj and "outcome" in obj


def load_trace_records(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    out: list[dict[str, Any]] = []
    with p.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    return out


def aggregate_trace(path: str | Path) -> dict[str, Any]:
    records = load_trace_records(path)
    calls = [r for r in records if _is_call_record(r)]
    summaries = [r for r in records if r.get("event") == "trace_summary"]
    request_ids = []
    seen_req = set()
    for r in records:
        rid = r.get("request_id")
        if rid and rid not in seen_req:
            seen_req.add(rid)
            request_ids.append(rid)

    by_provider: dict[str, dict[str, Any]] = defaultdict(lambda: {"calls": 0, "errors": 0, "failovers": 0, "cooldown_skips": 0, "rate_limit_429": 0, "cooldown_events": 0, "latencies": [], "ttfts": [], "input_tokens": 0, "output_tokens": 0, "has_input": False, "has_output": False})
    by_node: dict[str, dict[str, Any]] = defaultdict(lambda: {"calls": 0, "errors": 0, "failovers": 0, "cooldown_skips": 0, "rate_limit_429": 0, "cooldown_events": 0, "latencies": [], "ttfts": [], "input_tokens": 0, "output_tokens": 0, "has_input": False, "has_output": False})
    by_selection: dict[str, int] = defaultdict(int)
    by_outcome: dict[str, int] = defaultdict(int)
    by_role: dict[str, int] = defaultdict(int)
    escalations_total = 0
    escalations_by_reason: dict[str, int] = defaultdict(int)
    escalations_by_provider: dict[str, int] = defaultdict(int)
    fallbacks_total = 0
    fallbacks_by_reason: dict[str, int] = defaultdict(int)

    for c in calls:
        prov = str(c.get("provider") or "unknown")
        node = c.get("node")
        outcome = str(c.get("outcome") or "unknown")
        sel = str(c.get("selection_path") or "unknown")
        role = str(c.get("role") or "unknown")
        by_outcome[outcome] += 1
        by_selection[sel] += 1
        by_role[role] += 1
        lat = float(c.get("latency_ms") or 0.0)
        ttft = c.get("ttft_ms")
        in_t = c.get("input_tokens")
        out_t = c.get("output_tokens")

        def upd(g):
            g["calls"] += 1
            if outcome == "error":
                g["errors"] += 1
            elif outcome == "failover":
                g["failovers"] += 1
            elif outcome == "cooldown_skip":
                g["cooldown_skips"] += 1
            http_status = c.get("http_status")
            err_code = str(c.get("error_code") or "").lower()
            err_type = str(c.get("error_type") or "").lower()
            if http_status == 429 or "rate_limit" in err_code or "rate_limit" in err_type:
                g["rate_limit_429"] += 1
            g["latencies"].append(lat)
            if ttft is not None:
                try:
                    g["ttfts"].append(float(ttft))
                except Exception:
                    pass
            if in_t is not None:
                g["input_tokens"] += int(in_t)
                g["has_input"] = True
            if out_t is not None:
                g["output_tokens"] += int(out_t)
                g["has_output"] = True

        upd(by_provider[prov])
        if node:
            upd(by_node[str(node)])

    for r in records:
        ev = str(r.get("event") or "")
        if ev in {"circuit_open", "cooldown"}:
            prov = str(r.get("provider") or "unknown")
            by_provider[prov]["cooldown_events"] += 1
            node = r.get("node")
            if node:
                by_node[str(node)]["cooldown_events"] += 1
        elif ev == "provider_escalation":
            escalations_total += 1
            reason = str(r.get("reason") or "unknown")
            prov = str(r.get("provider") or "unknown")
            escalations_by_reason[reason] += 1
            escalations_by_provider[prov] += 1
        elif ev == "orchestrate_fallback":
            fallbacks_total += 1
            reason = str(r.get("reason") or "unknown")
            fallbacks_by_reason[reason] += 1

    def compact(g: dict[str, Any]) -> dict[str, Any]:
        return {
            "calls": g["calls"],
            "errors": g["errors"],
            "failovers": g["failovers"],
            "cooldown_skips": g["cooldown_skips"],
            "rate_limit_429": g["rate_limit_429"],
            "cooldown_events": g["cooldown_events"],
            "error_rate": round((g["errors"] / g["calls"]) if g["calls"] else 0.0, 4),
            "latency": _stats(g["latencies"]),
            "ttft": _stats(g["ttfts"]),
            "tokens": {
                "input_tokens": g["input_tokens"] if g["has_input"] else None,
                "output_tokens": g["output_tokens"] if g["has_output"] else None,
                "total_tokens": (g["input_tokens"] + g["output_tokens"]) if (g["has_input"] or g["has_output"]) else None,
            },
        }

    all_lat = [float(c.get("latency_ms") or 0.0) for c in calls]
    all_ttft = [float(c.get("ttft_ms")) for c in calls if c.get("ttft_ms") is not None]
    in_sum = sum(int(c.get("input_tokens") or 0) for c in calls if c.get("input_tokens") is not None)
    out_sum = sum(int(c.get("output_tokens") or 0) for c in calls if c.get("output_tokens") is not None)
    has_in = any(c.get("input_tokens") is not None for c in calls)
    has_out = any(c.get("output_tokens") is not None for c in calls)
    total_tokens = (in_sum + out_sum) if (has_in or has_out) else None

    return {
        "file": str(path),
        "requests": len(request_ids) if request_ids else (len(summaries) or (1 if calls else 0)),
        "request_ids": request_ids[:50],
        "call_records": len(calls),
        "trace_summaries": len(summaries),
        "outcomes": dict(sorted(by_outcome.items())),
        "roles": dict(sorted(by_role.items())),
        "selection_paths": dict(sorted(by_selection.items())),
        "latency": _stats(all_lat),
        "ttft": _stats(all_ttft),
        "ttft_note": "TTFT values may be total-latency proxies for non-streaming calls (ttft_kind=total_proxy) unless provider reports true TTFT.",
        "tokens": {
            "input_tokens": in_sum if has_in else None,
            "output_tokens": out_sum if has_out else None,
            "total_tokens": total_tokens,
        },
        "by_provider": {k: compact(v) for k, v in sorted(by_provider.items())},
        "by_node": {k: compact(v) for k, v in sorted(by_node.items())},
        "escalations": {
            "total": escalations_total,
            "by_reason": dict(sorted(escalations_by_reason.items())),
            "by_provider": dict(sorted(escalations_by_provider.items())),
        },
        "fallbacks": {
            "total": fallbacks_total,
            "by_reason": dict(sorted(fallbacks_by_reason.items())),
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
        f"Escalations: total={esc.get('total', 0)} by_reason={json.dumps(esc.get('by_reason', {}), ensure_ascii=False)} by_provider={json.dumps(esc.get('by_provider', {}), ensure_ascii=False)}"
    )
    lines.append(
        f"Fallbacks: total={fb.get('total', 0)} by_reason={json.dumps(fb.get('by_reason', {}), ensure_ascii=False)}"
    )

    lines.append("\nQuota summary (per provider):")
    by_prov = report.get("by_provider") or {}
    if not by_prov:
        lines.append("- (none)")
    else:
        for name, v in by_prov.items():
            lines.append(
                f"- {name}: calls={v.get('calls')} 429/rate_limit={v.get('rate_limit_429', 0)} cooldown_events={v.get('cooldown_events', 0)}"
            )

    def _section(title: str, data: dict[str, Any]):
        if not data:
            lines.append(f"\n{title}: (none)")
            return
        lines.append(f"\n{title}:")
        for name, v in data.items():
            l = v.get("latency") or {}
            t = v.get("ttft") or {}
            tk = v.get("tokens") or {}
            lines.append(
                f"- {name}: calls={v.get('calls')} errors={v.get('errors')} failovers={v.get('failovers')} cooldown_skips={v.get('cooldown_skips')} "
                f"429/rate_limit={v.get('rate_limit_429', 0)} cooldown_events={v.get('cooldown_events', 0)} "
                f"error_rate={v.get('error_rate')} lat_avg={l.get('avg_ms')} lat_p95={l.get('p95_ms')} ttft_avg={t.get('avg_ms')} "
                f"tokens_in={tk.get('input_tokens')} tokens_out={tk.get('output_tokens')} tokens_total={tk.get('total_tokens')}"
            )

    _section("By provider", report.get("by_provider") or {})
    _section("By node", report.get("by_node") or {})
    return "\n".join(lines)
