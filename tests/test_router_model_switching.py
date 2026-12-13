from forgepath.core.config import AgentConfig
from forgepath.core.router import ModelRouter


def test_model_switching_tries_alternate_model_before_next_provider(monkeypatch) -> None:
    cfg = AgentConfig.from_dict({
        "providers": {
            "p1": {
                "base_url": "https://example.invalid/v1",
                "model": "model-a",
                "models": ["model-a", "model-b"],
                "model_switching": True,
                "api_key_env": "",
            },
            "p2": {
                "base_url": "https://other.invalid/v1",
                "model": "model-c",
                "api_key_env": "",
            },
        },
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1", "p2"]}},
        "agent": {"cooldown_seconds": 0, "max_cooldown_seconds": 0},
    })
    router = ModelRouter.from_config(cfg)

    calls = []

    def fake_post_chat_completion(ep, messages, timeout=120, temperature=None, extra_body=None, **kwargs):
        calls.append((ep.name, ep.model))
        if ep.model == "model-a":
            raise RuntimeError("boom")
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post_chat_completion)
    res = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert res.provider_used == "p1"
    assert res.model_used == "model-b"
    assert calls == [("p1", "model-a"), ("p1", "model-b")]
