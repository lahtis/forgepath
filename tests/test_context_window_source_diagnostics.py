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
                "gtk4_model_context_windows": {"m1": 16384},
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
    assert source["gtk4_override"] == 16384
    assert source["effective"] == 16384
    assert source["source"] == "gtk4_override"
