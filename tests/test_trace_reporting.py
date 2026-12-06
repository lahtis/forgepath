import json
from pathlib import Path

from forgepath.core.observability import end_request, record_event, start_request, trace_span
from forgepath.core.trace_report import aggregate_trace


def test_trace_report_aggregates_tokens_and_selection_paths(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    lines = [
        {
            "request_id": "r1",
            "role": "planner",
            "provider": "prov-a",
            "model": "m1",
            "attempt": 1,
            "latency_ms": 120.0,
            "ttft_ms": 120.0,
            "input_tokens": 100,
            "output_tokens": 50,
            "outcome": "success",
            "selection_path": "chain",
        },
        {
            "request_id": "r1",
            "role": "coder",
            "provider": "node-a",
            "model": "m2",
            "attempt": 1,
            "latency_ms": 80.0,
            "ttft_ms": 80.0,
            "input_tokens": 40,
            "output_tokens": 10,
            "outcome": "success",
            "selection_path": "node",
            "node": "node-a",
        },
        {
            "request_id": "r1",
            "role": "coder",
            "provider": "prov-b",
            "model": "m3",
            "attempt": 2,
            "latency_ms": 30.0,
            "ttft_ms": 30.0,
            "input_tokens": None,
            "output_tokens": 5,
            "outcome": "failover",
            "selection_path": "node_fallback",
        },
        {"event": "trace_summary", "request_id": "r1"},
    ]
    trace.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    report = aggregate_trace(trace)
    assert report["call_records"] == 3
    assert report["selection_paths"]["node"] == 1
    assert report["selection_paths"]["chain"] == 1
    assert report["selection_paths"]["node_fallback"] == 1
    assert report["tokens"]["input_tokens"] == 140
    assert report["tokens"]["output_tokens"] == 65
    assert report["tokens"]["total_tokens"] == 205
    assert report["by_provider"]["node-a"]["tokens"]["total_tokens"] == 50
    assert report["by_node"]["node-a"]["calls"] == 1


def test_trace_span_sets_ttft_proxy_for_non_streaming_calls():
    start_request("req-ttft")
    try:
        with trace_span(role="coder", provider="p1", model="m1") as span:
            # simulate work
            pass
        assert span.record.ttft_ms is not None
        assert span.record.ttft_ms == span.record.latency_ms
        assert span.record.meta.get("ttft_kind") == "total_proxy"
    finally:
        end_request()


def test_trace_file_preserves_token_counts_and_redacts_credentials(tmp_path, monkeypatch):
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace))
    start_request("req-tokens")
    try:
        with trace_span(role="coder", provider="p1", model="m1", node="n1") as span:
            span.set_usage(0, 12)
        record_event("example", tokens={"input_tokens": "credential", "output_tokens": None, "total_tokens": None})
    finally:
        end_request()
    started, call, event, summary = [json.loads(line) for line in trace.read_text().splitlines()]
    assert started["event"] == "model_call_started"
    assert all(started[key] == call[key] for key in ("request_id", "provider", "model", "attempt"))
    expected = {"input_tokens": 0, "output_tokens": 12, "total_tokens": 12}
    assert summary["tokens"] == expected
    assert summary["by_provider"]["p1"]["tokens"] == expected
    assert summary["by_node"]["n1"]["tokens"] == expected
    assert event["tokens"] == "[REDACTED]"


def test_trace_report_handles_malformed_metrics_and_route_skips(tmp_path):
    trace = tmp_path / "trace.jsonl"
    records = [
        {"request_id": ["invalid"], "event": ["invalid"]},
        {"request_id": "r1", "role": "coder", "provider": "p1", "outcome": "success", "node": "n1",
         "latency_ms": "invalid", "ttft_ms": "nan", "input_tokens": [], "output_tokens": "0"},
        {"request_id": "r1", "event": "provider_cooldown_skip", "provider": "p1", "node": "n1"},
        {"request_id": "r1", "event": "provider_rate_limit_skip", "provider": "p1", "node": "n1"},
    ]
    trace.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    report = aggregate_trace(trace)
    assert report["request_ids"] == ["r1"]
    assert report["latency"]["count"] == report["ttft"]["count"] == 0
    assert report["tokens"] == {"input_tokens": None, "output_tokens": 0, "total_tokens": 0}
    assert report["by_provider"]["p1"]["cooldown_skips"] == 1
    assert report["by_node"]["n1"]["rate_limit_skips"] == 1
    assert report["by_provider"]["p1"]["rate_limit_429"] == 0


def test_trace_report_quota_summary_counts_rate_limits_and_cooldowns(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    lines = [
        {
            "request_id": "r1", "role": "coder", "provider": "p1", "model": "m1", "attempt": 1,
            "latency_ms": 10.0, "ttft_ms": 10.0, "input_tokens": 1, "output_tokens": 1,
            "outcome": "failover", "selection_path": "chain", "http_status": 429,
            "error_type": "HTTPError", "error_code": "RATE_LIMIT_EXCEEDED",
        },
        {
            "request_id": "r1", "role": "coder", "provider": "p2", "model": "m2", "attempt": 2,
            "latency_ms": 20.0, "ttft_ms": 20.0, "input_tokens": 1, "output_tokens": 1,
            "outcome": "success", "selection_path": "chain",
        },
        {"event": "circuit_open", "request_id": "r1", "provider": "p1", "cooldown_seconds": 60},
        {"event": "trace_summary", "request_id": "r1"},
    ]
    trace.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    report = aggregate_trace(trace)
    assert report["by_provider"]["p1"]["rate_limit_429"] == 1
    assert report["by_provider"]["p1"]["cooldown_events"] == 1
    assert report["by_provider"]["p2"]["rate_limit_429"] == 0
    assert report["by_provider"]["p2"]["cooldown_events"] == 0


def test_trace_report_aggregates_escalations_and_fallbacks(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    lines = [
        {
            "request_id": "r1", "role": "coder", "provider": "p1", "model": "m1", "attempt": 1,
            "latency_ms": 10.0, "ttft_ms": 10.0, "outcome": "success", "selection_path": "chain",
        },
        {
            "event": "provider_escalation", "request_id": "r1", "provider": "p1", "role": "coder",
            "reason": "apply_check_failed", "failure_count": 3, "excluded_providers": ["p1"], "attempt": 1,
        },
        {
            "event": "orchestrate_fallback", "request_id": "r1", "from_mode": "diff", "to_mode": "edit",
            "reason": "patch_check_failed", "attempt": 1, "diff_paths": ["a.py"],
        },
        {"event": "trace_summary", "request_id": "r1"},
    ]
    trace.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    report = aggregate_trace(trace)
    assert report["escalations"]["total"] == 1
    assert report["escalations"]["by_reason"] == {"apply_check_failed": 1}
    assert report["escalations"]["by_provider"] == {"p1": 1}
    assert report["fallbacks"]["total"] == 1
    assert report["fallbacks"]["by_reason"] == {"patch_check_failed": 1}

    from forgepath.core.trace_report import format_trace_report
    text = format_trace_report(report)
    assert "Escalations: total=1" in text
    assert "Fallbacks: total=1" in text


def test_trace_report_aggregates_model_sync_suggestions(tmp_path: Path):
    trace = tmp_path / "trace.jsonl"
    lines = [
        {
            "request_id": "r1", "role": "coder", "provider": "p1", "model": "m1", "attempt": 1,
            "latency_ms": 10.0, "ttft_ms": 10.0, "outcome": "error", "selection_path": "chain",
            "error_code": "NOT_FOUND",
        },
        {
            "event": "model_sync_suggestion", "provider": "p1", "model": "m1",
            "failure_class": "provider_permanent_model", "suggested_model": "m2",
            "suggestion_confidence": "low", "hint": "Run: forgepath providers suggest",
        },
    ]
    trace.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
    report = aggregate_trace(trace)
    assert report["model_sync_suggestions"]["total"] == 1
    assert report["model_sync_suggestions"]["by_provider"] == {"p1": 1}
    assert report["model_sync_suggestions"]["by_reason"] == {"provider_permanent_model": 1}
    from forgepath.core.trace_report import format_trace_report
    text = format_trace_report(report)
    assert "Model sync suggestions: total=1" in text
