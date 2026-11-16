import io
import json
import urllib.error

from coding_agent.core.config import AgentConfig
from coding_agent.core.observability import end_request, start_request
from coding_agent.core.router import ModelRouter, RoleHint


def _http_error(code: int, body: str = "err") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://x",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


def _load_trace(path):
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _base_config():
    return {
        "providers": {
            "p1": {"base_url": "http://a/v1", "model": "m1"},
            "p2": {"base_url": "http://b/v1", "model": "m2"},
        },
        "roles": {
            "planner": {"chain": ["p1"]},
            "coder": {"chain": ["p1", "p2"], "provider": "p2", "model": "m2"},
        },
    }


def test_role_specific_provider_selection_works(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("CODING_AGENT_TRACE_FILE", str(trace_file))

    cfg = AgentConfig.from_dict(_base_config())
    router = ModelRouter.from_config(cfg)
    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append((ep.name, ep.model, temperature))
        return f"ok-{ep.name}"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)

    start_request("req-role-specific")
    try:
        resp = router.complete_messages(
            "coder",
            [{"role": "user", "content": "hi"}],
            temperature=0.1,
            role_hint=RoleHint(role="coder", provider="p2", model="m2"),
        )
    finally:
        end_request()

    assert resp.provider_used == "p2"
    assert resp.model_used == "m2"
    assert calls == [("p2", "m2", 0.1)]

    trace = _load_trace(trace_file)
    call_records = [r for r in trace if r.get("role") == "coder" and r.get("provider") == "p2" and r.get("outcome") == "success"]
    assert call_records, trace
    assert call_records[0].get("selection_path") == "role_specific"


def test_role_specific_failure_falls_back_to_chain(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("CODING_AGENT_TRACE_FILE", str(trace_file))

    cfg = AgentConfig.from_dict(_base_config())
    router = ModelRouter.from_config(cfg)
    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append((ep.name, ep.model))
        if ep.name == "p2":
            raise RuntimeError("preferred down")
        return "ok-p1"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)

    start_request("req-fallback")
    try:
        resp = router.complete_messages(
            "coder",
            [{"role": "user", "content": "hi"}],
            role_hint=RoleHint(role="coder", provider="p2", model="m2"),
        )
    finally:
        end_request()

    assert resp.provider_used == "p1"
    assert calls[0] == ("p2", "m2")
    assert ("p1", "m1") in calls

    trace = _load_trace(trace_file)
    assert any(r.get("event") == "role_selection_fallback" and r.get("role") == "coder" for r in trace)
    success = [r for r in trace if r.get("outcome") == "success" and r.get("role") == "coder"]
    assert success and success[-1].get("provider") == "p1"
    assert success[-1].get("selection_path") == "chain"


def test_no_role_specific_settings_uses_chain_unchanged(monkeypatch):
    cfg = AgentConfig.from_dict({
        "providers": {
            "p1": {"base_url": "http://a/v1", "model": "m1"},
            "p2": {"base_url": "http://b/v1", "model": "m2"},
        },
        "roles": {
            "planner": {"chain": ["p1"]},
            "coder": {"chain": ["p1", "p2"]},
        },
    })
    router = ModelRouter.from_config(cfg)
    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        return "ok"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert resp.provider_used == "p1"
    assert calls == ["p1"]


def test_cooled_down_preferred_provider_falls_back_without_retry(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("CODING_AGENT_TRACE_FILE", str(trace_file))

    cfg = AgentConfig.from_dict(_base_config())
    router = ModelRouter.from_config(cfg)
    # mark p2 as on cooldown
    p2 = router.provider_endpoints["p2"]
    h = router._get_health(p2)
    h.open_until = 1e12

    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        return f"ok-{ep.name}"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    # keep p2 on cooldown
    monkeypatch.setattr("coding_agent.core.router.time.monotonic", lambda: 100.0)

    start_request("req-cooldown-pref")
    try:
        resp = router.complete_messages(
            "coder",
            [{"role": "user", "content": "hi"}],
            role_hint=RoleHint(role="coder", provider="p2", model="m2"),
        )
    finally:
        end_request()

    assert resp.provider_used == "p1"
    assert calls == ["p1"]  # preferred p2 skipped due to cooldown, not called

    trace = _load_trace(trace_file)
    assert any(r.get("event") == "role_selection_fallback" and r.get("role") == "coder" for r in trace)
    assert any(r.get("event") == "provider_cooldown_skip" and r.get("provider") == "p2" for r in trace)


def test_role_hint_temperature_overrides_call_temperature(monkeypatch):
    cfg = AgentConfig.from_dict(_base_config())
    router = ModelRouter.from_config(cfg)
    seen = {}

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        seen["temperature"] = temperature
        return "ok"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages(
        "coder",
        [{"role": "user", "content": "hi"}],
        temperature=0.1,
        role_hint=RoleHint(role="coder", provider="p2", model="m2", temperature=0.7),
    )
    assert resp.provider_used == "p2"
    assert seen["temperature"] == 0.7
