import io
import json
from urllib.parse import parse_qs, urlsplit

import pytest

import forgepath.core.tools.info_tools as info_tools
from forgepath.core.utils import safe_local_http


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
    monkeypatch.setenv("FORGEPATH_SEARXNG_URL", "")
    monkeypatch.delenv("FORGEPATH_SEARCH_API_URL", raising=False)
    monkeypatch.delenv("FORGEPATH_SEARCH_API_KEY", raising=False)
    out = info_tools.web_search("pytest assertion rewrite error")
    assert out["status"] == "not_configured"
    assert "policy" in out


def test_web_search_rejects_local_path_or_secret(monkeypatch):
    monkeypatch.setenv("FORGEPATH_SEARXNG_URL", "http://localhost:8080")
    out = info_tools.web_search("error in /home/user/project/secret.txt")
    assert out.get("error") == "query_rejected"


def test_web_search_configured_uses_safe_post(monkeypatch):
    monkeypatch.setenv("FORGEPATH_SEARXNG_URL", "")
    monkeypatch.setenv("FORGEPATH_SEARCH_API_URL", "https://search.example/api")
    monkeypatch.setenv("FORGEPATH_SEARCH_API_KEY", "k")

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


@pytest.mark.parametrize(("base", "path"), [
    ("http://localhost:8080/", "/search"),
    ("http://127.0.0.1:8123/tools/searx/search/", "/tools/searx/search"),
    ("http://[::1]:8080/tools/searx", "/tools/searx/search"),
])
def test_web_search_uses_local_searxng_directly(monkeypatch, base, path):
    monkeypatch.setenv("FORGEPATH_SEARXNG_URL", base)
    monkeypatch.setenv("FORGEPATH_SEARCH_API_URL", "https://search.example/api")
    monkeypatch.setenv("FORGEPATH_SEARCH_API_KEY", "generic-key")
    query = "pytest ääkköset & timeout"

    def open_direct(req, timeout):
        parsed = urlsplit(req.full_url)
        assert req.get_method() == "GET"
        assert parsed.netloc == urlsplit(base).netloc
        assert parsed.path == path
        assert parse_qs(parsed.query) == {"q": [query], "format": ["json"]}
        assert req.get_header("Authorization") is None
        assert req.get_header("Accept") == "application/json"
        return io.BytesIO(json.dumps({"results": [
            {"url": "https://example.org/a", "title": "Title", "content": "Summary"},
            {"url": "https://example.org/b", "title": "Other", "content": "Other"},
        ]}).encode())

    monkeypatch.setattr(safe_local_http._direct_opener, "open", open_direct)
    out = info_tools.web_search(query, max_results=1)
    assert out["status"] == "ok"
    assert out["results"] == [{"url": "https://example.org/a", "title": "Title", "snippet": "Summary"}]


@pytest.mark.parametrize("base", ["http://169.254.169.254/", "https://example.org", "http://user@localhost:8080/"])
def test_web_search_searxng_rejects_unapproved_urls(monkeypatch, base):
    monkeypatch.setenv("FORGEPATH_SEARXNG_URL", base)
    out = info_tools.web_search("pytest assertion rewrite error")
    assert out["kind"] == "security"


def test_web_search_searxng_explains_json_configuration_on_forbidden(monkeypatch):
    monkeypatch.setenv("FORGEPATH_SEARXNG_URL", "http://localhost:8080")

    def forbidden(*args, **kwargs):
        raise info_tools.SafeHTTPError("Forbidden", kind="http_status", status_code=403)

    monkeypatch.setattr(info_tools, "safe_local_urlopen", forbidden)
    out = info_tools.web_search("pytest assertion rewrite error")
    assert out["status"] == "error"
    assert "search.formats" in out["error"]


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
    out = info_tools.web_search("how does src/forgepath/core/router.py work")
    assert out.get("error") == "query_rejected"
