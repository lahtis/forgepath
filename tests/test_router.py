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
