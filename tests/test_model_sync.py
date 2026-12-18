from __future__ import annotations

from forgepath.core.model_sync import (
    fetch_model_ids,
    model_in_list,
    suggest_available_model,
)
from forgepath.core.utils import SafeHTTPError


def test_suggest_prefers_same_family_when_tag_differs():
    available = ["gemma4:e4b", "qwen2.5:14b", "qwen2.5-coder:7b", "deepseek-r1:8b"]
    assert suggest_available_model("qwen2.5-coder:14b", available) == "qwen2.5-coder:7b"


def test_suggest_returns_none_when_model_is_available():
    assert suggest_available_model("qwen2.5-coder:7b", ["qwen2.5-coder:7b", "qwen2.5:14b"]) is None


def test_suggest_returns_none_for_unrelated_models():
    assert suggest_available_model("unknown-model:1b", ["gemma4:e4b", "llama3.1:8b"]) is None


def test_suggest_respects_models_prefix_style():
    available = ["models/gemini-2.5-flash", "models/gemini-2.5-pro"]
    assert suggest_available_model("models/gemini-2.5-flash", available) is None
    assert suggest_available_model("models/gemini-2.5-flash-lite", available) == "models/gemini-2.5-flash"


def test_suggest_versioned_gemini_name_across_minor_versions():
    available = [
        "models/gemini-2.5-flash",
        "models/gemini-3-flash-preview",
        "models/gemini-3-pro-preview",
    ]
    # Missing minor version 3.8 should suggest a Gemini 3 flash variant, not 2.5.
    assert suggest_available_model("gemini-3.8-flash", available) == "models/gemini-3-flash-preview"


def test_suggest_does_not_cross_gemini_major_versions_for_flash():
    available = ["models/gemini-2.5-flash", "models/gemini-2.5-pro"]
    # No Gemini 3.x available -> no confident suggestion.
    assert suggest_available_model("gemini-3.8-flash", available) is None


def test_model_in_list_is_prefix_aware():
    assert model_in_list("models/gemini-x", ["gemini-x"]) is True
    assert model_in_list("gemini-x", ["models/gemini-x"]) is True
    assert model_in_list("gemini-y", ["models/gemini-x"]) is False


def test_fetch_model_ids_parses_openai_listing(monkeypatch):
    payload = b'{"data":[{"id":"a:1b"},{"name":"b:2b"},{"id":"a:1b"},"c:3b"]}'

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, amount=-1):
            return payload

    monkeypatch.setattr("forgepath.core.model_sync.is_safe_url", lambda url: True)
    monkeypatch.setattr("forgepath.core.model_sync.safe_urlopen", lambda req, timeout: _Resp())
    ids, err = fetch_model_ids("https://provider.example/v1", timeout=1.0)
    assert err is None
    assert ids == ["a:1b", "b:2b", "c:3b"]


def test_fetch_model_ids_reports_http_errors(monkeypatch):
    def boom(req, timeout):
        raise SafeHTTPError("denied", kind="http", status_code=403)

    monkeypatch.setattr("forgepath.core.model_sync.is_safe_url", lambda url: True)
    monkeypatch.setattr("forgepath.core.model_sync.safe_urlopen", boom)
    ids, err = fetch_model_ids("https://provider.example/v1", timeout=1.0)
    assert ids is None
    assert err == "HTTP 403"
