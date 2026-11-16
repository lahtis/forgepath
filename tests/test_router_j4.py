import io
import json
import time
import urllib.error

import pytest

from coding_agent.core.observability import end_request, start_request
from coding_agent.core.providers.openai_compat import ProviderEndpoint
from coding_agent.core.router import ModelRouter


def _http_error(code: int, body: str = "err") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://x",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


def test_non_cooldown_for_auth_and_request_errors(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=900)

    calls = {"p1": 0}

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        if ep.name == "p1":
            calls["p1"] += 1
            # simulate auth error that should not trigger long cooldown
            raise _http_error(401, "unauthorized")
        return "ok2"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    monkeypatch.setattr("coding_agent.core.router.random.uniform", lambda a, b: 1.0)

    resp1 = router.complete("coder", "s", "u")
    assert resp1.provider_used == "p2"
    # p1 should not be on cooldown for 401; it should be attempted again
    resp2 = router.complete("coder", "s", "u")
    assert resp2.provider_used == "p2"
    assert calls["p1"] == 2
    assert not router._is_on_cooldown(ep1)


def test_exponential_cooldown_for_server_errors(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=10)

    monkeypatch.setattr("coding_agent.core.router.random.uniform", lambda a, b: 1.0)
    t = {"now": 1000.0}
    monkeypatch.setattr("coding_agent.core.router.time.monotonic", lambda: t["now"])

    norm_exc = _http_error(503, "service unavailable")
    norm = router._normalize_error(ep1, norm_exc)
    h = router._get_health(ep1)

    router._mark_failure(ep1, norm, norm_exc)
    first = h.open_until - t["now"]
    assert 9.5 <= first <= 10.5
    assert h.cooldown_level == 1

    router._mark_failure(ep1, norm, norm_exc)
    second = h.open_until - t["now"]
    assert 19.5 <= second <= 20.5
    assert h.cooldown_level == 2


def test_half_open_trial_after_cooldown_expires(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)
    h = router._get_health(ep1)
    h.open_until = 50.0

    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        if ep.name == "p1":
            return "ok1"
        return "ok2"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    monkeypatch.setattr("coding_agent.core.router.time.monotonic", lambda: 40.0)
    assert router._is_on_cooldown(ep1) is True

    monkeypatch.setattr("coding_agent.core.router.time.monotonic", lambda: 60.1)
    # expired cooldown should allow one trial attempt (not skipped)
    assert router._is_on_cooldown(ep1) is False
    assert h.half_open is True

    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "p1"
    assert calls[0] == "p1"
    assert h.half_open is False
    assert h.failures == 0


def test_trace_emission_to_file(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("CODING_AGENT_TRACE_FILE", str(trace_file))

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        return "ok"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)

    start_request("req-test")
    try:
        resp = router.complete("coder", "s", "u")
        assert resp.content == "ok"
    finally:
        summary = end_request()

    assert summary is not None
    assert summary["request_id"] == "req-test"
    assert trace_file.exists()
    lines = [json.loads(x) for x in trace_file.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert any(r.get("provider") == "p1" and r.get("outcome") == "success" for r in lines)
    assert any(r.get("event") == "trace_summary" and r.get("request_id") == "req-test" for r in lines)
