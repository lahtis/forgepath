import json

from forgepath.core.provider_probe import ProbeOptions, probe_provider, probe_registry
from forgepath.core.provider_registry import validate_registry_data


class _Resp:
    def __init__(self, payload, status=200, headers=None):
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status
        self.headers = headers or {}

    def read(self, n=-1):
        return self._raw if n < 0 else self._raw[:n]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _registry(entry):
    return validate_registry_data({
        "schema_version": 1,
        "providers": [entry],
    })


def test_openai_compatible_models_probe(monkeypatch):
    entry = {
        "id": "test",
        "name": "Test",
        "forgepath_status": "experimental",
        "verified": False,
        "kind": "openai_compatible",
        "docs": {"official": "https://example.com"},
        "api": {
            "base_url": "https://api.example.com/v1",
            "models_path": "/models",
            "chat_path": "/chat/completions",
            "auth": {"type": "none"},
        },
        "capabilities": {"models_list": True, "chat_completions": True, "chat_probe": True},
        "limits": {"forgepath_limit_file": False},
    }
    calls = []

    def fake_safe_urlopen(req, timeout=15.0):
        calls.append((req.full_url, req.method))
        return _Resp({"data": [{"id": "m1"}, {"id": "m2"}]}, headers={"x-ratelimit-limit-requests": "10"})

    monkeypatch.setattr("forgepath.core.provider_probe.safe_urlopen", fake_safe_urlopen)
    monkeypatch.setattr("forgepath.core.provider_probe.is_safe_url", lambda url: True)
    report = probe_provider(entry, ProbeOptions(chat_probe=False))
    assert report["ok"] is True
    assert report["models"]["ok"] is True
    assert report["models"]["model_count"] == 2
    assert report["models"]["rate_limit_headers"]["x-ratelimit-limit-requests"] == "10"
    assert report["chat"]["skipped"] is True
    assert calls == [("https://api.example.com/v1/models", "GET")]


def test_catalog_list_probe(monkeypatch):
    entry = {
        "id": "cat",
        "name": "Cat",
        "forgepath_status": "experimental",
        "verified": False,
        "kind": "catalog_list",
        "docs": {"official": "https://example.com"},
        "api": {"catalog_url": "https://catalog.example.com/v1/models", "auth": {"type": "none"}},
        "capabilities": {"models_list": True, "chat_completions": False, "chat_probe": False, "catalog": True},
        "limits": {"forgepath_limit_file": False},
    }

    def fake_safe_urlopen(req, timeout=15.0):
        return _Resp([{"id": "a", "available": True}, {"id": "b", "available": False}])

    monkeypatch.setattr("forgepath.core.provider_probe.safe_urlopen", fake_safe_urlopen)
    monkeypatch.setattr("forgepath.core.provider_probe.is_safe_url", lambda url: True)
    report = probe_provider(entry, ProbeOptions())
    assert report["ok"] is True
    assert report["catalog"]["model_count"] == 2
    assert report["catalog"]["available_count"] == 1
    assert report["chat"]["reason"] == "not_applicable"


def test_missing_env_is_skipped_not_secret(monkeypatch):
    entry = {
        "id": "sec",
        "name": "Sec",
        "forgepath_status": "experimental",
        "verified": False,
        "kind": "openai_compatible",
        "docs": {"official": "https://example.com"},
        "api": {
            "base_url": "https://api.example.com/v1",
            "models_path": "/models",
            "chat_path": "/chat/completions",
            "auth": {"type": "bearer_env", "env": "MISSING_KEY"},
        },
        "capabilities": {"models_list": True, "chat_completions": True, "chat_probe": True},
        "limits": {"forgepath_limit_file": False},
    }
    monkeypatch.delenv("MISSING_KEY", raising=False)
    monkeypatch.setenv("OTHER_SECRET", "supersecret")  # ensure unrelated secrets not leaked
    report = probe_provider(entry, ProbeOptions(chat_probe=True))
    assert report["models"]["skipped"] is True
    assert report["models"]["reason"] == "missing_env:MISSING_KEY"
    assert report["chat"]["skipped"] is True
    assert "supersecret" not in json.dumps(report)


def test_probe_registry_filters_provider_ids(monkeypatch):
    reg = _registry({
        "id": "one",
        "name": "One",
        "forgepath_status": "experimental",
        "verified": False,
        "kind": "catalog_list",
        "docs": {"official": "https://example.com"},
        "api": {"catalog_url": "https://catalog.example.com/v1/models", "auth": {"type": "none"}},
        "capabilities": {"models_list": True, "chat_completions": False, "chat_probe": False, "catalog": True},
        "limits": {"forgepath_limit_file": False},
    })
    monkeypatch.setattr("forgepath.core.provider_probe.safe_urlopen", lambda req, timeout=15.0: _Resp([]))
    monkeypatch.setattr("forgepath.core.provider_probe.is_safe_url", lambda url: True)
    report = probe_registry(reg, provider_ids=["one"], options=ProbeOptions())
    assert report["count"] == 1
    assert report["results"][0]["id"] == "one"
