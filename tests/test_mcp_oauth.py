import base64
import hashlib
import io
import json
import stat
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest

from forgepath.core.config import McpServerConfig
from forgepath.core.mcp import McpClientError, login_oauth, oauth
from forgepath.core.utils import SafeHTTPError

pytestmark = pytest.mark.usefixtures("mocked_mcp_io")

_RESOURCE = "https://mcp.example.com/mcp"


def test_oauth_discovery_uses_resource_challenge_and_validates_issuer(monkeypatch):
    protected = _RESOURCE + "/.well-known/oauth-protected-resource"

    def open_unauthenticated(request, *, follow_redirects):
        assert not follow_redirects
        assert request.full_url == _RESOURCE
        assert request.get_header("Authorization") is None
        response = HTTPError(_RESOURCE, 401, "", {
            "WWW-Authenticate": f'Bearer resource_metadata="{protected}"',
        }, io.BytesIO())
        raise SafeHTTPError("unauthorized", status_code=401) from response

    monkeypatch.setattr(oauth, "safe_urlopen", open_unauthenticated)
    issuer = "https://auth.example.com/tenant"
    endpoints = {
        "issuer": issuer, "authorization_endpoint": issuer + "/authorize",
        "token_endpoint": issuer + "/token", "code_challenge_methods_supported": ["S256"],
    }

    def fetch(url):
        if url == protected:
            return {"resource": _RESOURCE, "authorization_servers": [issuer]}
        assert url == "https://auth.example.com/.well-known/oauth-authorization-server/tenant"
        return endpoints

    monkeypatch.setattr(oauth, "_json_request", fetch)
    assert oauth._authorization_metadata(_RESOURCE) == endpoints
    endpoints["issuer"] = "https://different.example.com"
    with pytest.raises(McpClientError, match="issuer mismatch"):
        oauth._authorization_metadata(_RESOURCE)


def test_oauth_pkce_registration_token_cache_and_refresh(monkeypatch, tmp_path):
    server = McpServerConfig(name="remote", url=_RESOURCE, transport="streamable-http", oauth=True)
    monkeypatch.setattr(oauth, "get_global_data_dir", lambda: tmp_path)
    issuer = "https://auth.example.com"
    monkeypatch.setattr(oauth, "_authorization_metadata", lambda _: {
        "authorization_endpoint": issuer + "/authorize",
        "token_endpoint": issuer + "/token",
        "registration_endpoint": issuer + "/register",
    })
    callback = SimpleNamespace(server_port=8123, result=None)

    class Callback:
        def __init__(self, state):
            callback.state = state

        def __enter__(self):
            return callback

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(oauth, "_Callback", Callback)
    monkeypatch.setattr(oauth, "is_safe_url", lambda url: url == issuer + "/authorize")
    captured = {}

    def show_url(url):
        parsed = urlsplit(url)
        assert parsed.path == "/authorize"
        query = parse_qs(parsed.query)
        assert query["state"] == [callback.state]
        assert query["resource"] == [_RESOURCE]
        assert query["client_id"] == ["registered-client"]
        captured["challenge"] = query["code_challenge"][0]
        callback.result = {"code": ["authorization-code"]}

    def exchange(url, data, *, form=False):
        if url.endswith("/register"):
            assert not form
            assert data["token_endpoint_auth_method"] == "none"
            assert data["redirect_uris"] == ["http://127.0.0.1:8123/callback"]
            return {"client_id": "registered-client"}
        assert url.endswith("/token") and form
        assert data["resource"] == _RESOURCE
        if data["grant_type"] == "authorization_code":
            assert data["code"] == "authorization-code"
            verifier = hashlib.sha256(data["code_verifier"].encode()).digest()
            assert base64.urlsafe_b64encode(verifier).decode().rstrip("=") == captured["challenge"]
            return {"access_token": "first", "refresh_token": "refresh", "token_type": "Bearer", "expires_in": 3600}
        assert data["refresh_token"] == "refresh"
        return {"access_token": "second", "token_type": "Bearer", "expires_in": 3600}

    monkeypatch.setattr(oauth, "_json_request", exchange)
    login_oauth(server, show_url, open_browser=False)
    path = oauth._cache_path(server)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert oauth.get_oauth_access_token(server) == "first"
    cached = json.loads(path.read_text())
    cached["expires_at"] = 0
    path.write_text(json.dumps(cached))
    assert oauth.get_oauth_access_token(server) == "second"
    assert json.loads(path.read_text())["refresh_token"] == "refresh"


def test_public_oauth_login_exposes_http_status_on_failure(monkeypatch):
    upstream = SafeHTTPError("API returned HTTP status 503.", status_code=503)

    def offline(resource):
        raise upstream

    monkeypatch.setattr(oauth, "_authorization_metadata", offline)
    server = McpServerConfig(name="remote", url=_RESOURCE, transport="streamable-http", oauth=True)
    with pytest.raises(McpClientError, match="OAuth login failed") as caught:
        login_oauth(server, lambda _url: None, open_browser=False)
    assert caught.value.status_code == 503
    assert caught.value.__cause__ is upstream


def test_oauth_callback_rejects_bad_state(monkeypatch):
    handler = object.__new__(oauth._CallbackHandler)
    handler.server = SimpleNamespace(state="expected", result=None, server_port=8123)
    handler.headers = {"Host": "127.0.0.1:8123"}
    handler.path = "/callback?state=wrong&code=injected"
    errors = []
    monkeypatch.setattr(handler, "send_error", lambda status, message: errors.append(status))
    handler.do_GET()
    assert errors == [400]
    assert handler.server.result is None
