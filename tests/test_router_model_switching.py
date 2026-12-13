import json

import pytest

from forgepath.core.config import AgentConfig
from forgepath.core.router import ModelRouter


@pytest.mark.parametrize("fail_alternate", [False, True])
def test_model_switching_tries_alternate_model_before_next_provider(monkeypatch, capsys, fail_alternate) -> None:
    monkeypatch.setenv("FORGEPATH_TRACE_MODEL_START", "1")
    monkeypatch.delenv("FORGEPATH_TRACE_FILE", raising=False)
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
        if ep.model == "model-a" or (fail_alternate and ep.model == "model-b"):
            raise RuntimeError("boom")
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post_chat_completion)
    res = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    expected = [("p1", "model-a"), ("p1", "model-b")]
    if fail_alternate:
        expected.append(("p2", "model-c"))
    assert (res.provider_used, res.model_used) == expected[-1]
    assert calls == expected

    events = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    starts = [event for event in events if event.get("event") == "model_call_started"]
    assert [(event["provider"], event["model"]) for event in starts] == expected
    outcomes = [event for event in events if "outcome" in event]
    assert [(event["provider"], event["model"]) for event in outcomes] == expected
    assert all(event.get("error_code") for event in outcomes[:-1])
    assert outcomes[-1]["outcome"] == "success"
