from __future__ import annotations

from forgepath.core.config import AgentConfig
from forgepath.core.router import ModelRouter


def _cfg() -> AgentConfig:
    return AgentConfig.from_dict({
        "providers": {
            "planner-primary": {"base_url": "https://planner.test/v1", "model": "p-main"},
            "planner-fallback": {"base_url": "https://planner-fb.test/v1", "model": "p-fb"},
            "coder-primary": {"base_url": "https://coder.test/v1", "model": "c-main"},
            "coder-fallback": {"base_url": "https://coder-fb.test/v1", "model": "c-fb"},
            "tester-primary": {"base_url": "https://tester.test/v1", "model": "t-main"},
            "tester-fallback": {"base_url": "https://tester-fb.test/v1", "model": "t-fb"},
        },
        "roles": {
            "planner": {"chain": ["planner-primary", "planner-fallback"]},
            "coder": {"chain": ["coder-primary", "coder-fallback"]},
            "tester": {"chain": ["tester-primary", "tester-fallback"]},
        },
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": False}, "state_db": False},
    })


def test_each_role_uses_its_own_chain_and_fallback(monkeypatch):
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append((ep.name, ep.model))
        if ep.name.endswith("-primary"):
            raise RuntimeError(f"{ep.name} unavailable")
        return f"ok:{ep.name}"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)

    router = ModelRouter.from_config(_cfg())

    planner = router.complete("planner", "System", "Task")
    coder = router.complete("coder", "System", "Task")
    tester = router.complete("tester", "System", "Task")

    assert (planner.provider_used, planner.model_used) == ("planner-fallback", "p-fb")
    assert (coder.provider_used, coder.model_used) == ("coder-fallback", "c-fb")
    assert (tester.provider_used, tester.model_used) == ("tester-fallback", "t-fb")

    assert calls == [
        ("planner-primary", "p-main"),
        ("planner-fallback", "p-fb"),
        ("coder-primary", "c-main"),
        ("coder-fallback", "c-fb"),
        ("tester-primary", "t-main"),
        ("tester-fallback", "t-fb"),
    ]


def test_role_chains_do_not_cross_use_other_roles_fallbacks(monkeypatch):
    calls = []

    def offline_chat(ep, **kwargs):
        calls.append(ep.name)
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)

    router = ModelRouter.from_config(_cfg())
    router.complete("planner", "System", "Task")
    router.complete("coder", "System", "Task")
    router.complete("tester", "System", "Task")

    # Primary providers are healthy, so each role stays in its own chain.
    assert calls == ["planner-primary", "coder-primary", "tester-primary"]
