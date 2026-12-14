import io
import json
import time
import urllib.error

import pytest

from forgepath.core.errors.codes import LOCAL_CONNECTION_FAILED
from forgepath.core.observability import end_request, start_request
from forgepath.core.providers.openai_compat import ProviderEndpoint
from forgepath.core.router import ModelRouter
from forgepath.core.state_db import ProviderHealthRow, StateDB
from forgepath.core.utils.safe_http_common import SafeHTTPError


def _http_error(code: int, body: str = "err") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://x",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


@pytest.mark.parametrize(("name", "port"), [("ollama-lan", 12345), ("worker", 11434)])
@pytest.mark.parametrize("read_timeout", [False, True])
def test_ollama_ignores_saved_cooldown_and_retries_on_the_next_call(monkeypatch, tmp_path, name, port, read_timeout):
    ollama = ProviderEndpoint(name, f"http://127.0.0.1:{port}/v1", "local-model")
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "backup-model")
    db = StateDB(tmp_path / "state.db")
    db.save_provider_health(ProviderHealthRow(
        name, ollama.model, 2, time.time() + 600, False, "SERVICE_UNAVAILABLE", 2, 0.0, time.time(),
    ))
    router = ModelRouter({"coder": [ollama, backup]}, state_db=db)
    calls = []

    def fake_post(ep, *args, **kwargs):
        calls.append(ep.name)
        if ep is ollama and len(calls) == 1:
            if read_timeout:
                raise SafeHTTPError("read timed out", kind="timeout")
            raise _http_error(503)
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    assert router.complete("coder", "System", "Task").provider_used == "backup"
    assert router._get_health(ollama).open_until == 0
    assert next(row for row in db.load_provider_health() if row.provider == name).open_until == 0
    assert router.complete("coder", "System", "Task").provider_used == name
    assert calls == [name, "backup", name]


@pytest.mark.parametrize("local_name", ["ollama-local", "vllm-local"])
def test_unreachable_local_model_is_retried_after_short_cooldown(monkeypatch, tmp_path, local_name):
    local = ProviderEndpoint(local_name, "http://127.0.0.1:12345/v1", "model")
    lan = ProviderEndpoint("ollama-lan", "http://192.168.50.20:11434/v1", "model")
    db = StateDB(tmp_path / "state.db")
    calls = []
    now = 1000.0
    available = False
    monkeypatch.setattr("forgepath.core.router.time.time", lambda: now)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: now)

    def fake_post(ep, **kwargs):
        calls.append(ep.name)
        if ep is local and not available:
            raise SafeHTTPError("connection refused", kind="local_connection")
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    chains = {"coder": [local, lan]}
    router = ModelRouter(chains, state_db=db)
    assert router.complete("coder", "System", "Task").provider_used == lan.name
    health = next(row for row in db.load_provider_health() if row.provider == local.name)
    assert health.last_error_code == LOCAL_CONNECTION_FAILED
    assert health.open_until == now + 5

    router = ModelRouter(chains, state_db=db)
    assert router.complete("coder", "System", "Task").provider_used == lan.name
    assert not router._is_on_cooldown(lan)
    assert calls == [local.name, lan.name, lan.name]
    available = True
    now += 5
    assert router.complete("coder", "System", "Task").provider_used == local.name
    assert calls == [local.name, lan.name, lan.name, local.name]
    health = next(row for row in db.load_provider_health() if row.provider == local.name)
    assert health.open_until == health.cooldown_level == 0


@pytest.mark.parametrize("maximum, delays", [(None, (5, 10, 20, 30, 30)), (12, (5, 10, 12, 12))])
def test_local_cooldown_uses_short_backoff(monkeypatch, maximum, delays):
    local = ProviderEndpoint("ollama-lan", "http://192.168.50.20:11434/v1", "model")
    router = ModelRouter({"coder": [local]}, cooldown_seconds=900, max_cooldown_seconds=maximum)
    unavailable = SafeHTTPError("connection refused", kind="local_connection")
    norm = router._normalize_error(local, unavailable)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: 1000.0)
    for delay in delays:
        assert router._mark_failure(local, norm, unavailable) == delay


def test_long_saved_local_cooldown_expires_from_original_failure_time(monkeypatch, tmp_path):
    local = ProviderEndpoint("ollama-lan", "http://192.168.50.20:11434/v1", "model")
    cloud = ProviderEndpoint("cloud", "https://cloud.example/v1", "model")
    now = 1000.0
    monkeypatch.setattr("forgepath.core.router.time.time", lambda: now)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: now)
    db = StateDB(tmp_path / "state.db")
    db.save_provider_health(ProviderHealthRow(
        local.name, local.model, open_until=now + 7200, last_error_code=LOCAL_CONNECTION_FAILED,
    ))
    db.save_provider_health(ProviderHealthRow(
        cloud.name, cloud.model, open_until=now + 7200, last_error_code="SERVICE_UNAVAILABLE",
    ))
    chains = {"coder": [local, cloud]}
    now += 20
    router = ModelRouter(chains, state_db=db)
    assert router._get_health(local).open_until == 1030
    assert router._get_health(cloud).open_until == 8200
    assert router._is_on_cooldown(local)
    now += 10
    restarted = ModelRouter(chains, state_db=db)
    assert not restarted._is_on_cooldown(local)
    assert restarted._is_on_cooldown(cloud)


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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda a, b: 1.0)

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

    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda a, b: 1.0)
    t = {"now": 1000.0}
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: t["now"])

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


@pytest.mark.parametrize(
    ("status", "provider_code", "fixed_cooldown"),
    [
        (402, "InsufficientBalanceError", 300.0),
        (403, "model_requires_paid_plan", 86400.0),
        (429, "FreeUsageLimitError", 86400.0),
    ],
)
def test_fixed_cooldowns_do_not_increase_exponential_backoff(
    monkeypatch, status, provider_code, fixed_cooldown
):
    ep = ProviderEndpoint("primary", "https://primary.example/v1", "m")
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "m")
    router = ModelRouter(
        {"coder": [ep, backup]}, cooldown_seconds=10, max_cooldown_seconds=300
    )
    now = 1000.0
    events = []
    primary_calls = 0

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        nonlocal primary_calls
        if ep.name == "backup":
            return "backup response"
        primary_calls += 1
        if primary_calls == 2:
            assert router._get_health(ep).half_open
            error = _http_error(status, json.dumps({"error": {"code": provider_code}}))
            error.headers = {"Retry-After": "60"} if status == 402 else None
            raise error
        raise _http_error(503, "service unavailable")

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_: 1.0)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: now)

    assert router.complete("coder", "s", "u", on_event=events.append).provider_used == "backup"
    health = router._get_health(ep)
    assert (health.cooldown_level, health.open_until) == (1, now + 10)

    now = health.open_until
    assert router.complete("coder", "s", "u", on_event=events.append).provider_used == "backup"
    assert (health.cooldown_level, health.open_until) == (1, now + fixed_cooldown)
    assert not health.half_open
    provider_down = [event for event in events if event["event"] == "provider_down"]
    assert "provider_code=" not in provider_down[0]["detail"]
    assert provider_down[1]["detail"].endswith(f"provider_code={provider_code}")
    assert f"error={health.last_error_code}" in provider_down[1]["detail"]

    now = health.open_until
    assert router.complete("coder", "s", "u").provider_used == "backup"
    assert (health.cooldown_level, health.open_until) == (2, now + 20)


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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: 40.0)
    assert router._is_on_cooldown(ep1) is True

    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: 60.1)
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
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)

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


def test_max_llm_calls_budget_exceeded(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60, max_llm_calls_per_run=1)

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    start_request("req-budget")
    try:
        assert router.complete("coder", "s", "u").content == "ok"
        with pytest.raises(RuntimeError, match="LLM call budget exceeded"):
            router.complete("coder", "s", "u2")
    finally:
        end_request()


def test_trace_usage_and_redaction(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    class Res:
        content = "ok"
        usage = {"prompt_tokens": 12, "completion_tokens": 34}

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        return Res()

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)

    start_request("req-usage")
    try:
        router.complete("coder", "s", "u")
        from forgepath.core.observability import record_event
        record_event("test_sensitive", authorization="secret-token", nested={"api_key": "x"})
    finally:
        end_request()

    lines = [json.loads(x) for x in trace_file.read_text(encoding="utf-8").splitlines() if x.strip()]
    call = next(r for r in lines if r.get("provider") == "p1" and r.get("outcome") == "success")
    assert call.get("input_tokens") == 12
    assert call.get("output_tokens") == 34
    sensitive = next(r for r in lines if r.get("event") == "test_sensitive")
    assert sensitive.get("authorization") == "[REDACTED]"
    assert sensitive.get("nested", {}).get("api_key") == "[REDACTED]"


def test_pool_node_only_routes_assigned_role(monkeypatch):
    from forgepath.core.config import AgentConfig

    config = AgentConfig.from_dict({
        "providers": {"regular": {"base_url": "https://regular.invalid/v1", "model": "regular"}},
        "roles": {"planner": ["regular"], "coder": []},
        "nodes": {"worker": {
            "endpoint": "http://127.0.0.1:11434/v1", "models": ["worker"], "role": "coder",
        }},
    })

    def offline_chat(ep, **kwargs):
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    router = ModelRouter.from_config(AgentConfig.from_dict(config.to_dict()))
    assert router.complete("planner", "System", "Task").provider_used == "regular"
    assert router.complete("coder", "System", "Task").provider_used == "worker"


@pytest.mark.parametrize(("fallback", "groq_fails", "expected"), [
    (True, False, ["groq"]),
    (True, True, ["groq", "local-worker"]),
    (False, False, ["local-worker"]),
])
def test_pool_priority_orders_planner_attempts(monkeypatch, fallback, groq_fails, expected):
    from forgepath.core.config import AgentConfig

    config = AgentConfig.from_dict({
        "providers": {"groq": {"base_url": "https://groq.invalid/v1", "model": "groq-model"}},
        "roles": {"planner": ["groq"], "coder": ["groq"]},
        "nodes": {"local-worker": {
            "endpoint": "http://127.0.0.1:11434/v1", "models": ["local-model"],
            "role": "planner", "fallback": fallback,
        }},
    })
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append(ep.name)
        if ep.name == "groq" and groq_fails:
            raise RuntimeError("Simulated unavailable primary")
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    response = ModelRouter.from_config(AgentConfig.from_dict(config.to_dict())).complete(
        "planner", "System", "Task",
    )
    assert response.provider_used == expected[-1]
    assert calls == expected


@pytest.mark.parametrize("sqlite", [False, True])
def test_node_rpm_window_blocks_next_request_and_reports_reset(monkeypatch, tmp_path, sqlite):
    from forgepath.core.pool import Node, NodePool

    now = [1000.0]
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    monkeypatch.setenv("FORGEPATH_TRACE_MODEL_START", "1")
    events = []
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append(ep.name)
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **data: events.append((event, data)))
    worker = Node("worker", "http://127.0.0.1:11434/v1", models=["local"], rpm_limit=1)
    router = ModelRouter(
        {"planner": []}, node_pool=NodePool([worker]),
        state_db=StateDB(tmp_path / "state.db") if sqlite else None,
    )
    assert router.complete("planner", "System", "Task").provider_used == "worker"
    with pytest.raises(RuntimeError, match="quota|rate limits"):
        router.complete("planner", "System", "Task")
    blocked = next(data for event, data in events if event == "provider_rate_limit_skip")
    assert blocked["meta"]["node_rpm_remaining"] == 0
    assert blocked["meta"]["node_rpm_next_at"] == 1060.0
    assert calls == ["worker"]
    now[0] += 60
    assert router.complete("planner", "System", "Task").provider_used == "worker"
    assert calls == ["worker", "worker"]


@pytest.mark.parametrize("sqlite", [False, True])
def test_node_rpm_key_is_shared_across_models_on_same_node(monkeypatch, tmp_path, sqlite):
    from forgepath.core.pool import Node, NodePool

    now = [1000.0]
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append((ep.name, ep.model))
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    worker = Node("worker", "http://127.0.0.1:11434/v1", models=["m1", "m2"], rpm_limit=1)
    router = ModelRouter(
        {"planner": []}, node_pool=NodePool([worker]),
        state_db=StateDB(tmp_path / "state.db") if sqlite else None,
    )
    assert router.complete("planner", "System", "Task").model_used == "m1"
    with pytest.raises(RuntimeError, match="quota|rate limits"):
        router.complete("planner", "System", "Task")
    # Same node RPM window was consumed by m1; m2 must not get a separate budget.
    assert calls == [("worker", "m1")]


def test_same_endpoint_different_node_ids_have_separate_rpm_windows(monkeypatch, tmp_path):
    from forgepath.core.pool import Node, NodePool

    now = [1000.0]
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append(ep.name)
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    node_a = Node("node-a", "http://127.0.0.1:11434/v1", models=["m1"], rpm_limit=1)
    node_b = Node("node-b", "http://127.0.0.1:11434/v1", models=["m2"], rpm_limit=1)
    router = ModelRouter({"planner": []}, node_pool=NodePool([node_a, node_b]))
    assert router.complete("planner", "System", "Task").provider_used == "node-a"
    # node-a is exhausted, but node-b is a different node identity => separate RPM window.
    assert router.complete("planner", "System", "Task").provider_used == "node-b"
    assert calls == ["node-a", "node-b"]


def test_same_sqlite_state_shares_node_rpm_across_router_instances(monkeypatch, tmp_path):
    from forgepath.core.pool import Node, NodePool

    now = [1000.0]
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append(ep.name)
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    db = tmp_path / "state.db"
    worker = Node("worker", "http://127.0.0.1:11434/v1", models=["local"], rpm_limit=1)
    router1 = ModelRouter({"planner": []}, node_pool=NodePool([worker]), state_db=StateDB(db))
    router2 = ModelRouter({"planner": []}, node_pool=NodePool([worker]), state_db=StateDB(db))

    assert router1.complete("planner", "System", "Task").provider_used == "worker"
    with pytest.raises(RuntimeError, match="quota|rate limits"):
        router2.complete("planner", "System", "Task")
    assert calls == ["worker"]


def test_node_rpm_next_at_is_separate_from_actual_retry_when_other_quota_blocks_longer(monkeypatch, tmp_path):
    from forgepath.core.pool import Node, NodePool

    now = [1000.0]
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    events = []

    def offline_chat(ep, **kwargs):
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **data: events.append((event, data)))
    worker = Node("worker", "http://127.0.0.1:11434/v1", models=["local"], rpm_limit=1)
    router = ModelRouter({"planner": []}, node_pool=NodePool([worker]))

    real_reserve = router._quota.reserve

    def reserve_then_block_longer(configured_windows, token_windows, amount):
        # First call: consume normally. Second call: node RPM would free at +60s,
        # but another quota blocks much longer.
        if not getattr(reserve_then_block_longer, "used", False):
            reserve_then_block_longer.used = True
            return real_reserve(configured_windows, token_windows, amount)
        return (7200.0, "request_quota", [], [])

    monkeypatch.setattr(router._quota, "reserve", reserve_then_block_longer)

    assert router.complete("planner", "System", "Task").provider_used == "worker"
    with pytest.raises(RuntimeError, match="quota|rate limits"):
        router.complete("planner", "System", "Task")

    blocked = next(data for event, data in events if event == "provider_rate_limit_skip")
    assert blocked["meta"]["node_rpm_next_at"] == 1060.0  # raw RPM window release
    assert blocked["meta"]["node_next_attempt_at"] == 8200.0  # actual retry (time.time + wait)
    assert blocked["wait_seconds"] == 7200.0
