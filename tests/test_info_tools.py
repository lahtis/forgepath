import coding_agent.core.tools.info_tools as info_tools


def test_package_info_pypi(monkeypatch):
    def fake_get(url, timeout=10.0, headers=None):
        assert "pypi.org/pypi/requests" in url
        return {
            "info": {
                "name": "requests",
                "version": "2.32.0",
                "summary": "HTTP for Humans",
                "requires_python": ">=3.8",
                "license": "Apache-2.0",
                "project_url": "https://pypi.org/project/requests/",
                "project_urls": {"Documentation": "https://requests.readthedocs.io"},
            },
            "releases": {"2.31.0": [], "2.32.0": []},
        }

    monkeypatch.setattr(info_tools, "_safe_http_get_json", fake_get)
    out = info_tools.package_info("requests", ecosystem="pypi")
    assert out["source"] == "pypi"
    assert out["name"] == "requests"
    assert out["version"] == "2.32.0"
    assert "freshness_note" in out


def test_fetch_docs_pypi(monkeypatch):
    def fake_get(url, timeout=10.0, headers=None):
        return {
            "info": {
                "name": "requests",
                "version": "2.32.0",
                "summary": "HTTP for Humans",
                "project_url": "https://pypi.org/project/requests/",
                "project_urls": {"Documentation": "https://requests.readthedocs.io"},
            },
            "releases": {},
        }

    monkeypatch.setattr(info_tools, "_safe_http_get_json", fake_get)
    out = info_tools.fetch_docs("requests", ecosystem="pypi")
    assert out["library"] == "requests"
    assert any("readthedocs" in d["url"] for d in out["documentation_links"])
    assert "source_note" in out


def test_web_search_not_configured(monkeypatch):
    monkeypatch.delenv("CODING_AGENT_SEARCH_API_URL", raising=False)
    monkeypatch.delenv("CODING_AGENT_SEARCH_API_KEY", raising=False)
    out = info_tools.web_search("pytest assertion rewrite error")
    assert out["status"] == "not_configured"
    assert "policy" in out


def test_web_search_rejects_local_path_or_secret(monkeypatch):
    out = info_tools.web_search("error in /home/user/project/secret.txt")
    assert out.get("error") == "query_rejected"


def test_web_search_configured_uses_safe_post(monkeypatch):
    monkeypatch.setenv("CODING_AGENT_SEARCH_API_URL", "https://search.example/api")
    monkeypatch.setenv("CODING_AGENT_SEARCH_API_KEY", "k")

    called = {}

    def fake_post(url, payload, timeout=10.0, headers=None):
        called["url"] = url
        called["payload"] = payload
        called["headers"] = headers
        return {"results": [{"title": "t", "url": "https://ex", "snippet": "s"}]}

    monkeypatch.setattr(info_tools, "safe_http_post", fake_post)
    out = info_tools.web_search("ValueError: bad", max_results=3)
    assert out["status"] == "ok"
    assert called["url"].startswith("https://search.example")
    assert called["payload"]["query"] == "ValueError: bad"
    assert "Authorization" in (called["headers"] or {})


def test_package_info_crates(monkeypatch):
    def fake_get(url, timeout=10.0, headers=None):
        assert "crates.io/api/v1/crates/serde" in url
        return {
            "crate": {
                "id": "serde",
                "description": "serialization framework",
                "homepage": "https://serde.rs",
                "repository": "https://github.com/serde-rs/serde",
                "documentation": "https://docs.rs/serde",
                "max_stable_version": "1.0.200",
            },
            "versions": [{"num": "1.0.200"}, {"num": "1.0.199"}],
        }

    monkeypatch.setattr(info_tools, "_safe_http_get_json", fake_get)
    out = info_tools.package_info("serde", ecosystem="crates.io")
    assert out["source"] == "crates.io"
    assert out["version"] == "1.0.200"
    assert out.get("freshness") == "live-registry"


def test_fetch_docs_crates(monkeypatch):
    def fake_get(url, timeout=10.0, headers=None):
        return {
            "crate": {
                "id": "serde",
                "description": "serialization framework",
                "homepage": "https://serde.rs",
                "repository": "https://github.com/serde-rs/serde",
                "documentation": "https://docs.rs/serde",
                "max_stable_version": "1.0.200",
            },
            "versions": [],
        }

    monkeypatch.setattr(info_tools, "_safe_http_get_json", fake_get)
    out = info_tools.fetch_docs("serde", ecosystem="crates.io")
    assert any("docs.rs/serde" in d["url"] for d in out["documentation_links"])
    assert out.get("source_priority") == "versioned-docs/registry-backed"


def test_web_search_rejects_repo_local_code_query(monkeypatch):
    out = info_tools.web_search("how does src/coding_agent/core/router.py work")
    assert out.get("error") == "query_rejected"
