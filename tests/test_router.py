import io
import urllib.error

import pytest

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


def test_complete_uses_first_success(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)

    calls = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append(ep.name)
        if ep.name == "p1":
            return "ok1"
        return "ok2"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u")
    assert resp.content == "ok1"
    assert resp.provider_used == "p1"
    assert calls == ["p1"]


def test_fallback_and_missing_env(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", api_key_env="MISSING_KEY")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"planner": [ep1, ep2]}, cooldown_seconds=60)

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        return f"from-{ep.name}"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete("planner", "s", "u")
    assert resp.provider_used == "p2"


def test_cooldown_on_rate_limit_then_fallback(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=900)

    state = {"count": 0}

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        if ep.name == "p1":
            state["count"] += 1
            raise _http_error(429, "rate limit")
        return "ok2"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)

    resp1 = router.complete("coder", "s", "u")
    assert resp1.provider_used == "p2"
    assert state["count"] == 1

    # p1 should be on cooldown now, so not called again
    resp2 = router.complete("coder", "s", "u")
    assert resp2.provider_used == "p2"
    assert state["count"] == 1


def test_all_fail_raises(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    def fake_post(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    with pytest.raises(RuntimeError, match="Kaikki roolin 'coder' mallit epäonnistuivat"):
        router.complete("coder", "s", "u")


def test_unknown_role():
    router = ModelRouter({}, cooldown_seconds=60)
    with pytest.raises(ValueError, match="Tuntematon rooli"):
        router.complete("nope", "s", "u")


def test_needs_filters_candidates(monkeypatch):
    from coding_agent.core.router import Needs

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", supports_json_mode=False)
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2", supports_json_mode=True)
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)

    calls = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append(ep.name)
        return '{"ok": true}'

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u", needs=Needs(json_output=True))
    assert resp.provider_used == "p2"
    assert calls == ["p2"]


def test_needs_raises_when_no_capable_model():
    from coding_agent.core.router import Needs

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", supports_tools=False)
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    with pytest.raises(RuntimeError, match="täyttää vaatimukset"):
        router.complete("coder", "s", "u", needs=Needs(tools=True))


def test_needs_json_output_unknown_capability_is_allowed(monkeypatch):
    from coding_agent.core.router import Needs

    ep = ProviderEndpoint("p1", "http://a/v1", "m1", supports_json_mode=None)
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)
    monkeypatch.setattr(
        "coding_agent.core.router.post_chat_completion",
        lambda *a, **k: '{"ok": true}',
    )
    resp = router.complete("coder", "s", "u", needs=Needs(json_output=True))
    assert resp.provider_used == "p1"


def test_needs_json_output_explicit_false_is_rejected():
    from coding_agent.core.router import Needs

    ep = ProviderEndpoint("p1", "http://a/v1", "m1", supports_json_mode=False)
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)
    with pytest.raises(RuntimeError, match="täyttää vaatimukset"):
        router.complete("coder", "s", "u", needs=Needs(json_output=True))


def test_validator_repairs_then_succeeds(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    outputs = iter(["not-json", '{"ok": true}'])
    seen_messages = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        seen_messages.append(messages)
        return next(outputs)

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages(
        "coder",
        [{"role": "user", "content": "return json"}],
        validator=lambda t: t.strip().startswith("{"),
    )
    assert resp.content == '{"ok": true}'
    assert len(seen_messages) == 2
    # repair attempt should include previous assistant output and repair instruction
    assert seen_messages[1][-2]["role"] == "assistant"
    assert "validointia" in seen_messages[1][-1]["content"].lower()


def test_validator_exhaustion_falls_back(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)

    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        if ep.name == "p1":
            return "bad"
        return "good"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages(
        "coder",
        [{"role": "user", "content": "x"}],
        validator=lambda t: t == "good",
    )
    assert resp.provider_used == "p2"
    # p1 tried twice (initial + repair), p2 once
    assert calls == ["p1", "p1", "p2"]


def test_config_hot_reload_updates_router(tmp_path, monkeypatch):
    from coding_agent.core.config import AgentConfig
    from coding_agent.core.router import ModelRouter

    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        """
[providers.p1]
base_url = "http://a/v1"
model = "m1"

[roles.planner]
chain = ["p1"]
[roles.coder]
chain = ["p1"]

[agent]
hot_reload = true
""".strip(),
        encoding="utf-8",
    )
    config = AgentConfig.load(cfg_path)
    router = ModelRouter.from_config(config)
    assert router.hot_reload is True
    assert [ep.name for ep in router.role_chains["coder"]] == ["p1"]

    cfg_path.write_text(
        """
[providers.p2]
base_url = "http://b/v1"
model = "m2"

[roles.planner]
chain = ["p2"]
[roles.coder]
chain = ["p2"]

[agent]
hot_reload = true
""".strip(),
        encoding="utf-8",
    )
    import os
    st = cfg_path.stat()
    os.utime(cfg_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    changed = router._reload_config_if_changed()
    assert changed is True
    assert [ep.name for ep in router.role_chains["coder"]] == ["p2"]
    assert router.provider_endpoints["p2"].model == "m2"


def test_exclude_providers_skips_to_next(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)
    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        return f"ok-{ep.name}"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages("coder", [{"role": "user", "content": "x"}], exclude_providers={"p1"})
    assert resp.provider_used == "p2"
    assert calls == ["p2"]


def test_exclude_providers_all_excluded_raises(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", lambda *a, **k: "ok")
    with pytest.raises(RuntimeError, match="excluded_providers"):
        router.complete("coder", "s", "u", exclude_providers=["p1"])


def test_validation_exhausted_error_has_provider_used(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    monkeypatch.setattr(
        "coding_agent.core.router.post_chat_completion",
        lambda *a, **k: "bad",
    )
    with pytest.raises(RuntimeError) as ei:
        router.complete_messages(
            "coder",
            [{"role": "user", "content": "x"}],
            validator=lambda t: t == "good",
        )
    err = ei.value
    assert getattr(err, "validation_exhausted", False) is True
    assert getattr(err, "provider_used", None) == "p1"
