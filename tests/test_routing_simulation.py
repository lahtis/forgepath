from __future__ import annotations

import pytest

from forgepath.core import router
from forgepath.core.observability import get_current_trace
from forgepath.core.routing_simulation import simulate_routing


def test_failover_cooldowns_and_recovery_are_deterministic(monkeypatch, tmp_path):
    trace = tmp_path / "production.trace"
    io = tmp_path / "production-io.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace))
    monkeypatch.setenv("FORGEPATH_LLM_IO_FILE", str(io))

    def unexpected_network(*args, **kwargs):
        pytest.fail("The simulator attempted live provider I/O")

    monkeypatch.setattr(router, "post_chat_completion", unexpected_network)
    monkeypatch.setattr(router, "post_chat_completion_result", unexpected_network)
    scenario = {
        "providers": {
            "a": {"responses": [
                {"status": 429, "headers": {"Retry-After": "5"}}, {"status": 200},
            ]},
            "b": {"responses": [{"status": 503}]},
            "c": {"responses": [{"status": 200}, {"status": 200}]},
        },
        "chains": {"coder": ["a", "b", "c"]},
        "requests": [
            {"expect": {"provider": "c", "outcome": "success"}},
            {"advance_seconds": 2, "expect": {"provider": "c"}},
            {"advance_seconds": 3, "expect": {"provider": "a"}},
        ],
    }
    report = simulate_routing(scenario)
    assert report == simulate_routing(scenario)
    assert report["passed"] and report["elapsed_seconds"] == 5
    first, second, third = report["requests"]
    assert [attempt["http_status"] for attempt in first["attempts"]] == [429, 503, 200]
    assert [event["provider"] for event in first["events"] if event["event"] == "circuit_open"] == ["a", "b"]
    assert [attempt["provider"] for attempt in second["attempts"]] == ["c"]
    assert third["attempts"][0]["started_at"] == 5
    assert report["unused_responses"] == {"a": 0, "b": 0, "c": 0}
    assert get_current_trace() is None
    assert not trace.exists() and not io.exists()


def test_retry_after_date_uses_virtual_clock(monkeypatch):
    def unexpected_wait(_seconds):
        pytest.fail("The simulator slept on the real clock")

    monkeypatch.setattr(router.time, "sleep", unexpected_wait)
    report = simulate_routing({
        "epoch": 1_767_225_600,
        "providers": {"a": {"responses": [
            {"status": 429, "headers": {"retry-after": "Thu, 01 Jan 2026 00:00:07 GMT"}},
            {"status": 200, "elapsed_seconds": 2},
        ]}},
        "chains": {"coder": ["a"]},
        "requests": [{"expect": {"provider": "a"}}],
    })
    request = report["requests"][0]
    assert report["elapsed_seconds"] == 9
    assert request["attempts"][1]["started_at"] == 7
    assert any(event["event"] == "provider_rate_limit_wait" and event["wait_seconds"] == 7
               for event in request["events"])


def test_router_applies_inline_policy_on_the_scripted_error():
    report = simulate_routing({
        "providers": {
            "a": {
                "responses": [{"status": 503, "body": {"error": {"code": "capacity"}}}],
                "error_policy": {
                    "schema_version": 1, "kind": "scenario",
                    "parse": {"body_code_fields": ["error.code"]},
                    "rule": [
                        {"id": "capacity", "code": "SERVICE_UNAVAILABLE", "when": {"body_code": "capacity"}},
                    ],
                    "policy": {"SERVICE_UNAVAILABLE": {"temporary": True, "cooldown": "max"}},
                },
            },
            "b": {"responses": [{"status": 200}]},
        },
        "chains": {"coder": ["a", "b"]},
        "max_cooldown_seconds": 60,
        "requests": [{"expect": {"provider": "b"}}],
    })
    request = report["requests"][0]
    assert request["attempts"][0]["rule_id"] == "capacity"
    assert request["events"][0]["cooldown_seconds"] == 60


def test_missing_scripted_response_stops_instead_of_falling_through():
    with pytest.raises(ValueError, match="No scripted response remains for provider 'a'"):
        simulate_routing({
            "providers": {"a": {"responses": []}, "b": {"responses": [{"status": 200}]}},
            "chains": {"coder": ["a", "b"]},
            "requests": [{}],
        })
