from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import time
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request

from ..config import McpServerConfig, get_global_data_dir
from ..utils import SafeHTTPError, is_safe_url, safe_urlopen
from ..utils.safe_http_common import read_limited_response
from .client import McpClientError


def _https_url(value: Any):
    if not isinstance(value, str) or not value or any(ord(char) <= 32 for char in value) or "\\" in value:
        raise McpClientError("Invalid OAuth HTTPS URL")
    try:
        url = urlsplit(value)
        _ = url.port
    except ValueError as exc:
        raise McpClientError("Invalid OAuth HTTPS URL") from exc
    if url.scheme != "https" or not url.hostname or url.username is not None or url.fragment:
        raise McpClientError("OAuth endpoints require HTTPS without user information or fragments")
    return url


def _origin(url) -> tuple[str, int]:
    return (url.hostname or "", url.port or 443)


def _json_request(url: str, data: dict | None = None, *, form: bool = False) -> dict[str, Any]:
    _https_url(url)
    headers = {"Accept": "application/json"}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        body = (urlencode(data) if form else json.dumps(data)).encode()
    request = Request(url, headers=headers, data=body)
    try:
        with safe_urlopen(request, follow_redirects=False) as response:
            result = json.loads(read_limited_response(response))
    except (ValueError, RecursionError) as exc:
        raise McpClientError("Invalid OAuth JSON response") from exc
    if not isinstance(result, dict):
        raise McpClientError("Invalid OAuth JSON response")
    return result


def _resource_metadata(resource: str) -> dict[str, Any]:
    url = _https_url(resource)
    advertised = None
    try:
        with safe_urlopen(
            Request(resource, headers={"Accept": "text/event-stream"}),
            follow_redirects=False,
        ):
            pass
    except SafeHTTPError as exc:
        headers = getattr(exc.__cause__, "headers", {})
        challenge = headers.get("WWW-Authenticate", "") if exc.status_code == 401 else ""
        match = re.search(r'\bresource_metadata="([^"]+)"', challenge, flags=re.IGNORECASE)
        if match:
            advertised = match[1]
            if _origin(_https_url(advertised)) != _origin(url):
                raise McpClientError("MCP resource metadata must be on the server's origin") from exc
        elif exc.status_code not in {401, 405}:
            raise
    root = f"{url.scheme}://{url.netloc}/.well-known/oauth-protected-resource"
    for candidate in dict.fromkeys(filter(None, (advertised, root + url.path.rstrip("/"), root))):
        try:
            metadata = _json_request(candidate)
        except SafeHTTPError as exc:
            if exc.status_code == 404:
                continue
            raise
        if metadata.get("resource") != resource:
            raise McpClientError("OAuth resource metadata does not match the configured MCP URL")
        return metadata
    raise McpClientError("MCP server did not publish OAuth protected resource metadata")


def _authorization_metadata(resource: str) -> dict[str, Any]:
    protected = _resource_metadata(resource)
    issuers = protected.get("authorization_servers")
    if not isinstance(issuers, list) or not issuers:
        raise McpClientError("MCP server did not advertise an OAuth authorization server")
    issuer = _https_url(issuers[0])
    if issuer.query:
        raise McpClientError("OAuth issuer URL cannot contain a query")
    root = f"{issuer.scheme}://{issuer.netloc}"
    path = issuer.path.rstrip("/")
    candidates = [
        f"{root}/.well-known/oauth-authorization-server{path}",
        f"{root}/.well-known/openid-configuration{path}",
        f"{root}{path}/.well-known/openid-configuration",
    ]
    for candidate in dict.fromkeys(candidates):
        try:
            metadata = _json_request(candidate)
        except SafeHTTPError as exc:
            if exc.status_code == 404:
                continue
            raise
        challenge_methods = metadata.get("code_challenge_methods_supported")
        if metadata.get("issuer") != issuers[0] or not isinstance(challenge_methods, list) or "S256" not in challenge_methods:
            raise McpClientError("OAuth issuer mismatch or S256 PKCE not advertised")
        for key in ("authorization_endpoint", "token_endpoint"):
            _https_url(metadata.get(key))
        return metadata
    raise McpClientError("OAuth authorization server metadata not found")


def _cache_path(server: McpServerConfig) -> Path:
    key = json.dumps([server.url, server.oauth_client_id, sorted(server.oauth_scopes)])
    return get_global_data_dir() / "mcp-oauth" / (hashlib.sha256(key.encode()).hexdigest() + ".json")


def _save_token(
    server: McpServerConfig, token: dict[str, Any], client_id: str, endpoint: str,
    previous_refresh: str = "",
) -> str:
    access = token.get("access_token")
    token_type = token.get("token_type")
    if not isinstance(access, str) or not access or not isinstance(token_type, str) or token_type.lower() != "bearer":
        raise McpClientError("OAuth response did not contain a bearer access token")
    expires = token.get("expires_in")
    refresh = token.get("refresh_token") or previous_refresh
    if not isinstance(refresh, str):
        raise McpClientError("Invalid OAuth refresh token")
    path = _cache_path(server)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_mode & 0o077:
        raise McpClientError("MCP OAuth cache directory must be private")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temp_path = Path(stream.name)
            json.dump({
                "access_token": access, "refresh_token": refresh, "client_id": client_id,
                "token_endpoint": endpoint, "resource": server.url,
                "expires_at": time.time() + expires if type(expires) is int else None,
            }, stream)
        temp_path.replace(path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return access


def get_oauth_access_token(server: McpServerConfig) -> str:
    """Read or refresh the access token, raising McpClientError on failure."""
    try:
        return _get_oauth_access_token(server)
    except SafeHTTPError as exc:
        raise McpClientError(f"MCP OAuth token request failed: {exc}", status_code=exc.status_code) from exc
    except (OSError, OverflowError) as exc:
        raise McpClientError("Could not update the private MCP OAuth token cache") from exc


def _get_oauth_access_token(server: McpServerConfig) -> str:
    path = _cache_path(server)
    try:
        if path.parent.is_symlink() or path.parent.stat().st_mode & 0o077:
            raise McpClientError("MCP OAuth cache directory must be private")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise McpClientError("MCP OAuth token cache must be a private regular file")
            token = json.loads(read_limited_response(stream))
    except FileNotFoundError as exc:
        raise McpClientError(f"Run 'forgepath mcp login {server.name}' before using this MCP server") from exc
    except (OSError, ValueError, RecursionError, SafeHTTPError) as exc:
        raise McpClientError("Unable to read the private MCP OAuth token cache") from exc
    if not isinstance(token, dict) or token.get("resource") != server.url or not isinstance(token.get("access_token"), str):
        raise McpClientError("Invalid MCP OAuth token cache")
    expires_at = token.get("expires_at")
    if expires_at is None or (type(expires_at) in {int, float} and expires_at > time.time() + 30):
        return token["access_token"]
    refresh = token.get("refresh_token")
    if not refresh:
        raise McpClientError(f"MCP access token expired. Run 'forgepath mcp login {server.name}' again")
    endpoint = token.get("token_endpoint")
    client_id = token.get("client_id")
    if not isinstance(refresh, str) or not isinstance(endpoint, str) or not isinstance(client_id, str) or not client_id:
        raise McpClientError("Invalid MCP OAuth token cache")
    result = _json_request(endpoint, {
        "grant_type": "refresh_token", "refresh_token": refresh,
        "client_id": client_id, "resource": server.url,
    }, form=True)
    return _save_token(server, result, client_id, endpoint, previous_refresh=refresh)


class _Callback(HTTPServer):
    def __init__(self, state: str) -> None:
        self.state = state
        self.result: dict[str, list[str]] | None = None
        super().__init__(("127.0.0.1", 0), _CallbackHandler)


class _CallbackHandler(BaseHTTPRequestHandler):
    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(3)

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        values = parse_qs(parsed.query)
        state = values.get("state", [])
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(400, "Invalid OAuth callback host")
            return
        if parsed.path != "/callback" or len(state) != 1 or not secrets.compare_digest(
            state[0].encode("utf-8"), self.server.state.encode("ascii"),
        ):
            self.send_error(400, "Invalid OAuth callback")
            return
        if len(values.get("code", [])) != 1 and not values.get("error"):
            self.send_error(400, "Invalid OAuth response")
            return
        self.server.result = values
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b"Return to Forgepath to see the login result.")

    def log_message(self, format: str, *args: Any) -> None:
        pass


def login(server: McpServerConfig, show_url: Callable[[str], None], *, open_browser: bool = True) -> None:
    """Explicitly authorize a configured MCP server using OAuth PKCE."""
    try:
        _login(server, show_url, open_browser=open_browser)
    except SafeHTTPError as exc:
        raise McpClientError(f"MCP OAuth login failed: {exc}", status_code=exc.status_code) from exc
    except (OSError, webbrowser.Error, OverflowError) as exc:
        raise McpClientError("Could not complete local MCP OAuth login") from exc


def _login(server: McpServerConfig, show_url: Callable[[str], None], *, open_browser: bool) -> None:
    metadata = _authorization_metadata(server.url)
    verifier = secrets.token_urlsafe(32)
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with _Callback(state) as callback:
        redirect_uri = f"http://127.0.0.1:{callback.server_port}/callback"
        client_id = server.oauth_client_id
        if not client_id:
            registration = metadata.get("registration_endpoint")
            if not isinstance(registration, str) or not registration:
                raise McpClientError("Set oauth_client_id for this MCP server; dynamic registration is unavailable")
            client = _json_request(registration, {
                "client_name": "Forgepath",
                "redirect_uris": [redirect_uri],
                "token_endpoint_auth_method": "none",
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
            })
            client_id = client.get("client_id")
            if not isinstance(client_id, str) or not client_id or client.get("token_endpoint_auth_method", "none") != "none":
                raise McpClientError("OAuth server did not register a public client")
        params = {
            "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state,
            "resource": server.url,
        }
        if server.oauth_scopes:
            params["scope"] = " ".join(server.oauth_scopes)
        authorization = _https_url(metadata["authorization_endpoint"])
        if not is_safe_url(authorization.geturl()):
            raise McpClientError("OAuth authorization endpoint must resolve to a public HTTPS address")
        url = authorization._replace(query="&".join(filter(None, (authorization.query, urlencode(params))))).geturl()
        show_url(url)
        if open_browser:
            webbrowser.open(url)
        deadline = time.monotonic() + 180
        while callback.result is None and (remaining := deadline - time.monotonic()) > 0:
            callback.timeout = min(remaining, 1)
            callback.handle_request()
        if callback.result is None:
            raise McpClientError("MCP OAuth login timed out")
        if "error" in callback.result:
            raise McpClientError("MCP OAuth authorization was declined or failed")
        code = callback.result["code"][0]
    endpoint = metadata["token_endpoint"]
    token = _json_request(endpoint, {
        "grant_type": "authorization_code", "client_id": client_id, "code": code,
        "redirect_uri": redirect_uri, "code_verifier": verifier, "resource": server.url,
    }, form=True)
    _save_token(server, token, client_id, endpoint)
