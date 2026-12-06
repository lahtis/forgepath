import io
import json
import time
import urllib.error
from unittest.mock import Mock

import pytest

from forgepath.core.config import AgentConfig
from forgepath.core.errors import NormalizedError
from forgepath.core.observability import end_request, start_request
from forgepath.core.pool import Node, NodePool, NodeState, PoolConfig
from forgepath.core.providers.openai_compat import ProviderEndpoint
from forgepath.core.router import ModelRouter, Needs, RoleHint
from forgepath.core.utils.safe_http_common import JSONPostResponse, SafeHTTPError


def test_ollama_node_ignores_old_cooldown_and_stays_available_after_503(monkeypatch):
    node = Node(name="workstation", endpoint="http://localhost:15000/v1", provider_type="ollama", models=["m"])
    pool = NodePool([node], PoolConfig(failure_threshold=1))
    slot = pool.slots[node.name]
    slot.health.state = NodeState.OPEN
    slot.health.open_until = time.monotonic() + 600
    backup = ProviderEndpoint("backup", "http://backup.example/v1", "backup-model")
    router = ModelRouter({"coder": [backup]}, node_pool=pool)
    calls = []

    def fake_post(ep, *args, **kwargs):
        calls.append(ep.name)
        if ep.name == node.name and len(calls) == 1:
            raise urllib.error.HTTPError(ep.base_url, 503, "Unavailable", None, io.BytesIO(b""))
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    assert router.complete("coder", "System", "Task").provider_used == "backup"
    assert slot.health.state == NodeState.CLOSED
    assert router.complete("coder", "System", "Task").provider_used == node.name
    assert calls == [node.name, "backup", node.name]


@pytest.mark.parametrize("provider_type", ["ollama", "openai_compat"])
def test_unreachable_local_node_leaves_room_for_the_next_lan_node(monkeypatch, provider_type):
    local = Node("local", "http://localhost:15000/v1", provider_type=provider_type, models=["m"], priority=0)
    lan = Node("lan", "http://192.168.50.20:11434/v1", models=["m"], priority=1)
    pool = NodePool([local, lan], PoolConfig(max_attempts_per_request=1, failure_threshold=1))
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "m")
    router = ModelRouter({"coder": [backup]}, node_pool=pool)
    calls = []
    now = 1000.0
    available = False
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: now)

    def fake_post(ep, **kwargs):
        calls.append(ep.name)
        if ep.name == local.name and not available:
            raise SafeHTTPError("connection refused", kind="local_connection")
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    assert router.complete("coder", "System", "Task").provider_used == backup.name
    assert router.complete("coder", "System", "Task").provider_used == lan.name
    assert calls == [local.name, backup.name, lan.name]
    available = True
    now += 5
    assert router.complete("coder", "System", "Task").provider_used == local.name
    assert calls[-1] == local.name


def test_model_and_request_errors_leave_other_models_on_node_available():
    pool = NodePool([Node(name="n1", endpoint="http://a/v1", models=["m1", "m2"])])
    for code, status in [
        ("MODEL_REQUIRES_PAID_PLAN", 403),
        ("INVALID_REQUEST", 400),
        ("DAILY_LIMIT_EXCEEDED", 429),
        ("QUOTA_EXCEEDED", 402),
        ("UNKNOWN_ERROR", 200),
    ]:
        slot = pool.acquire(model="m1")
        assert slot is not None
        pool.record_failure(slot, NormalizedError(code, "n1", http_status=status))
        pool.release(slot)
        assert slot.health.state == NodeState.CLOSED
        assert slot.health.consecutive_failures == 0
    slot = pool.acquire(model="m2")
    assert slot is not None
    pool.release(slot)


def test_concurrency_limit_uses_short_node_cooldown(monkeypatch):
    monkeypatch.setattr("forgepath.core.pool.random.uniform", lambda *_: 1.0)
    pool = NodePool(
        [Node(name="n1", endpoint="http://a/v1", models=["m1"])],
        PoolConfig(failure_threshold=1, base_cooldown_seconds=900),
    )
    slot = pool.acquire(model="m1")
    assert slot is not None
    pool.record_failure(slot, NormalizedError("CONCURRENCY_LIMIT_EXCEEDED", "n1", http_status=429))
    pool.release(slot)
    assert slot.health.state == NodeState.OPEN
    assert slot.health.cooldown_seconds == 5.0


@pytest.mark.parametrize(("base", "expected"), [(10, 30), (120, 120), (900, 300)])
def test_rate_limit_cooldown_clamps_configured_base(monkeypatch, base, expected):
    monkeypatch.setattr("forgepath.core.pool.random.uniform", lambda *_: 1.0)
    pool = NodePool(
        [Node(name="n1", endpoint="http://a/v1", models=["m"])],
        PoolConfig(failure_threshold=1, base_cooldown_seconds=base),
    )
    slot = pool.acquire(model="m")
    assert slot is not None
    pool.record_failure(slot, NormalizedError("RATE_LIMIT_EXCEEDED", "n1", http_status=429))
    pool.release(slot)
    assert slot.health.state == NodeState.OPEN
    assert slot.health.cooldown_seconds == expected


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError("unclassified exception"),
        NormalizedError("UNKNOWN_ERROR", "n1"),
        NormalizedError("UNKNOWN_ERROR", "n1", http_status=418),
    ],
)
def test_unknown_errors_leave_node_health_unchanged(error):
    pool = NodePool(
        [Node(name="n1", endpoint="http://a/v1", models=["m"])],
        PoolConfig(failure_threshold=1),
    )
    slot = pool.acquire(model="m")
    assert slot is not None
    pool.record_failure(slot, error)
    pool.release(slot)
    assert slot.health.state == NodeState.CLOSED
    assert slot.health.consecutive_failures == 0


@pytest.mark.parametrize(("code", "status"), [("AUTH_FAILED", 401), ("UNKNOWN_ERROR", None)])
def test_ignored_probe_result_releases_probe_without_opening_node(code, status):
    pool = NodePool([Node(name="n1", endpoint="http://a/v1", models=["m"])])
    slot = pool.slots["n1"]
    slot.health.state = NodeState.OPEN
    slot.health.open_until = time.monotonic() - 1
    slot.health.consecutive_failures = 2
    probe = pool.acquire(model="m")
    assert probe is slot and slot.health.probe_in_flight

    pool.record_failure(probe, NormalizedError(code, "n1", http_status=status))
    assert not slot.health.probe_in_flight
    assert slot.health.state == NodeState.HALF_OPEN
    assert slot.health.consecutive_failures == 2
    assert pool.acquire(model="m") is None
    pool.release(probe)

    next_probe = pool.acquire(model="m")
    assert next_probe is slot and slot.health.probe_in_flight
    pool.record_success(next_probe)
    pool.release(next_probe)
    assert slot.health.state == NodeState.CLOSED
    assert slot.health.consecutive_failures == 0


def test_retry_after_sets_minimum_node_cooldown(monkeypatch):
    monkeypatch.setattr("forgepath.core.pool.random.uniform", lambda *_: 0.8)
    pool = NodePool(
        [Node(name="n1", endpoint="http://a/v1", models=["m1"])],
        PoolConfig(failure_threshold=1, base_cooldown_seconds=60, max_cooldown_seconds=300),
    )
    slot = pool.acquire(model="m1")
    assert slot is not None
    error = NormalizedError("SERVICE_UNAVAILABLE", "n1", http_status=503, retry_after=120.0)
    pool.record_failure(slot, error)
    pool.release(slot)
    assert slot.health.state == NodeState.OPEN
    assert slot.health.cooldown_seconds == 120.0


def _http_error(code: int, body: str = "err") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://x",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


def test_quota_error_falls_back_without_blocking_other_models_on_same_node(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    pool = NodePool(
        [Node(name="node", endpoint="https://node.example/v1", models=["limited", "available"])],
        PoolConfig(failure_threshold=1),
    )
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "spare")
    router = ModelRouter({"coder": [backup]}, node_pool=pool)
    calls = []

    def fake_post(url, payload, **kwargs):
        model = payload["model"]
        calls.append(model)
        if model == "limited":
            raise _http_error(402, json.dumps({"error": {"code": "insufficient_balance"}}))
        return JSONPostResponse({"choices": [{"message": {"content": model}}]})

    monkeypatch.setattr(
        "forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post
    )
    start_request("quota-failover")
    try:
        assert router.complete("coder", "system", "task").provider_used == "backup"
        result = router.complete_messages(
            "coder", [{"role": "user", "content": "task"}],
            role_hint=RoleHint(role="coder", model="available"),
        )
    finally:
        end_request()

    assert (result.provider_used, result.model_used) == ("node", "available")
    assert calls == ["limited", "spare", "available"]
    assert pool.slots["node"].health.state == NodeState.CLOSED

    records = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()]
    [failure] = [record for record in records if record.get("outcome") == "failover"]
    assert (failure["provider"], failure["model"], failure["node"]) == ("node", "limited", "node")
    assert (failure["error_code"], failure["http_status"]) == ("QUOTA_EXCEEDED", 402)
    assert failure["meta"]["provider_code"] == "insufficient_balance"


def test_pool_selects_by_priority():
    pool = NodePool([
        Node(name="n2", endpoint="http://b/v1", models=["m"], priority=2),
        Node(name="n1", endpoint="http://a/v1", models=["m"], priority=1),
    ])
    slot = pool.acquire(model="m")
    assert slot is not None
    assert slot.node.name == "n1"
    pool.release(slot)


def test_pool_selects_least_loaded_when_same_priority():
    pool = NodePool([
        Node(name="n1", endpoint="http://a/v1", models=["m"], priority=1, max_concurrent=2),
        Node(name="n2", endpoint="http://b/v1", models=["m"], priority=1, max_concurrent=2),
    ])
    # occupy one slot on n1
    pool.slots["n1"].active_count = 1
    slot = pool.acquire(model="m")
    assert slot is not None
    assert slot.node.name == "n2"
    pool.release(slot)


def test_pool_selects_by_preferred_tags():
    pool = NodePool([
        Node(name="n1", endpoint="http://a/v1", models=["m"], priority=1, tags={"fast"}),
        Node(name="n2", endpoint="http://b/v1", models=["m"], priority=5, tags={"powerful"}),
    ])
    slot = pool.acquire(model="m", prefer_tags={"powerful"})
    assert slot is not None
    assert slot.node.name == "n2"
    pool.release(slot)


def test_pool_skips_open_cooled_down_node():
    pool = NodePool([
        Node(name="n1", endpoint="http://a/v1", models=["m"], priority=1),
        Node(name="n2", endpoint="http://b/v1", models=["m"], priority=2),
    ])
    pool.slots["n1"].health.state = NodeState.OPEN
    pool.slots["n1"].health.open_until = time.monotonic() + 1000
    slot = pool.acquire(model="m")
    assert slot is not None
    assert slot.node.name == "n2"
    pool.release(slot)


def test_pool_returns_none_when_no_eligible_nodes():
    pool = NodePool([
        Node(name="n1", endpoint="http://a/v1", models=["m"], priority=1),
    ])
    pool.slots["n1"].health.state = NodeState.OPEN
    pool.slots["n1"].health.open_until = time.monotonic() + 1000
    assert pool.acquire(model="m") is None


def test_pool_circuit_breaker_opens_on_failures_and_resets_on_success():
    pool = NodePool([Node(name="n1", endpoint="http://a/v1", models=["m"])], PoolConfig(failure_threshold=2, base_cooldown_seconds=10))
    slot = pool.slots["n1"]
    err = NormalizedError("TIMEOUT", "n1")
    pool.record_failure(slot, error=err)
    assert slot.health.state == NodeState.CLOSED  # below threshold
    pool.record_failure(slot, error=err)
    assert slot.health.state == NodeState.OPEN
    assert slot.health.open_until > time.monotonic()

    # simulate cooldown expiry -> half-open probe allowed
    slot.health.open_until = time.monotonic() - 1
    probe = pool.acquire(model="m")
    assert probe is not None
    assert probe.health.state == NodeState.HALF_OPEN
    pool.record_success(probe, latency_ms=12.0)
    pool.release(probe)
    assert slot.health.state == NodeState.CLOSED
    assert slot.health.consecutive_failures == 0


def test_half_open_probe_failure_reopens_and_increases_cooldown(monkeypatch):
    monkeypatch.setattr("forgepath.core.pool.random.uniform", lambda a, b: 1.0)
    pool = NodePool([Node(name="n1", endpoint="http://a/v1", models=["m"])], PoolConfig(failure_threshold=1, base_cooldown_seconds=10))
    slot = pool.slots["n1"]
    slot.health.state = NodeState.HALF_OPEN
    slot.health.cooldown_seconds = 10.0
    slot.health.consecutive_failures = 1
    probe = pool.acquire(model="m")
    assert probe is not None
    pool.record_failure(probe, error=NormalizedError("NETWORK_ERROR", "n1"))
    pool.release(probe)
    assert slot.health.state == NodeState.OPEN
    assert slot.health.cooldown_seconds >= 20.0  # doubled on probe failure path (bounded by cap logic)


def test_router_pool_fallback_to_chain_when_no_eligible_nodes(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    cfg = AgentConfig.from_dict({
        "providers": {"p1": {"base_url": "http://a/v1", "model": "m1"}},
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
        "nodes": {
            "n1": {"endpoint": "http://n1/v1", "models": ["m1"], "priority": 1}
        },
        "pool": {"max_attempts_per_request": 2},
    })
    router = ModelRouter.from_config(cfg)
    assert router.node_pool is not None
    router.node_pool.slots["n1"].health.state = NodeState.OPEN
    router.node_pool.slots["n1"].health.open_until = time.monotonic() + 1000

    calls = []
    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append((ep.name, ep.base_url))
        return "ok-chain"
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)

    start_request("req-pool-fallback")
    try:
        resp = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    finally:
        end_request()
    assert resp.provider_used == "p1"
    assert calls and calls[0][0] == "p1"


def test_no_nodes_config_keeps_existing_behavior(monkeypatch):
    cfg = AgentConfig.from_dict({
        "providers": {"p1": {"base_url": "http://a/v1", "model": "m1"}},
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
    })
    router = ModelRouter.from_config(cfg)
    assert router.node_pool is None
    calls = []
    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        return "ok"
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert resp.provider_used == "p1"
    assert calls == ["p1"]


def test_router_uses_pool_node_and_records_trace_node(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    cfg = AgentConfig.from_dict({
        "providers": {"p1": {"base_url": "http://a/v1", "model": "m1"}},
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
        "nodes": {
            "local-n1": {"endpoint": "http://n1/v1", "models": ["m-local"], "priority": 1, "tags": ["local"]}
        },
    })
    router = ModelRouter.from_config(cfg)
    calls = []
    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append((ep.name, ep.model, ep.base_url))
        return "ok-node"
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)

    start_request("req-node")
    try:
        resp = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    finally:
        end_request()
    assert resp.provider_used == "local-n1"
    assert calls[0][1] == "m-local"
    trace = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    call_records = [r for r in trace if r.get("role") == "coder" and r.get("outcome") == "success"]
    assert call_records and call_records[0].get("selection_path") == "node"
    assert call_records[0].get("node") == "local-n1"


@pytest.mark.parametrize("exclude_chain", [False, True])
def test_pool_can_satisfy_needs_without_an_eligible_role_chain(monkeypatch, exclude_chain):
    endpoint = ProviderEndpoint("chain", "http://localhost:8000/v1", "m",
                                supports_json_mode=exclude_chain)
    pool = NodePool([
        Node(name="node", endpoint="http://localhost:8001/v1", models=["m"],
             supports_json_mode=True),
    ])
    router = ModelRouter({"coder": [endpoint]}, node_pool=pool)
    post = Mock(return_value='{"answer": "ok"}')
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", post)

    response = router.complete_messages(
        "coder",
        [{"role": "user", "content": "Return JSON."}],
        needs=Needs(json_output=True),
        exclude_providers={"chain"} if exclude_chain else None,
    )

    assert response.provider_used == "node"
    assert post.call_count == 1
    assert pool.slots["node"].active_count == 0
