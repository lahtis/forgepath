from forgepath.core.config import AgentConfig
from forgepath.core.router import ModelRouter


def _cfg(**provider_overrides):
    providers = {
        "p": {
            "base_url": "https://p.test/v1",
            "model": "m1",
            "max_ctx": 4096,
            "model_context_windows": {"m1": 8192},
            **provider_overrides,
        }
    }
    return AgentConfig.from_dict({
        "providers": providers,
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": False}, "state_db": False},
    })


def test_context_window_source_separates_model_default_engine_and_gtk4(monkeypatch):
    captured = {}
    real_trace_span = __import__("forgepath.core.observability", fromlist=["trace_span"]).trace_span

    class SpySpan:
        def __init__(self, *a, **kw):
            captured.update(kw)
            self._inner = real_trace_span(*a, **kw)
        def __enter__(self):
            self._inner.__enter__()
            return self._inner
        def __exit__(self, *a):
            return self._inner.__exit__(*a)

    monkeypatch.setattr("forgepath.core.router.trace_span", SpySpan)

    def offline_chat(ep, messages, **kwargs):
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    cfg = _cfg(num_ctx=2048, base_url="http://127.0.0.1:11434/v1")
    router = ModelRouter.from_config(cfg)
    router.complete_messages("planner", [{"role": "user", "content": "hi"}], context_budget=True)

    source = captured["context_window_source"]
    assert source["model_setting"] == 8192
    assert source["service_default"] == 4096
    assert source["local_engine"] == 2048
    assert source["gtk4_override"] is None
    # num_ctx caps the window -> local engine is effective source
    assert source["effective"] == 2048
    assert source["source"] == "local_engine"
    assert captured["context_window"] == 2048


def test_context_window_source_uses_model_setting_when_no_local_engine(monkeypatch):
    captured = {}
    real_trace_span = __import__("forgepath.core.observability", fromlist=["trace_span"]).trace_span

    class SpySpan:
        def __init__(self, *a, **kw):
            captured.update(kw)
            self._inner = real_trace_span(*a, **kw)
        def __enter__(self):
            self._inner.__enter__()
            return self._inner
        def __exit__(self, *a):
            return self._inner.__exit__(*a)

    monkeypatch.setattr("forgepath.core.router.trace_span", SpySpan)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", lambda *a, **k: ("ok", None, None))
    cfg = _cfg()  # no num_ctx, has model_context_windows
    router = ModelRouter.from_config(cfg)
    router.complete_messages("planner", [{"role": "user", "content": "hi"}], context_budget=True)

    source = captured["context_window_source"]
    assert source["model_setting"] == 8192
    assert source["service_default"] == 4096
    assert source["local_engine"] is None
    assert source["gtk4_override"] is None
    assert source["effective"] == 8192
    assert source["source"] == "model_setting"


def test_context_window_source_prefers_gtk4_override(monkeypatch):
    captured = {}
    real_trace_span = __import__("forgepath.core.observability", fromlist=["trace_span"]).trace_span

    class SpySpan:
        def __init__(self, *a, **kw):
            captured.update(kw)
            self._inner = real_trace_span(*a, **kw)
        def __enter__(self):
            self._inner.__enter__()
            return self._inner
        def __exit__(self, *a):
            return self._inner.__exit__(*a)

    monkeypatch.setattr("forgepath.core.router.trace_span", SpySpan)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", lambda *a, **k: ("ok", None, None))

    cfg = AgentConfig.from_dict({
        "providers": {
            "p": {
                "base_url": "https://p.test/v1",
                "model": "m1",
                "max_ctx": 4096,
                "model_context_windows": {"m1": 8192},
                "gtk4_model_context_windows": {"m1": 4096},
                "model_response_tokens": {"planner": {"m1": 4000}},
            }
        },
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"load_dotenv": False, "rate_limits": {"enabled": False}, "state_db": False},
    })
    router = ModelRouter.from_config(cfg)
    router.complete_messages("planner", [{"role": "user", "content": "hi"}], context_budget=True)

    source = captured["context_window_source"]
    assert source["model_setting"] == 8192
    assert source["service_default"] == 4096
    assert source["local_engine"] is None
    assert source["gtk4_override"] == 4096
    assert source["effective"] == 8096
    assert source["source"] == "gtk4_override"


def test_response_budget_is_recomputed_for_fallback_and_role(monkeypatch):
    from urllib.error import HTTPError

    requests = []
    attempts = []
    real_span = __import__("forgepath.core.observability", fromlist=["trace_span"]).trace_span

    def trace(*args, **kwargs):
        attempts.append(kwargs)
        return real_span(*args, **kwargs)

    def offline_chat(ep, *args, **kwargs):
        requests.append((ep.name, ep.extra_body["max_tokens"]))
        if ep.name == "primary":
            raise HTTPError(ep.base_url, 503, "Offline", None, None)
        return "ok", None, None

    monkeypatch.setattr("forgepath.core.router.trace_span", trace)
    monkeypatch.setattr("forgepath.core.router.post_chat_completion", offline_chat)
    cfg = AgentConfig.from_dict({
        "providers": {
            "primary": {
                "base_url": "https://primary.test/v1", "model": "same", "max_ctx": 16000,
                "model_response_tokens": {"coder": {"same": 8000}},
            },
            "fallback": {"base_url": "https://fallback.test/v1", "model": "same", "max_ctx": 4096},
        },
        "roles": {
            "coder": {"chain": ["primary", "fallback"], "response_tokens": 1500},
            "planner": {"chain": ["fallback"]},
            "reviewer": {"chain": ["fallback"], "response_tokens": 512},
        },
        "agent": {"load_dotenv": False, "model_policy": "off", "rate_limits": {"enabled": False}, "state_db": False},
    })
    cfg = AgentConfig.from_dict(cfg.to_dict())
    router = ModelRouter.from_config(cfg)
    messages = [{"role": "user", "content": "hi"}]
    router.complete_messages("coder", messages, context_budget=True)
    router.complete_messages("reviewer", messages)
    assert requests == [("primary", 8000), ("fallback", 1500), ("fallback", 512)]
    assert [
        (a["context_window"], a["response_reserve"], a["input_limit"], a["response_reserve_source"])
        for a in attempts
    ] == [
        (16000, 8000, 8000, "model_role_override"),
        (4096, 1500, 2596, "role_default"),
        (4096, 512, 3584, "role_default"),
    ]
