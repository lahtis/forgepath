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


@pytest.mark.parametrize("role", ["planner", "coder"])
def test_context_budget_is_rebuilt_for_each_fallback(monkeypatch, capsys, role):
    monkeypatch.setenv("FORGEPATH_TRACE_MODEL_START", "1")
    monkeypatch.delenv("FORGEPATH_TRACE_FILE", raising=False)
    from forgepath.core import prompts
    from forgepath.core.token_estimation import estimate_messages_tokens

    cfg = AgentConfig.from_dict({
        "providers": {
            "primary": {
                "base_url": "https://primary.invalid/v1",
                "model": "large",
                "max_ctx": 16_000,
                "models": ["small"],
                "model_switching": True,
                "model_context_windows": {"small": 4096},
            },
            "backup": {
                "base_url": "https://backup.invalid/v1", "model": "tiny", "max_ctx": 2048,
            },
        },
        "roles": {"planner": ["primary", "backup"], "coder": ["primary", "backup"]},
        "agent": {
            "cooldown_seconds": 0, "max_cooldown_seconds": 0,
            "planner_response_tokens": 500, "coder_response_tokens": 900,
        },
    })
    repo_map = "\n".join(f"FILE: component_{index}.py" for index in range(1000))
    task = "Preserve the unique task instruction."
    if role == "planner":
        user = prompts.USER_PLANNER.format(repo_map=repo_map, prompt=task)
    else:
        user = prompts.USER_CODER.format(
            repo_map=repo_map, prompt=task, repo_evidence="Optional git context",
            plan_desc="Implement the selected change.",
            file_context="=== selected.py ===\n" + "\n".join(
                f"{index} | value_{index} = 'source text'" for index in range(500)
            ),
        )

    calls = []

    def offline_chat(ep, messages, **kwargs):
        calls.append((ep, messages))
        if ep.model != "tiny":
            raise RuntimeError("Offline fixture fallback")
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    messages = [{"role": "system", "content": "Keep these instructions."}, {"role": "user", "content": user}]
    response = ModelRouter.from_config(cfg).complete_messages(role, messages, context_budget=True)
    assert response.model_used == "tiny"
    assert [ep.model for ep, _ in calls] == ["large", "small", "tiny"]
    counts = []
    for (ep, sent), window in zip(calls, (16_000, 4096, 2048), strict=True):
        reserve = ep.extra_body["max_tokens"]
        estimated = estimate_messages_tokens(sent, model=ep.model, provider=ep.name)
        assert reserve == (500 if role == "planner" else 900)
        assert estimated + reserve <= window
        assert sent[0] == messages[0]
        assert task in sent[1]["content"]
        if role == "coder":
            assert "Implement the selected change." in sent[1]["content"]
            assert "=== selected.py ===\n0 | value_0" in sent[1]["content"]
        counts.append(len(sent[1]["content"]))
    assert counts[0] > counts[1] > counts[2]
    assert messages[1]["content"] == user
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    reserve = 500 if role == "planner" else 900
    for relevant in (
        [event for event in events if event.get("event") == "model_call_started"],
        [event for event in events if "outcome" in event],
    ):
        assert [(event["model"], event["meta"]["context_window"], event["meta"]["response_reserve"])
                for event in relevant] == [("large", 16_000, reserve), ("small", 4096, reserve), ("tiny", 2048, reserve)]
        for event, (ep, sent) in zip(relevant, calls, strict=True):
            meta = event["meta"]
            assert meta["estimated_input_tokens"] == estimate_messages_tokens(
                sent, model=ep.model, provider=ep.name,
            )
            if ep.model == "large":
                assert meta["trimmed_context"] == {}
            else:
                assert meta["trimmed_context"]["repo_map"] > 0
                if role == "coder":
                    assert meta["trimmed_context"]["file_context"] > 0




def test_context_budget_skips_a_model_that_cannot_fit_required_instructions(monkeypatch):
    cfg = AgentConfig.from_dict({
        "providers": {
            "small": {"base_url": "https://small.invalid/v1", "model": "small", "max_ctx": 32},
            "large": {"base_url": "https://large.invalid/v1", "model": "large", "max_ctx": 4096},
        },
        "roles": {"planner": ["small", "large"], "coder": ["large"]},
    })
    calls = []

    def offline_chat(ep, messages, **kwargs):
        calls.append(ep.model)
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    response = ModelRouter.from_config(cfg).complete_messages(
        "planner",
        [{"role": "user", "content": "Required instructions. " * 100}],
        context_budget=True,
    )
    assert response.model_used == "large"
    assert calls == ["large"]


def test_model_switching_prefers_dynamic_models_over_static(monkeypatch) -> None:
    cfg = AgentConfig.from_dict({
        "providers": {
            "p1": {
                "base_url": "https://example.invalid/v1",
                "model": "model-a",
                "models": ["model-a", "model-static"],
                "model_switching": True,
                "api_key_env": "",
            },
        },
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
        "agent": {"cooldown_seconds": 0, "max_cooldown_seconds": 0},
    })
    router = ModelRouter.from_config(cfg)
    monkeypatch.setattr(router, "_available_models", lambda ep: ["model-a", "model-dynamic", "model-dynamic-2"])

    calls = []

    def fake_post_chat_completion(ep, messages, timeout=120, temperature=None, extra_body=None, **kwargs):
        calls.append((ep.name, ep.model))
        if ep.model == "model-a":
            raise RuntimeError("boom")
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post_chat_completion)
    res = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert (res.provider_used, res.model_used) == ("p1", "model-dynamic")
    assert calls == [("p1", "model-a"), ("p1", "model-dynamic")]


def test_model_switching_falls_back_to_static_when_dynamic_empty(monkeypatch) -> None:
    cfg = AgentConfig.from_dict({
        "providers": {
            "p1": {
                "base_url": "https://example.invalid/v1",
                "model": "model-a",
                "models": ["model-a", "model-static"],
                "model_switching": True,
                "api_key_env": "",
            },
        },
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
        "agent": {"cooldown_seconds": 0, "max_cooldown_seconds": 0},
    })
    router = ModelRouter.from_config(cfg)
    monkeypatch.setattr(router, "_available_models", lambda ep: [])

    calls = []

    def fake_post_chat_completion(ep, messages, timeout=120, temperature=None, extra_body=None, **kwargs):
        calls.append((ep.name, ep.model))
        if ep.model == "model-a":
            raise RuntimeError("boom")
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post_chat_completion)
    res = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert (res.provider_used, res.model_used) == ("p1", "model-static")
    assert calls == [("p1", "model-a"), ("p1", "model-static")]


def test_stale_configured_model_warns_and_switches_before_first_request(monkeypatch) -> None:
    cfg = AgentConfig.from_dict({
        "providers": {
            "p1": {
                "base_url": "https://example.invalid/v1",
                "model": "qwen2.5-coder:14b",
                "model_switching": True,
                "api_key_env": "",
            },
        },
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
        "agent": {"cooldown_seconds": 0, "max_cooldown_seconds": 0, "model_policy": "dynamic-first"},
    })
    router = ModelRouter.from_config(cfg)
    monkeypatch.setattr(router, "_available_models", lambda ep: ["qwen2.5-coder:7b", "llama3:8b"])
    events = []
    monkeypatch.setattr("forgepath.core.router.record_event", lambda name, **kw: events.append((name, kw)))

    calls = []

    def fake_post_chat_completion(ep, messages, timeout=120, temperature=None, extra_body=None, **kwargs):
        calls.append((ep.name, ep.model))
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post_chat_completion)
    res = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert res.model_used == "qwen2.5-coder:7b"
    assert calls[0] == ("p1", "qwen2.5-coder:7b")
    stale = [e for e in events if e[0] == "stale_model_detected"]
    assert stale
    assert stale[0][1]["configured_model"] == "qwen2.5-coder:14b"
    assert stale[0][1]["suggested_model"] == "qwen2.5-coder:7b"


def test_stale_configured_model_does_not_switch_when_static_only(monkeypatch) -> None:
    cfg = AgentConfig.from_dict({
        "providers": {
            "p1": {
                "base_url": "https://example.invalid/v1",
                "model": "qwen2.5-coder:14b",
                "model_switching": True,
                "api_key_env": "",
            },
        },
        "roles": {"planner": {"chain": ["p1"]}, "coder": {"chain": ["p1"]}},
        "agent": {"cooldown_seconds": 0, "max_cooldown_seconds": 0, "model_policy": "static-only"},
    })
    router = ModelRouter.from_config(cfg)

    def fail_fetch(ep):
        raise AssertionError("dynamic model fetch should not run in static-only mode")

    monkeypatch.setattr(router, "_available_models", fail_fetch)
    calls = []

    def fake_post_chat_completion(ep, messages, timeout=120, temperature=None, extra_body=None, **kwargs):
        calls.append((ep.name, ep.model))
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post_chat_completion)
    res = router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    assert res.model_used == "qwen2.5-coder:14b"
    assert calls == [("p1", "qwen2.5-coder:14b")]


def test_provider_endpoint_preserves_configured_model_when_cloned() -> None:
    from dataclasses import replace

    from forgepath.core.providers.openai_compat import ProviderEndpoint

    ep = ProviderEndpoint(name="p", base_url="http://x/v1", model="configured")
    alt = replace(ep, model="dynamic")
    assert ep.configured_model == "configured"
    assert alt.configured_model == "configured"
    assert alt.model == "dynamic"


def test_non_chat_model_name_filter_rejects_audio_music_image_specialties() -> None:
    from forgepath.core.router import _is_likely_chat_model_name

    assert not _is_likely_chat_model_name("hexgrad/kokoro-82m:free")
    assert not _is_likely_chat_model_name("google/lyria-4")
    assert not _is_likely_chat_model_name("google/gemini-nano-banana-3")
    assert not _is_likely_chat_model_name("openai/whisper-large-v3")
    assert not _is_likely_chat_model_name("some-tts-model")
    assert _is_likely_chat_model_name("openai/gpt-oss-120b:free")
    assert _is_likely_chat_model_name("google/gemma-4-26b-a4b-it")
    assert _is_likely_chat_model_name("qwen2.5-coder:7b")
