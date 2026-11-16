import io
import json
import time
import urllib.error

from coding_agent.core.config import AgentConfig
from coding_agent.core.observability import end_request, start_request
from coding_agent.core.pool import Node, NodePool, NodeState, PoolConfig
from coding_agent.core.router import ModelRouter


def _http_error(code: int, body: str = "err") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://x",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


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
    err = RuntimeError("boom")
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
    monkeypatch.setattr("coding_agent.core.pool.random.uniform", lambda a, b: 1.0)
    pool = NodePool([Node(name="n1", endpoint="http://a/v1", models=["m"])], PoolConfig(failure_threshold=1, base_cooldown_seconds=10))
    slot = pool.slots["n1"]
    slot.health.state = NodeState.HALF_OPEN
    slot.health.cooldown_seconds = 10.0
    slot.health.consecutive_failures = 1
    probe = pool.acquire(model="m")
    assert probe is not None
    pool.record_failure(probe, error=RuntimeError("still down"))
    pool.release(probe)
    assert slot.health.state == NodeState.OPEN
    assert slot.health.cooldown_seconds >= 20.0  # doubled on probe failure path (bounded by cap logic)


def test_router_pool_fallback_to_chain_when_no_eligible_nodes(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("CODING_AGENT_TRACE_FILE", str(trace_file))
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
    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)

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
    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert resp.provider_used == "p1"
    assert calls == ["p1"]


def test_router_uses_pool_node_and_records_trace_node(monkeypatch, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("CODING_AGENT_TRACE_FILE", str(trace_file))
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
    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)

    start_request("req-node")
    try:
        resp = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    finally:
        end_request()
    assert resp.provider_used == "local-n1"
    assert calls[0][1] == "m-local"
    trace = [json.loads(l) for l in trace_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    call_records = [r for r in trace if r.get("role") == "coder" and r.get("outcome") == "success"]
    assert call_records and call_records[0].get("selection_path") == "node"
    assert call_records[0].get("node") == "local-n1"
