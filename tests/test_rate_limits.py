import asyncio
import io
import json
import urllib.error
from dataclasses import replace
from threading import Event

import pytest

from forgepath.core import rate_limits
from forgepath.core import router as router_module
from forgepath.core.config import AgentConfig, default_config_dict, write_config_file
from forgepath.core.pool import Node, NodePool, PoolConfig
from forgepath.core.provider_error_policy import BUILTIN_ERROR_TEMPLATE, ProviderErrorPolicy
from forgepath.core.providers.openai_compat import CompletionResult, ProviderEndpoint
from forgepath.core.rate_limits import QuotaSnapshot, RateLimitConfig, RateLimitTracker
from forgepath.core.router import ModelRouter, ProvidersUnavailableError, RoleHint
from forgepath.core.state_db import StateDB
from forgepath.core.trace_report import aggregate_trace


class Clock:
    def __init__(self):
        self.elapsed = 0.0
        self.waits = []

    def time(self):
        return 1_800_000_000 + self.elapsed

    def monotonic(self):
        return self.elapsed

    perf_counter = monotonic

    def sleep(self, delay):
        self.waits.append(delay)
        self.elapsed += delay


def test_daily_request_headers_keep_their_own_routing_reset(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(rate_limits, "time", clock)
    snapshot = QuotaSnapshot.from_headers({
        "x-ratelimit-limit-requests": "30",
        "x-ratelimit-remaining-requests": "0",
        "x-ratelimit-reset-requests": "1800000030",
        "x-ratelimit-limit-requests-day": "1000",
        "x-ratelimit-remaining-requests-day": "0",
        "x-ratelimit-reset-requests-day": "1800003600",
    }, clock.time())
    assert [(window.period_seconds, window.limit) for _, window in snapshot.observed_windows()] == [
        (60, 30), (86400, 1000),
    ]
    assert snapshot.rate_limit_delay() == 3600
    tracker = RateLimitTracker()
    key = ("https://example.test", "model", "KEY")
    tracker.observe(key, snapshot, 0)
    clock.elapsed = 31
    assert tracker.hint(key, RateLimitConfig()).wait_seconds == 3569
    clock.elapsed = 3600
    assert tracker.hint(key, RateLimitConfig()).wait_seconds == 0


def test_router_restores_only_current_credential_and_model(monkeypatch, clock, tmp_path):
    database = StateDB(tmp_path / "state.db")
    primary = ProviderEndpoint("studio", "https://example.test/v1", "first", "STUDIO_KEY")
    alternate = replace(primary, model="second")
    monkeypatch.setenv("STUDIO_KEY", "old-key")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.model)
        remaining = "0" if ep == primary and len(calls) == 1 else "99"
        return CompletionResult("ok", http_status=200, rate_limit_headers={
            "x-ratelimit-limit-requests-day": "100",
            "x-ratelimit-remaining-requests-day": remaining,
            "x-ratelimit-reset-requests-day": "1800003600",
        })

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)

    def start(*endpoints):
        return ModelRouter(
            {"coder": list(endpoints)}, state_db=database,
            rate_limits=RateLimitConfig(enabled=True),
        )

    start(primary).complete("coder", "System", "Task")
    start(primary, alternate).complete("coder", "System", "Task")
    assert calls == ["first", "second"]
    monkeypatch.setenv("STUDIO_KEY", "new-key")
    start(primary).complete("coder", "System", "Task")
    assert calls == ["first", "second", "first"]
    rows = database.load_quota_limits(provider="studio")
    assert sorted((row.model, row.remaining) for row in rows) == [
        ("first", 0), ("first", 99), ("second", 99),
    ]


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(rate_limits, "time", fake)
    monkeypatch.setattr(router_module, "time", fake)
    return fake


def throttled(ep, headers, body=b'{"error":{"code":"rate_limit_exceeded"}}'):
    return urllib.error.HTTPError(ep.base_url, 429, "Throttled", headers, io.BytesIO(body))


@pytest.mark.parametrize("with_policy", [False, True])
@pytest.mark.parametrize(("status", "subcode", "headers", "failure_class"), [
    (429, "3505", {"x-ratelimit-limit-req-minute": "0"}, "provider_transient"),
    (503, "3801", {}, "provider_transient"),
    (429, "1300", {"x-ratelimit-limit-req-minute": "0"}, "provider_quota"),
    (429, "1300", {"x-ratelimit-remaining-tokens-month": "0"}, "provider_quota"),
    (402, "2308", {}, "provider_quota"),
])
def test_mistral_uses_fallback_and_reports_capacity_separately(
    monkeypatch, clock, tmp_path, status, subcode, headers, failure_class, with_policy,
):
    primary = ProviderEndpoint("studio", "https://api.mistral.ai/v1", "model")
    if with_policy:
        primary.error_policy = ProviderErrorPolicy.load(
            "studio-policy",
            {"provider": "mistral", "endpoints": ["studio"], "error_template": BUILTIN_ERROR_TEMPLATE},
            primary.name,
            tmp_path,
        )
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "model")
    trace = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace))
    database = StateDB(tmp_path / "state.db")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.name)
        if ep is primary:
            body = json.dumps({"object": "error", "code": subcode, "message": "Provider failure"}).encode()
            raise urllib.error.HTTPError(ep.base_url, status, "Provider failure", {
                "Retry-After": "1", **headers,
            }, io.BytesIO(body))
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"primary": [primary], "coder": [primary, backup]},
        rate_limits=RateLimitConfig(enabled=True), state_db=database,
    )
    with pytest.raises(RuntimeError, match=f"provider_code={subcode}"):
        router.complete("primary", "System", "Task")
    assert router.complete("coder", "System", "Task").provider_used == "backup"
    assert calls == ["studio", "backup"]
    assert clock.waits == []
    entries = [json.loads(line) for line in trace.read_text().splitlines()]
    [failed] = [entry for entry in entries if entry.get("outcome") == "failover"]
    assert failed["meta"]["failure_class"] == failure_class
    assert failed["meta"]["provider_code"] == subcode
    assert failed["meta"]["retryable"] is (failure_class == "provider_transient")
    report = aggregate_trace(trace)["by_provider"]["studio"]
    assert report["http_429"] == int(status == 429)
    assert report["capacity_errors"] == int(failure_class == "provider_transient")
    assert report["quota_errors"] == int(failure_class == "provider_quota")
    if failure_class == "provider_transient":
        assert database.load_quota_limits(provider="studio") == []


def test_mistral_short_quota_wait_is_bounded(monkeypatch, clock):
    endpoint = ProviderEndpoint("studio", "https://api.eu.mistral.ai/v1", "model")
    attempts = 0

    def respond(ep, **kwargs):
        nonlocal attempts
        attempts += 1
        raise throttled(ep, {"Retry-After": "2"}, b'{"object":"error","code":"1300"}')

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"coder": [endpoint]}, rate_limits=RateLimitConfig(enabled=True, max_retries=1),
    )
    with pytest.raises(RuntimeError, match="RATE_LIMIT_EXCEEDED"):
        router.complete("coder", "System", "Task")
    assert attempts == 2
    assert clock.waits == [2]


def test_mistral_capacity_cooldown_keeps_other_models_on_the_node_available(monkeypatch, clock):
    node = Node("studio", "https://api.mistral.ai/v1", models=["busy", "available"])
    pool = NodePool([node], PoolConfig(failure_threshold=1))
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "model")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.model)
        if ep.model == "busy":
            raise throttled(ep, {}, b'{"object":"error","code":"3505"}')
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter({"coder": [backup]}, node_pool=pool)
    assert router.complete("coder", "System", "Task", role_hint=RoleHint("coder", model="busy")).provider_used == "backup"
    assert router.complete("coder", "System", "Task", role_hint=RoleHint("coder", model="available")).provider_used == "studio"
    assert calls == ["busy", "model", "available"]


@pytest.mark.parametrize("enabled", [False, True])
def test_mistral_success_quota_changes_the_next_route(monkeypatch, clock, tmp_path, enabled):
    primary = ProviderEndpoint("studio", "https://api.mistral.ai/v1", "model")
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "model")
    database = StateDB(tmp_path / "state.db")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.name)
        if ep is primary:
            return CompletionResult("ok", http_status=200, rate_limit_headers={
                "x-ratelimit-limit-req-second": "2",
                "x-ratelimit-limit-req-minute": "100",
                "x-ratelimit-remaining-req-minute": "0",
                "x-ratelimit-limit-tokens-month": "120000",
            })
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"primary": [primary], "coder": [primary, backup]}, state_db=database,
        rate_limits=RateLimitConfig(enabled=enabled),
    )
    assert router.complete("primary", "System", "Task").provider_used == "studio"
    assert router.complete("coder", "System", "Task").provider_used == ("backup" if enabled else "studio")
    assert calls == ["studio", "backup" if enabled else "studio"]
    assert clock.waits == []
    assert [(row.dimension, row.period_seconds, row.limit, row.reset_at) for row in
            database.load_quota_limits(provider="studio")] == [
        ("requests", 1, 2, None),
        ("requests", 60, 100, None),
        ("tokens_month", None, 120000, None),
    ]


def test_rate_limit_configuration_round_trips(tmp_path):
    data = default_config_dict()
    data["agent"]["rate_limits"] = {"enabled": True, "reserve_fraction": 0.15, "max_retries": 4}
    path = write_config_file(tmp_path / "config.toml", data)
    config = AgentConfig.load(path)
    assert config.rate_limits == RateLimitConfig(enabled=True, reserve_fraction=0.15, max_retries=4)
    assert ModelRouter.from_config(config).rate_limits == config.rate_limits
    assert config.to_dict()["agent"]["rate_limits"]["max_retries"] == 4

    data["agent"]["rate_limits"]["max_wait_seconds"] = float("inf")
    with pytest.raises(ValueError, match=r"agent\.rate_limits\.max_wait_seconds"):
        AgentConfig.from_dict(data)


@pytest.mark.parametrize("local", [False, True])
def test_successful_http_call_records_provider_quota_and_usage(monkeypatch, tmp_path, local):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    monkeypatch.setenv("RATE_LIMIT_TEST_API_KEY", "example_test_api_key")
    if local:
        url = "http://127.0.0.1:11434/v1"
        opener = "forgepath.core.utils.safe_local_http.safe_local_urlopen"
    else:
        url = "https://provider.example/v1"
        opener = "forgepath.core.utils.safe_http.safe_urlopen"
        monkeypatch.setattr("forgepath.core.providers.openai_compat.is_safe_url", lambda _: True)
        monkeypatch.setattr("forgepath.core.utils.safe_http.is_safe_url", lambda _: True)

    def open_response(*args, **kwargs):
        data = {
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 2},
        }
        response = io.BytesIO(json.dumps(data).encode())
        response.status = 200
        response.headers = {
            "Content-Type": "application/json",
            "X-RateLimit-Remaining-Requests": "0",
            "X-RateLimit-Reset-Requests": "2m59.56s",
            "Anthropic-RateLimit-Tokens-Limit": "8000",
            "Anthropic-RateLimit-Tokens-Remaining": "7200",
            "Anthropic-RateLimit-Input-Tokens-Reset": "2027-01-15T08:00:00Z",
            "X-RateLimit-Remaining-Project-Tokens": "bogus",
            "X-Other-Rate-Limit-Note": "example_test_api_key",
            "Authorization": "Bearer should-not-be-logged",
        }
        return response

    monkeypatch.setattr(opener, open_response)
    endpoint = ProviderEndpoint("primary", url, "model", api_key_env="RATE_LIMIT_TEST_API_KEY")
    router = ModelRouter({"coder": [endpoint]})
    assert router.complete("coder", "system", "task").content == "ok"
    records = [json.loads(line) for line in trace_file.read_text().splitlines()]
    [call] = [entry for entry in records if entry.get("outcome") == "success"]
    assert isinstance(call["timestamp"], float)
    assert (call["http_status"], call["input_tokens"], call["output_tokens"]) == (200, 0, 2)
    quota = call["rate_limits"]
    assert quota["requests_remaining"] == 0
    assert quota["requests_limit"] is None
    assert quota["requests_reset"] == pytest.approx(call["timestamp"] + 179.56, abs=2)
    assert quota["tokens_limit"] == 8000
    assert quota["tokens_remaining"] == 7200
    assert quota["input_tokens_reset"] == 1_800_000_000
    assert quota["project_tokens_remaining"] is None
    assert quota["raw_headers"]["anthropic-ratelimit-tokens-remaining"] == "7200"
    assert quota["raw_headers"]["x-other-rate-limit-note"] == "[REDACTED_ENV_SECRET]"
    assert "authorization" not in quota["raw_headers"]


def test_routing_prioritizes_fresh_headroom_and_keeps_reserve_as_fallback(monkeypatch, clock):
    heavy = ProviderEndpoint("groq", "https://example.com/v1", "120b")
    light = replace(heavy, model="20b")
    calls = []
    remaining = {"120b": 1200, "20b": 7200}

    def respond(ep, **kwargs):
        calls.append(ep.model)
        return CompletionResult("ok", http_status=200, rate_limit_headers={
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": str(remaining[ep.model]),
            "x-ratelimit-reset-tokens": "10s",
        })

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"heavy": [heavy], "light": [light], "coder": [heavy, light]},
        rate_limits=RateLimitConfig(enabled=True),
    )
    router.complete("heavy", "system", "task")
    router.complete("light", "system", "task")
    assert router.complete("coder", "system", "task").model_used == "20b"
    remaining["20b"] = 1
    assert router.complete("coder", "system", "task").model_used == "20b"
    assert router.complete("coder", "system", "task").model_used == "120b"
    assert router.complete("light", "system", "task").model_used == "20b"

    clock.sleep(11)
    assert router.complete("coder", "system", "task").model_used == "120b"
    assert calls == ["120b", "20b", "20b", "20b", "120b", "20b", "120b"]


@pytest.mark.parametrize("factor", ["cost", "latency", "reset"])
def test_routing_weights_choose_an_alternative_at_equal_headroom(monkeypatch, clock, factor):
    primary = ProviderEndpoint(
        "primary", "https://primary.example/v1", "model", cost_in=2 if factor == "cost" else 0,
    )
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "model")

    def respond(ep, **kwargs):
        if ep is primary and factor == "latency":
            clock.elapsed += 2
        return CompletionResult("ok", http_status=200, rate_limit_headers={
            "x-ratelimit-limit-requests": "100",
            "x-ratelimit-remaining-requests": "50",
            "x-ratelimit-reset-requests": "150s" if ep is primary and factor == "reset" else "30s",
        })

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"primary": [primary], "backup": [backup], "coder": [primary, backup]},
        rate_limits=RateLimitConfig(enabled=True, **{f"{factor}_weight": 1.0}),
    )
    router.complete("primary", "system", "task")
    router.complete("backup", "system", "task")
    assert router.complete("coder", "system", "task").provider_used == "backup"


def test_retries_earliest_429_then_waits_for_next_candidate(monkeypatch, clock, tmp_path):
    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    primary = ProviderEndpoint("primary", "https://primary.example/v1", "model")
    backup = ProviderEndpoint("backup", "https://backup.example/v1", "model")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.name)
        if calls.count(ep.name) == 1:
            if ep is primary:
                raise throttled(ep, {
                    "Retry-After": "2",
                    "X-RateLimit-Remaining-Requests": "0",
                    "X-RateLimit-Remaining-Tokens": "7",
                })
            raise throttled(ep, {
                "X-RateLimit-Remaining-Tokens": "0",
                "X-RateLimit-Reset-Tokens": "4s",
            })
        if ep is primary:
            raise urllib.error.HTTPError(ep.base_url, 400, "Bad request", {}, io.BytesIO())
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"coder": [primary, backup]}, rate_limits=RateLimitConfig(enabled=True),
    )
    assert router.complete("coder", "system", "task").provider_used == "backup"
    assert calls == ["primary", "backup", "primary", "backup"]
    assert clock.waits == [2, 2]
    entries = [json.loads(line) for line in trace_file.read_text().splitlines()]
    rates = [entry["rate_limits"] for entry in entries if entry.get("http_status") == 429]
    assert [rate["tokens_remaining"] for rate in rates] == [7, 0]
    assert rates[0]["requests_reset"] is None
    assert rates[1]["tokens_reset"] == 1_800_000_004


def test_429_delay_above_wait_budget_leaves_fallback_available(monkeypatch, clock):
    primary = ProviderEndpoint("primary", "https://primary.example/v1", "model")
    backup = replace(primary, name="backup", base_url="https://backup.example/v1")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.name)
        if ep is primary:
            raise throttled(ep, {"Retry-After": "Fri, 15 Jan 2027 08:01:00 GMT"})
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"primary": [primary], "coder": [primary, backup]},
        rate_limits=RateLimitConfig(enabled=True, max_wait_seconds=5),
    )
    with pytest.raises(RuntimeError, match="RATE_LIMIT_EXCEEDED"):
        router.complete("primary", "system", "task")
    with pytest.raises(ProvidersUnavailableError, match="rate limit exhausted"):
        router.complete("coder", "system", "task", exclude_providers={"backup"})
    assert router.complete("coder", "system", "task").provider_used == "backup"
    assert calls == ["primary", "backup"]
    assert clock.waits == []


def test_ollama_preserves_server_retry_after_without_opening_a_cooldown(monkeypatch, clock):
    endpoint = ProviderEndpoint("ollama", "http://localhost:11434/v1", "model")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.name)
        if len(calls) == 1:
            raise throttled(ep, {"Retry-After": "6"})
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter({"coder": [endpoint]}, rate_limits=RateLimitConfig(enabled=True, max_wait_seconds=5))
    with pytest.raises(RuntimeError, match="RATE_LIMIT_EXCEEDED"):
        router.complete("coder", "System", "Task")
    assert router._get_health(endpoint).open_until == 0
    with pytest.raises(ProvidersUnavailableError, match="rate limit exhausted"):
        router.complete("coder", "System", "Task")
    clock.sleep(6)
    assert router.complete("coder", "System", "Task").provider_used == "ollama"
    assert calls == ["ollama", "ollama"]


def test_insufficient_quota_429_is_not_retried(monkeypatch, clock):
    endpoint = ProviderEndpoint("primary", "https://primary.example/v1", "model")

    def respond(ep, **kwargs):
        raise throttled(ep, {"Retry-After": "1"}, b'{"error":{"code":"insufficient_quota"}}')

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"coder": [endpoint]}, rate_limits=RateLimitConfig(enabled=True, max_wait_seconds=10_000),
    )
    with pytest.raises(RuntimeError, match="QUOTA_EXCEEDED"):
        router.complete("coder", "system", "task")
    assert clock.waits == []


def test_node_429_respects_retry_after_and_releases_slot(monkeypatch, clock):
    from forgepath.core import pool as pool_module

    monkeypatch.setattr(pool_module, "time", clock)
    node = Node("node", "https://node.example/v1", models=["model"], max_concurrent=1)
    pool = NodePool([node], PoolConfig(failure_threshold=1))
    fallback = ProviderEndpoint("fallback", "https://fallback.example/v1", "model")
    calls = []

    def respond(ep, **kwargs):
        calls.append(ep.name)
        if ep.name == "node" and calls.count("node") == 1:
            raise throttled(ep, {"Retry-After": "1"})
        if ep.name == "fallback":
            raise ValueError("incompatible request")
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
    router = ModelRouter(
        {"coder": [fallback]}, node_pool=pool, rate_limits=RateLimitConfig(enabled=True),
    )
    assert router.complete("coder", "system", "task").provider_used == "node"
    assert calls == ["node", "fallback", "node"]
    assert clock.waits == [1]
    assert pool.slots["node"].active_count == 0


def test_quota_tracker_retains_newer_observation_and_active_429(clock):
    tracker = RateLimitTracker()
    key = ("url", "model", "API_KEY_ENV")
    new = QuotaSnapshot.from_headers({"x-ratelimit-remaining-requests": "0"}, clock.time())
    tracker.observe(key, new, started_at=2, cooldown=5)
    old = QuotaSnapshot.from_headers({"x-ratelimit-remaining-requests": "100"}, clock.time())
    tracker.observe(key, old, started_at=1)
    assert tracker.hint(key, RateLimitConfig()).wait_seconds == 5
    clock.sleep(6)
    assert tracker.hint(key, RateLimitConfig()).wait_seconds == 0


def test_async_call_leaves_event_loop_responsive_and_cancels_retry(monkeypatch):
    endpoint = ProviderEndpoint("primary", "https://primary.example/v1", "model")
    router = ModelRouter({"coder": [endpoint]}, rate_limits=RateLimitConfig(enabled=True))
    allow_response = Event()
    transport_started = Event()
    retry_wait_started = Event()
    worker_done = Event()
    calls = []
    complete_messages = router.complete_messages

    def complete(*args, **kwargs):
        try:
            return complete_messages(*args, **kwargs)
        finally:
            worker_done.set()

    monkeypatch.setattr(router, "complete_messages", complete)

    async def wait_for_worker(event):
        async with asyncio.timeout(2):
            while not event.is_set():
                await asyncio.sleep(0.01)

    async def run():
        def respond(ep, **kwargs):
            calls.append(ep.name)
            transport_started.set()
            assert allow_response.wait(2)
            raise throttled(ep, {"Retry-After": "1"})

        def record_event(name, **fields):
            if name == "provider_rate_limit_wait":
                retry_wait_started.set()

        monkeypatch.setattr(router_module, "post_chat_completion_result", respond)
        monkeypatch.setattr(router_module, "record_event", record_event)
        task = asyncio.create_task(router.complete_async("coder", "system", "task"))
        await wait_for_worker(transport_started)
        allow_response.set()
        await wait_for_worker(retry_wait_started)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(run())
        assert worker_done.wait(1)
    finally:
        allow_response.set()
        loop.close()
    assert calls == ["primary"]


def test_catalog_override_enforces_shared_requests_on_the_router(tmp_path, monkeypatch):
    override = tmp_path / "custom.json"
    override.write_text(
        '{"schema_version":1,"provider":"ollama","default_tier":"local",'
        '"tiers":{"local":{"shared_limits":{"rpm":1}}}}'
    )
    endpoints = [
        ProviderEndpoint("ollama", "http://localhost:11434/v1", model, tier="local")
        for model in ("one", "two")
    ]
    calls = []

    def complete(ep, **kwargs):
        calls.append(ep.model)
        return CompletionResult("ok")

    monkeypatch.setattr(router_module, "post_chat_completion_result", complete)
    router = ModelRouter(
        {"coder": endpoints}, limit_files=(override,),
        rate_limits=RateLimitConfig(enabled=True, max_wait_seconds=0),
    )
    messages = [{"role": "user", "content": "hello"}]
    router.complete_messages("coder", messages)
    with pytest.raises(ProvidersUnavailableError, match="configured request quota exhausted"):
        router.complete_messages("coder", messages)
    assert calls == ["one"]


def test_catalog_legacy_xai_filename_and_explicit_override(tmp_path):
    from forgepath.core.limit_catalog import ProviderRateLimitStore

    catalog = '{"schema_version":1,"provider":"xai","default_tier":"tier_0","tiers":{"tier_0":{"rpm":7}}}'
    (tmp_path / "xai.json").write_text(catalog)
    store = ProviderRateLimitStore(tmp_path, remote_base_urls=None)
    assert store.get_limits("x-ai").rpm == 7
    override = tmp_path / "custom.json"
    override.write_text(catalog.replace('"rpm":7', '"rpm":3'))
    disabled = ProviderRateLimitStore.from_settings({}, config_dir=tmp_path, override_files=[override])
    assert disabled.get_limits("xai").rpm == 3
    assert (tmp_path / "xai.json").read_text() == catalog
