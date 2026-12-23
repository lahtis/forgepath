import io
import json
import time
import urllib.error
from types import SimpleNamespace

import pytest

from forgepath.core.json_utils import parse_edits_json
from forgepath.core.providers.openai_compat import (
    ProviderEndpoint,
    ProviderResponseError,
    post_chat_completion_result,
)
from forgepath.core.router import ModelRouter, ProvidersUnavailableError
from forgepath.core.utils import SafeHTTPError
from forgepath.core.utils.safe_http_common import JSONPostResponse


def _http_error(code: int, body: str = "err") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://x",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


def test_successful_completion_with_metadata_skips_error_parser(monkeypatch):
    endpoint = ProviderEndpoint("provider", "https://provider.example/v1", "m")
    payload = {
        "type": "message",
        "code": "request_metadata",
        "status": "completed",
        "choices": [{"message": {"content": "ok"}}],
    }

    def unexpected_parser(*args, **kwargs):
        pytest.fail("The error parser was constructed for successful completion metadata")

    monkeypatch.setattr("forgepath.core.providers.openai_compat.ErrorParser", unexpected_parser)
    monkeypatch.setattr(
        "forgepath.core.providers.openai_compat._post_json_via_safe_utils",
        lambda *_args, **_kwargs: JSONPostResponse(payload),
    )
    assert post_chat_completion_result(endpoint, "key", "s", "u").content == "ok"


@pytest.mark.parametrize(
    ("fields", "expected_code", "expected_status", "response_status"),
    [
        ({"code": 429}, "RATE_LIMIT_EXCEEDED", 429, 200),
        ({"status": "429"}, "RATE_LIMIT_EXCEEDED", 429, 200),
        ({"type": "error", "code": "FreeUsageLimitError"}, "DAILY_LIMIT_EXCEEDED", 200, None),
    ],
)
def test_completion_with_choices_still_reports_explicit_error(
    monkeypatch, fields, expected_code, expected_status, response_status
):
    endpoint = ProviderEndpoint("provider", "https://provider.example/v1", "m")
    payload = {"choices": [{"message": {"content": "partial"}}], **fields}
    monkeypatch.setattr(
        "forgepath.core.providers.openai_compat._post_json_via_safe_utils",
        lambda *_args, **_kwargs: JSONPostResponse(payload, retry_after_header="60"),
    )

    with pytest.raises(ProviderResponseError) as caught:
        post_chat_completion_result(endpoint, "key", "s", "u")

    error = caught.value.normalized
    assert (error.code, error.http_status, error.response_http_status, error.retry_after) == (
        expected_code, expected_status, response_status, 60.0,
    )


@pytest.mark.parametrize(
    ("name", "base_url", "expected"),
    [
        ("local", "http://127.0.0.1:8000/v1", "ACCESS_DENIED"),
        ("local-gateway", "https://gateway.example/v1", "ACCESS_DENIED"),
        ("local_gateway", "https://gateway.example/v1", "ACCESS_DENIED"),
        ("ollama-local", "http://localhost:11434/v1", "AUTH_FAILED"),
        ("generic-gateway", "http://localhost:8000/v1", "AUTH_FAILED"),
        ("gateway", "https://local-gateway.example/v1", "AUTH_FAILED"),
    ],
)
def test_router_selects_local_error_mapping_by_explicit_provider_name(name, base_url, expected):
    endpoint = ProviderEndpoint(name, base_url, "m")
    router = ModelRouter({"coder": [endpoint]})
    assert router._normalize_error(endpoint, _http_error(401)).code == expected


def test_error_parser_is_reused_by_provider_name_and_url(monkeypatch):
    from forgepath.core.errors import ErrorParser

    created = []

    def create_parser(*, provider, config):
        created.append(provider)
        return ErrorParser(provider, config)

    monkeypatch.setattr("forgepath.core.router.ErrorParser", create_parser)
    endpoint = ProviderEndpoint("gateway", "https://primary.example/v1", "m")
    alternate_model = ProviderEndpoint(endpoint.name, endpoint.base_url, "other")
    moved = ProviderEndpoint(endpoint.name, "https://backup.example/v1", "m")
    router = ModelRouter({"coder": [endpoint]})

    for candidate in (endpoint, alternate_model, endpoint, moved):
        error = router._normalize_error(candidate, _http_error(402))
        assert error.code == "QUOTA_EXCEEDED"
    assert created == ["gateway", "gateway"]


@pytest.mark.parametrize(
    ("status", "body", "code", "cooldown"),
    [
        (402, None, "QUOTA_EXCEEDED", 300),
        (402, {"error": {"code": "insufficient_credits"}}, "QUOTA_EXCEEDED", 300),
        (403, {"error": {"code": "model_requires_paid_plan"}}, "MODEL_REQUIRES_PAID_PLAN", 86400),
        (403, {"error": {"type": "permission_error"}}, "ACCESS_DENIED", 0),
        (403, {"error": {"type": "FreeTierError"}}, "AUTH_BLOCKED", 0),
        (422, {"error": {"message": "Endpoint is unavailable"}}, "ENDPOINT_UNAVAILABLE", 60),
        (422, {"error": "The endpoint is unavailable for this model"}, "ENDPOINT_UNAVAILABLE", 60),
        (422, {"error": {"message": "Invalid temperature"}}, "INVALID_REQUEST", 0),
        (429, {"error": {"code": "free_daily_limit_reached"}}, "DAILY_LIMIT_EXCEEDED", 86400),
        (429, {"error": {"type": "FreeUsageLimitError"}}, "DAILY_LIMIT_EXCEEDED", 86400),
        (429, {"error": {"code": "concurrency_limit_reached"}}, "CONCURRENCY_LIMIT_EXCEEDED", 5),
        (429, {"error": {"type": "insufficient_quota"}}, "QUOTA_EXCEEDED", 300),
        (400, {"type": "error", "error": {"type": "MissingSessionID"}}, "MISSING_SESSION_ID", 0),
        (200, {"error": {"type": "MissingSessionID"}}, "MISSING_SESSION_ID", 0),
        (200, {"error": {"code": 500}}, "UNKNOWN_ERROR", 0),
    ],
)
def test_provider_error_falls_back_with_matching_cooldown(monkeypatch, status, body, code, cooldown):
    primary = ProviderEndpoint("primary", "https://primary.example/v1", "m")
    alias = ProviderEndpoint("alias", primary.base_url, primary.model)
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "m")
    router = ModelRouter(
        {"coder": [primary, alias, backup]}, cooldown_seconds=60, max_cooldown_seconds=300
    )
    calls = []

    def fake_post(url, payload, **kwargs):
        calls.append(url)
        if url.startswith(primary.base_url):
            if status == 200:
                return JSONPostResponse(body)
            raise SafeHTTPError(
                "API error",
                kind="http_status",
                status_code=status,
                response_body=json.dumps(body) if body is not None else None,
            )
        return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_: 1.0)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: 100_000.0)

    assert router.complete("coder", "s", "u").provider_used == "backup"
    assert calls == [f"{primary.base_url}/chat/completions", f"{backup.base_url}/chat/completions"]
    health = router._get_health(primary)
    assert health.last_error_code == code
    assert health.open_until == (100_000.0 + cooldown if cooldown else 0.0)
    calls.clear()
    assert router.complete("coder", "s", "u").provider_used == "backup"
    expected = [f"{backup.base_url}/chat/completions"]
    if cooldown == 0:
        expected.insert(0, f"{primary.base_url}/chat/completions")
    assert calls == expected


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize(
    ("status", "body", "delay", "effective_status", "expected_cooldown"),
    [
        (503, {"error": {"code": "server_error"}}, "120", 503, 120.0),
        (429, {"error": {"code": "concurrency_limit_reached"}}, "900", 429, 300.0),
        (429, {"error": {"code": "FreeUsageLimitError"}}, "600", 429, 600.0),
        (200, {"status": 429, "error": {"type": "FreeUsageLimitError"}}, "600", 429, 600.0),
        (200, {"code": 429}, "120", 429, 120.0),
        (200, {"status": 402, "error": {"code": "insufficient_quota"}}, "60", 402, 300.0),
        (201, {"status": 429, "error": {"type": "FreeUsageLimitError"}}, "600", 429, 600.0),
        (202, {"code": 429}, "120", 429, 120.0),
    ],
)
def test_retry_after_survives_http_transport_and_controls_routing(
    monkeypatch, tmp_path, local, status, body, delay, effective_status, expected_cooldown
):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    if local:
        primary_url, backup_url = "http://127.0.0.1:8080/v1", "http://127.0.0.1:8000/v1"
        opener = "forgepath.core.utils.safe_local_http.safe_local_urlopen"
    else:
        primary_url, backup_url = "https://primary.example/v1", "https://backup.example/v1"
        opener = "forgepath.core.utils.safe_http.safe_urlopen"
        monkeypatch.setattr("forgepath.core.providers.openai_compat.is_safe_url", lambda _: True)
        monkeypatch.setattr("forgepath.core.utils.safe_http.is_safe_url", lambda _: True)

    calls = []

    def fake_open(request, **kwargs):
        calls.append(request.full_url)
        headers = {"Content-Type": "application/json"}
        if request.full_url.startswith(primary_url):
            headers["rEtRy-AfTeR"] = delay
            headers["X-RateLimit-Remaining-Tokens"] = "1024"
            response = io.BytesIO(json.dumps(body).encode())
            if status >= 400:
                raise urllib.error.HTTPError(request.full_url, status, "Busy", headers, response)
            response.status = status
        else:
            response = io.BytesIO(b'{"choices": [{"message": {"content": "ok"}}]}')
            response.status = 200
        response.headers = headers
        return response

    monkeypatch.setattr(opener, fake_open)
    monkeypatch.setattr("forgepath.core.router.time.monotonic", lambda: 1000.0)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_: 0.8)
    primary = ProviderEndpoint("primary", primary_url, "m")
    backup = ProviderEndpoint("backup", backup_url, "spare")
    router = ModelRouter(
        {"coder": [primary, backup]}, cooldown_seconds=60, max_cooldown_seconds=300
    )

    started = time.time()
    assert router.complete("coder", "system", "task").provider_used == "backup"
    assert calls == [f"{primary_url}/chat/completions", f"{backup_url}/chat/completions"]
    assert router._get_health(primary).open_until == 1000 + expected_cooldown
    trace = [json.loads(line) for line in trace_file.read_text(encoding="utf-8").splitlines()]
    [cooldown_event] = [entry for entry in trace if entry.get("event") == "circuit_open"]
    assert cooldown_event["provider"] == "primary" and cooldown_event["model"] == "m"
    assert cooldown_event["cooldown_seconds"] == expected_cooldown
    assert started <= cooldown_event["timestamp"] <= time.time()
    [failure] = [entry for entry in trace if entry.get("outcome") == "failover"]
    assert failure["http_status"] == effective_status
    assert failure["rate_limits"]["tokens_remaining"] == 1024
    assert failure["rate_limits"]["raw_headers"]["x-ratelimit-remaining-tokens"] == "1024"
    assert failure["meta"]["retry_after"] == float(delay)
    assert failure["meta"].get("response_http_status") == (
        status if status != effective_status else None
    )
    if status == 201:
        assert failure["error_code"] == "DAILY_LIMIT_EXCEEDED"
        assert failure["meta"]["provider_code"] == "FreeUsageLimitError"


def test_transport_failure_reaches_router_after_one_post(monkeypatch):
    primary = ProviderEndpoint("primary", "https://primary.example/v1", "m")
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "spare")
    router = ModelRouter({"coder": [primary, backup]})
    calls = []

    def fake_post(url, payload, **kwargs):
        calls.append(url)
        if url.startswith(primary.base_url):
            raise SafeHTTPError("timed out", kind="timeout")
        return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post)
    monkeypatch.setattr("forgepath.core.providers.openai_compat.time.sleep", lambda _: None)

    assert router.complete("coder", "system", "task").provider_used == "backup"
    assert calls == [f"{primary.base_url}/chat/completions", f"{backup.base_url}/chat/completions"]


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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete("planner", "s", "u")
    assert resp.provider_used == "p2"


def test_optional_missing_api_key_allows_keyless_call(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", api_key_env="MISSING_KEY", api_key_optional=True)
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    seen: dict[str, str] = {}

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        seen["key"] = api_key
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "p1"
    assert seen["key"] == ""


def test_optional_api_key_uses_env_when_present(monkeypatch):
    monkeypatch.setenv("OPTIONAL_KEY_PRESENT", "secret")
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", api_key_env="OPTIONAL_KEY_PRESENT", api_key_optional=True)
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    seen: dict[str, str] = {}

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        seen["key"] = api_key
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "p1"
    assert seen["key"] == "secret"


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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)

    resp1 = router.complete("coder", "s", "u")
    assert resp1.provider_used == "p2"
    assert state["count"] == 1

    # p1 should be on cooldown now, so not called again
    resp2 = router.complete("coder", "s", "u")
    assert resp2.provider_used == "p2"
    with pytest.raises(ProvidersUnavailableError, match="cooldown"):
        router.complete("coder", "s", "u", exclude_providers={"p2"})
    assert state["count"] == 1


def test_all_fail_raises(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    def fake_post(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    with pytest.raises(RuntimeError, match="All models for role 'coder' failed"):
        router.complete("coder", "s", "u")


def test_unknown_role():
    router = ModelRouter({}, cooldown_seconds=60)
    with pytest.raises(ValueError, match="Unknown role"):
        router.complete("nope", "s", "u")


def test_needs_filters_candidates(monkeypatch):
    from forgepath.core.router import Needs

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", supports_json_mode=False)
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2", supports_json_mode=True)
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)

    calls = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append(ep.name)
        return '{"ok": true}'

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u", needs=Needs(json_output=True))
    assert resp.provider_used == "p2"
    assert calls == ["p2"]


def test_needs_raises_when_no_capable_model():
    from forgepath.core.router import Needs

    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1", supports_tools=False)
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    with pytest.raises(RuntimeError, match="meets the requirements"):
        router.complete("coder", "s", "u", needs=Needs(tools=True))


def test_needs_json_output_unknown_capability_is_allowed(monkeypatch):
    from forgepath.core.router import Needs

    ep = ProviderEndpoint("p1", "http://a/v1", "m1", supports_json_mode=None)
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)
    monkeypatch.setattr(
        "forgepath.core.router.post_chat_completion",
        lambda *a, **k: '{"ok": true}',
    )
    resp = router.complete("coder", "s", "u", needs=Needs(json_output=True))
    assert resp.provider_used == "p1"


def test_needs_json_output_explicit_false_is_rejected():
    from forgepath.core.router import Needs

    ep = ProviderEndpoint("p1", "http://a/v1", "m1", supports_json_mode=False)
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)
    with pytest.raises(RuntimeError, match="meets the requirements"):
        router.complete("coder", "s", "u", needs=Needs(json_output=True))


def test_validator_repairs_then_succeeds(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)

    outputs = iter(["not-json", '{"ok": true}'])
    seen_messages = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        seen_messages.append(messages)
        return next(outputs)

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages(
        "coder",
        [{"role": "user", "content": "return json"}],
        validator=lambda t: t.strip().startswith("{"),
    )
    assert resp.content == '{"ok": true}'
    assert len(seen_messages) == 2
    # repair attempt should include previous assistant output and repair instruction
    assert seen_messages[1][-2]["role"] == "assistant"
    assert "failed validation" in seen_messages[1][-1]["content"].lower()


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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages(
        "coder",
        [{"role": "user", "content": "x"}],
        validator=lambda t: t == "good",
    )
    assert resp.provider_used == "p2"
    # p1 tried twice (initial + repair), p2 once
    assert calls == ["p1", "p1", "p2"]


def test_config_hot_reload_updates_router(tmp_path, monkeypatch):
    from forgepath.core.config import AgentConfig
    from forgepath.core.router import ModelRouter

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
lan_allowlist = ["192.168.50.20"]
""".strip(),
        encoding="utf-8",
    )
    config = AgentConfig.load(cfg_path)
    router = ModelRouter.from_config(config)
    assert router.hot_reload is True
    assert [ep.name for ep in router.role_chains["coder"]] == ["p1"]
    old_endpoint = router.provider_endpoints["p1"]
    assert router.lan_allowlist == old_endpoint.lan_allowlist == ("192.168.50.20",)
    router._normalize_error(old_endpoint, _http_error(503))
    assert router._parser_cache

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
    assert router.lan_allowlist == router.provider_endpoints["p2"].lan_allowlist == ()
    assert not router._parser_cache


def test_exclude_providers_skips_to_next(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60)
    calls = []

    def fake_post(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        calls.append(ep.name)
        return f"ok-{ep.name}"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete_messages("coder", [{"role": "user", "content": "x"}], exclude_providers={"p1"})
    assert resp.provider_used == "p2"
    assert calls == ["p2"]


def test_exclude_providers_all_excluded_raises(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", lambda *a, **k: "ok")
    with pytest.raises(RuntimeError, match="excluded_providers"):
        router.complete("coder", "s", "u", exclude_providers=["p1"])


def test_validation_exhausted_error_has_provider_used(monkeypatch):
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60)
    monkeypatch.setattr(
        "forgepath.core.router.post_chat_completion",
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


def test_router_emits_model_sync_suggestion_signal(monkeypatch, tmp_path):
    from forgepath.core import router as router_mod
    from forgepath.core.errors.parser import ErrorParser
    from forgepath.core.state_db import StateDB

    db = StateDB(tmp_path / "state.sqlite3")
    for _ in range(6):
        db.record_model_success("p1", "m2", latency_ms=100)
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep1]}, cooldown_seconds=60, state_db=db, auto_sync_models="suggest")
    events = []
    now = 0.0
    monkeypatch.setattr(router_mod, "time", SimpleNamespace(monotonic=lambda: now, time=router_mod.time.time))

    def fake_record_event(name, **kwargs):
        events.append((name, kwargs))

    monkeypatch.setattr(router_mod, "record_event", fake_record_event)

    parser = ErrorParser(provider="p1", config={"error_codes": {"model_not_found": "NOT_FOUND"}, "message_patterns": {"model_not_found": ["not found"]}})
    norm = parser._build_error("NOT_FOUND", message="model not found", http_status=404, provider_code="model_not_found", details={})
    for elapsed, expected in ((0.0, 1), (299.0, 1), (300.0, 2), (301.0, 2)):
        now = elapsed
        router._mark_failure(ep1, norm, RuntimeError("not found"))
        suggestions = [
            (payload["provider"], payload["suggested_model"])
            for name, payload in events if name == "model_sync_suggestion"
        ]
        assert suggestions == [("p1", "m2")] * expected

def test_router_cooldown_quarantine_and_content_failure_distinction(monkeypatch):
    import io
    import urllib.error
    from email.message import Message

    def http_error(code, body=b"{}", headers=None):
        hdrs = Message()
        for k, v in (headers or {}).items():
            hdrs[k] = v
        return urllib.error.HTTPError("http://x/v1/chat/completions", code, "err", hdrs, io.BytesIO(body))

    # 429 -> transient/rate-limit cooldown, not 24h quarantine
    ep_rate = ProviderEndpoint("rate", "https://rate.example/v1", "m")
    r1 = ModelRouter({"coder": [ep_rate]}, cooldown_seconds=60, max_cooldown_seconds=3600)
    monkeypatch.setattr(
        "forgepath.core.router.post_chat_completion",
        lambda *a, **k: (_ for _ in ()).throw(http_error(429, b'{"error":{"message":"rate limit","type":"rate_limit_error"}}')),
    )
    with pytest.raises(RuntimeError):
        r1.complete("coder", "s", "u")
    h1 = r1._get_health(ep_rate)
    assert 0 < h1.open_until - __import__("time").monotonic() <= 3600

    # 404/model not found -> 24h quarantine
    ep_perm = ProviderEndpoint("perm", "https://perm.example/v1", "m")
    r2 = ModelRouter({"coder": [ep_perm]}, cooldown_seconds=60, max_cooldown_seconds=3600)
    monkeypatch.setattr(
        "forgepath.core.router.post_chat_completion",
        lambda *a, **k: (_ for _ in ()).throw(http_error(404, b'{"error":{"message":"model not found","type":"invalid_request_error","code":"model_not_found"}}')),
    )
    with pytest.raises(RuntimeError):
        r2.complete("coder", "s", "u")
    h2 = r2._get_health(ep_perm)
    assert h2.open_until - __import__("time").monotonic() > 3600

    # Content/validation failure: API call succeeded, output bad -> no cooldown/quarantine
    ep_content = ProviderEndpoint("content", "https://content.example/v1", "m")
    r3 = ModelRouter({"coder": [ep_content]}, cooldown_seconds=60, max_cooldown_seconds=3600)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", lambda *a, **k: "not-json")
    with pytest.raises(RuntimeError) as ei:
        r3.complete("coder", "s", "u", validator=lambda text: False)
    err = ei.value
    assert getattr(err, "validation_exhausted", False) is True
    h3 = r3._get_health(ep_content)
    assert h3.open_until == 0.0
    assert h3.cooldown_level == 0
    assert h3.failures == 0


@pytest.mark.parametrize(
    ("name", "supports_json_mode", "output_kind", "expected_format"),
    [
        ("ollama", None, "edit_json", {"type": "json_object"}),
        ("ollama", None, "diff", None),
        ("compatible", True, "edit_json", {"type": "json_object"}),
        ("compatible", None, "edit_json", None),
    ],
)
def test_edit_json_response_format(monkeypatch, name, supports_json_mode, output_kind, expected_format):
    endpoint = ProviderEndpoint(name, "https://provider.example/v1", "m", supports_json_mode=supports_json_mode)
    router = ModelRouter({"coder": [endpoint]})
    payloads = []

    def fake_post(url, payload, **kwargs):
        assert url.endswith("/v1/chat/completions")
        payloads.append(payload)
        content = json.dumps({"edits": [{"path": "a.py", "old_string": "x", "new_string": "y"}]})
        return JSONPostResponse({"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post)
    router.complete_messages("coder", [{"role": "user", "content": "task"}], output_kind=output_kind)
    assert len(payloads) == 1
    assert payloads[0].get("response_format") == expected_format
    assert endpoint.extra_body == {}


@pytest.mark.parametrize(
    ("invalid", "detail"),
    [
        ('{"plan":"change the code"}', "missing_edits_key"),
        ('{"edits":[{"old_string":"x","new_string":"y"}]}', "edit_0_path"),
    ],
)
def test_edit_json_retry_includes_valid_schema_example_and_diagnostic(monkeypatch, invalid, detail):
    endpoint = ProviderEndpoint("compatible", "https://provider.example/v1", "m")
    router = ModelRouter({"coder": [endpoint]})
    valid = '{"edits":[{"path":"a.py","old_string":"x","new_string":"y"}]}'
    payloads = []

    def fake_post(url, payload, **kwargs):
        payloads.append(payload)
        content = invalid if len(payloads) == 1 else valid
        return JSONPostResponse({"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post)
    response = router.complete_messages(
        "coder", [{"role": "user", "content": "Edit a.py"}], output_kind="edit_json",
        validator=lambda text: parse_edits_json(text) is not None,
    )
    assert response.content == valid and response.validation_retries == 1
    assert len(payloads) == 2
    retry = payloads[1]["messages"][-1]["content"]
    assert detail in retry and "{{" not in retry
    example, _ = json.JSONDecoder().raw_decode(retry[retry.index('{"edits"'):])
    assert set(example["edits"][0]) == {"path", "old_string", "new_string"}


def test_ollama_missing_model_is_quarantined_instead_of_retried(monkeypatch):
    calls: list[int] = []

    def boom(*args, **kwargs):
        calls.append(1)
        raise _http_error(404, '{"error":{"message":"model not found","code":"model_not_found"}}')

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", boom)
    ep = ProviderEndpoint("gtk4-coder-ollama-2", "http://192.0.2.10:11434/v1", "qwen2.5-coder:14b")
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60, max_cooldown_seconds=120)

    with pytest.raises(RuntimeError):
        router.complete("coder", "s", "u")
    assert len(calls) == 1
    health = router._get_health(ep)
    assert 0 < health.open_until - time.monotonic() <= 120
    # The Ollama carve-out must not clear a permanent-model quarantine.
    assert router._is_on_cooldown(ep) is True

    with pytest.raises(RuntimeError):
        router.complete("coder", "s", "u")
    assert len(calls) == 1


def test_ollama_local_connection_failure_still_recovers(monkeypatch):
    state = {"fail": True}

    def flaky(*args, **kwargs):
        if state["fail"]:
            raise urllib.error.URLError("connection refused")
        return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", flaky)
    ep = ProviderEndpoint("ollama", "http://127.0.0.1:11434/v1", "m")
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60, max_cooldown_seconds=120)
    with pytest.raises(RuntimeError):
        router.complete("coder", "s", "u")
    # Local transports stay retryable: the cooldown is cleared for non-model errors.
    assert router._is_on_cooldown(ep) is False
    state["fail"] = False
    assert router.complete("coder", "s", "u") is not None


def test_model_sync_suggestion_uses_provider_model_listing(monkeypatch):
    from forgepath.core import router as router_mod
    from forgepath.core.errors.parser import ErrorParser

    ep = ProviderEndpoint("gtk4-coder-ollama-2", "http://192.0.2.10:11434/v1", "qwen2.5-coder:14b")
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60, auto_sync_models="suggest")
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(router_mod, "record_event", lambda name, **kwargs: events.append((name, kwargs)))
    fetched: list[tuple] = []

    def fake_fetch(base_url, api_key, timeout, **kwargs):
        fetched.append((base_url, api_key, timeout))
        return ["gemma4:e4b", "qwen2.5-coder:7b"], None

    monkeypatch.setattr(router_mod, "fetch_model_ids", fake_fetch)

    parser = ErrorParser(
        provider=ep.name,
        config={
            "error_codes": {"model_not_found": "NOT_FOUND"},
            "message_patterns": {"model_not_found": ["not found"]},
        },
    )
    norm = parser._build_error(
        "NOT_FOUND", message="model not found", http_status=404,
        provider_code="model_not_found", details={},
    )
    router._mark_failure(ep, norm, RuntimeError("not found"))

    suggestions = [payload for name, payload in events if name == "model_sync_suggestion"]
    assert suggestions
    assert suggestions[0]["suggested_model"] == "qwen2.5-coder:7b"
    assert suggestions[0]["suggestion_confidence"] == "medium"
    assert suggestions[0]["evidence"] == {"source": "provider_models", "available_count": 2}
    assert fetched and fetched[0][0] == "http://192.0.2.10:11434/v1"


def test_hot_reload_keeps_last_valid_config_and_recovers(tmp_path, monkeypatch):
    import os

    from forgepath.core.config import AgentConfig
    from forgepath.core.router import ModelRouter

    cfg_path = tmp_path / "config.toml"
    def write(text):
        cfg_path.write_text(text.strip(), encoding="utf-8")
        st = cfg_path.stat()
        os.utime(cfg_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    write("""
[providers.p1]
base_url = "http://a/v1"
model = "m1"

[roles.planner]
chain = ["p1"]
[roles.coder]
chain = ["p1"]

[agent]
hot_reload = true
""")
    router = ModelRouter.from_config(AgentConfig.load(cfg_path))
    assert [ep.name for ep in router.role_chains["coder"]] == ["p1"]

    # Invalid config: keep last valid settings.
    write("this is not valid toml [[[")
    changed = router._reload_config_if_changed()
    assert changed is False
    assert [ep.name for ep in router.role_chains["coder"]] == ["p1"]

    # Recovery: fixed config reloads.
    write("""
[providers.p2]
base_url = "http://b/v1"
model = "m2"

[roles.planner]
chain = ["p2"]
[roles.coder]
chain = ["p2"]

[agent]
hot_reload = true
""")
    changed = router._reload_config_if_changed()
    assert changed is True
    assert [ep.name for ep in router.role_chains["coder"]] == ["p2"]


def test_hot_reload_does_not_apply_mid_traced_run(tmp_path, monkeypatch):
    import os

    from forgepath.core.config import AgentConfig
    from forgepath.core.observability import end_request, start_request
    from forgepath.core.router import ModelRouter

    cfg_path = tmp_path / "config.toml"
    def write(text):
        cfg_path.write_text(text.strip(), encoding="utf-8")
        st = cfg_path.stat()
        os.utime(cfg_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    write("""
[providers.p1]
base_url = "http://a/v1"
model = "m1"

[roles.planner]
chain = ["p1"]
[roles.coder]
chain = ["p1"]

[agent]
hot_reload = true
""")
    router = ModelRouter.from_config(AgentConfig.load(cfg_path))

    # Change config on disk while a traced run is active.
    write("""
[providers.p2]
base_url = "http://b/v1"
model = "m2"

[roles.planner]
chain = ["p2"]
[roles.coder]
chain = ["p2"]

[agent]
hot_reload = true
""")

    called = {"reload": 0}
    real = router._reload_config_if_changed
    def spy():
        called["reload"] += 1
        return real()
    monkeypatch.setattr(router, "_reload_config_if_changed", spy)

    start_request()
    try:
        # complete_messages should skip reload during an active traced run.
        # It will fail later due to missing provider call; we only care that reload was not applied.
        try:
            router.complete_messages("coder", [{"role": "user", "content": "hi"}])
        except Exception:
            pass
        assert called["reload"] == 0
        assert [ep.name for ep in router.role_chains["coder"]] == ["p1"]
    finally:
        end_request()

    # Between runs reload is allowed.
    try:
        router.complete_messages("coder", [{"role": "user", "content": "hi"}])
    except Exception:
        pass
    assert called["reload"] == 1
    assert [ep.name for ep in router.role_chains["coder"]] == ["p2"]


def test_insufficient_quota_blocks_same_account_models_and_fails_fast(monkeypatch):
    # Same provider/base_url/api_key, multiple models: account-level quota exhaustion
    # must not burn budget by trying every model.
    a1 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m1", api_key_env="K1")
    a2 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m2", api_key_env="K1")
    a3 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m3", api_key_env="K1")
    b1 = ProviderEndpoint("other", "https://other.example/v1", "ok", api_key_env="K2")
    router = ModelRouter({"coder": [a1, a2, a3, b1]}, cooldown_seconds=60, max_cooldown_seconds=300)
    monkeypatch.setenv("K1", "k1")
    monkeypatch.setenv("K2", "k2")
    calls = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append((ep.name, ep.model))
        if ep.name == "vaaya":
            raise SafeHTTPError(
                "API error",
                kind="http",
                status_code=402,
                response_body=json.dumps({"error": {"code": "insufficient_quota", "message": "insufficient_quota"}}),
            )
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "other"
    assert calls == [("vaaya", "m1"), ("other", "ok")]


def test_insufficient_quota_does_not_retry_other_models_without_alternate_provider(monkeypatch):
    a1 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m1", api_key_env="K1")
    a2 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m2", api_key_env="K1")
    router = ModelRouter({"coder": [a1, a2]}, cooldown_seconds=60, max_cooldown_seconds=300, max_llm_calls_per_run=40)
    monkeypatch.setenv("K1", "k1")
    calls = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append(ep.model)
        raise SafeHTTPError(
            "API error",
            kind="http",
            status_code=402,
            response_body=json.dumps({"error": {"code": "insufficient_quota", "message": "insufficient_quota"}}),
        )

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    with pytest.raises(RuntimeError, match="All models for role 'coder' failed"):
        router.complete("coder", "s", "u")
    # Only one real call; second model is skipped by account quota breaker.
    assert calls == ["m1"]


def test_stale_model_warning_downgraded_when_direct_call_verified(monkeypatch, caplog):
    ep = ProviderEndpoint("p", "https://provider.example/v1", "m1", api_key_env="K")
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)
    monkeypatch.setenv("K", "k")
    monkeypatch.setattr(router, "_available_models", lambda _ep: ["other-model"])
    router._verified_model_calls.add(("p", "https://provider.example/v1", "m1"))
    events = []
    real_record = __import__("forgepath.core.router", fromlist=["record_event"]).record_event
    def fake_record(name, **kw):
        events.append((name, kw))
        return real_record(name, **kw)
    monkeypatch.setattr("forgepath.core.router.record_event", fake_record)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", lambda *a, **k: "ok")

    with caplog.at_level("INFO", logger="forgepath.core.router"):
        resp = router.complete("coder", "s", "u")

    assert resp.content == "ok"
    stale = [e for e in events if e[0] == "stale_model_detected"]
    assert stale
    assert stale[0][1]["direct_call_verified"] is True
    assert stale[0][1]["suggested_model"] is None
    # No "using available model before first request" replacement warning.
    assert not any("using available model before first request" in r.message.lower() for r in caplog.records)


def test_stale_model_detection_normalizes_models_prefix(monkeypatch, caplog):
    ep = ProviderEndpoint("p", "https://provider.example/v1", "gemini-3.8-flash", api_key_env="K")
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)
    monkeypatch.setenv("K", "k")
    # Provider lists the same model with the "models/" prefix.
    monkeypatch.setattr(router, "_available_models", lambda _ep: ["models/gemini-3.8-flash", "models/other"])
    events = []
    real_record = __import__("forgepath.core.router", fromlist=["record_event"]).record_event
    def fake_record(name, **kw):
        events.append((name, kw))
        return real_record(name, **kw)
    monkeypatch.setattr("forgepath.core.router.record_event", fake_record)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", lambda *a, **k: "ok")

    with caplog.at_level("INFO", logger="forgepath.core.router"):
        resp = router.complete("coder", "s", "u")

    assert resp.content == "ok"
    stale = [e for e in events if e[0] == "stale_model_detected"]
    assert stale == []
    assert not any("not found in provider model list" in r.message.lower() for r in caplog.records)


def test_quota_attempt_limit_per_account_is_configurable(monkeypatch):
    a1 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m1", api_key_env="K1")
    a2 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m2", api_key_env="K1")
    a3 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m3", api_key_env="K1")
    b1 = ProviderEndpoint("other", "https://other.example/v1", "ok", api_key_env="K2")
    router = ModelRouter(
        {"coder": [a1, a2, a3, b1]},
        cooldown_seconds=60,
        max_cooldown_seconds=300,
        max_quota_attempts_per_account=2,
    )
    monkeypatch.setenv("K1", "k1")
    monkeypatch.setenv("K2", "k2")
    calls = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append((ep.name, ep.model))
        if ep.name == "vaaya":
            raise SafeHTTPError(
                "API error",
                kind="http",
                status_code=402,
                response_body=json.dumps({"error": {"code": "insufficient_quota", "message": "insufficient_quota"}}),
            )
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "other"
    # Two quota attempts allowed for same account, third is blocked before call.
    assert calls == [("vaaya", "m1"), ("vaaya", "m2"), ("other", "ok")]


def test_quota_breaker_is_run_scoped_and_does_not_persist_sibling_account_cooldown(monkeypatch):
    a1 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m1", api_key_env="K1")
    a2 = ProviderEndpoint("vaaya", "https://api.vaaya.example/v1", "m2", api_key_env="K1")
    router = ModelRouter(
        {"coder": [a1, a2]},
        cooldown_seconds=60,
        max_cooldown_seconds=300,
        max_quota_attempts_per_account=1,
    )
    monkeypatch.setenv("K1", "k1")
    calls: list[str] = []

    def fake_post(ep, api_key, system_prompt, user_prompt, temperature=0.1):
        calls.append(ep.model)
        raise SafeHTTPError(
            "API error",
            kind="http",
            status_code=402,
            response_body=json.dumps({"error": {"code": "insufficient_quota", "message": "insufficient_quota"}}),
        )

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fake_post)
    with pytest.raises(RuntimeError):
        router.complete("coder", "s", "u")

    # Same run: only one detection attempt for the account, sibling skipped run-scoped.
    assert calls == ["m1"]
    # Failed model keeps its own normal cooldown.
    h1 = router._get_health(a1)
    assert h1.last_error_code == "QUOTA_EXCEEDED"
    assert h1.open_until > 0
    # Sibling must NOT be persisted as account-down across runs.
    h2 = router._get_health(a2)
    assert h2.last_error_code is None
    assert h2.open_until == 0.0

    # Next run: sibling gets one detection attempt, then account is blocked for that run.
    with pytest.raises(RuntimeError):
        router.complete("coder", "s", "u")
    assert calls == ["m1", "m2"]
