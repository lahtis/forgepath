import json
from pathlib import Path

from coding_agent.core.observability import end_request, start_request, trace_span
from coding_agent.core.trace_report import aggregate_trace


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
