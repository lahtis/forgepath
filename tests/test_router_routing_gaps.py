from __future__ import annotations

import pytest

from forgepath.core.config import AgentConfig
from forgepath.core.router import ModelRouter


def _offline(monkeypatch, calls):
    def offline_chat(ep, **kwargs):
        calls.append((ep.name, ep.model))
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)


def test_routing_works_when_provider_missing_from_limit_catalog(monkeypatch):
    calls = []
    _offline(monkeypatch, calls)
    cfg = AgentConfig.from_dict({
        "providers": {
            "custom-local": {"base_url": "http://127.0.0.1:11434/v1", "model": "m1", "tier": "local"},
        },
        "roles": {"planner": {"chain": ["custom-local"]}, "coder": {"chain": ["custom-local"]}},
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": True}, "state_db": False},
    })
    router = ModelRouter.from_config(cfg)
    resp = router.complete("planner", "System", "Task")
    assert resp.provider_used == "custom-local"
    assert calls == [("custom-local", "m1")]


def test_config_rejects_role_chain_provider_missing_from_providers():
    with pytest.raises(ValueError, match="unknown provider 'missing-provider'"):
        AgentConfig.from_dict({
            "providers": {
                "local": {"base_url": "http://127.0.0.1:11434/v1", "model": "m1"},
            },
            "roles": {"planner": {"chain": ["missing-provider"]}, "coder": {"chain": ["local"]}},
        })


def test_pool_node_identity_change_is_treated_as_new_node(monkeypatch, tmp_path):
    from forgepath.core.pool import Node, NodePool

    now = [1000.0]
    monkeypatch.setattr("time.time", lambda: now[0])
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    calls = []
    _offline(monkeypatch, calls)

    # Old identity exhausted its RPM window.
    old = Node("old-id", "http://127.0.0.1:11434/v1", models=["local"], rpm_limit=1)
    router_old = ModelRouter({"planner": []}, node_pool=NodePool([old]))
    assert router_old.complete("planner", "System", "Task").provider_used == "old-id"
    with pytest.raises(RuntimeError):
        router_old.complete("planner", "System", "Task")

    # New identity (same endpoint/model) gets a fresh RPM window.
    new = Node("new-id", "http://127.0.0.1:11434/v1", models=["local"], rpm_limit=1)
    router_new = ModelRouter({"planner": []}, node_pool=NodePool([new]))
    assert router_new.complete("planner", "System", "Task").provider_used == "new-id"
    assert calls == [("old-id", "local"), ("new-id", "local")]


def test_role_without_usable_candidate_raises_clear_error(monkeypatch):
    calls = []
    _offline(monkeypatch, calls)

    cfg = AgentConfig.from_dict({
        "providers": {
            "a": {"base_url": "https://a.test/v1", "model": "m1"},
        },
        "roles": {"planner": {"chain": ["a"]}, "coder": {"chain": ["a"]}},
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": False}, "state_db": False},
    })
    router = ModelRouter.from_config(cfg)
    with pytest.raises(RuntimeError, match="No model available for role 'planner'"):
        router.complete("planner", "System", "Task", exclude_providers=["a"])
    assert calls == []
