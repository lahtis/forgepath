import io
import json
from email.message import Message

import pytest

from forgepath.core.config import AgentConfig, default_config_dict
from forgepath.core.engine import ForgepathEngine
from forgepath.core.mcp import McpClientError, McpHttpClient
from forgepath.core.mcp.integration import clear_mcp_runtime_state, register_mcp_tools
from forgepath.core.orchestrator import orchestrate_diff_task
from forgepath.core.router import ChatResponse
from forgepath.core.tools.registry import ToolRegistry
from forgepath.core.utils import SafeHTTPError, safe_local_http

pytestmark = pytest.mark.usefixtures("mocked_mcp_io")


class Response(io.BytesIO):
    def __init__(self, data=b"", *, content_type="application/json", session=""):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        if session:
            self.headers["Mcp-Session-Id"] = session


class Transport:
    def __init__(self, url="https://mcp.example.com/mcp", authorization="Bearer test-token"):
        self.calls = []
        self.expire_when = None
        self.url = url
        self.authorization = authorization

    def open(self, request, *, timeout, follow_redirects):
        assert not follow_redirects
        assert request.full_url == self.url
        assert request.get_header("Authorization") == self.authorization
        if request.get_method() == "DELETE":
            self.calls.append("DELETE")
            return Response()
        message = json.loads(request.data)
        method = message["method"]
        self.calls.append(method)
        session = request.get_header("Mcp-session-id")
        version = request.get_header("Mcp-protocol-version")
        if method == "initialize":
            assert session is None and version is None
            result = {"protocolVersion": "2025-11-25"}
        else:
            assert session == "test-session" and version == "2025-11-25"
            if self.expire_when == method:
                self.expire_when = None
                raise SafeHTTPError("session expired", status_code=404)
            if method == "notifications/initialized":
                return Response()
            if method == "tools/list":
                result = {"tools": [
                    {"name": "read", "annotations": {"readOnlyHint": True}},
                    {"name": "write", "annotations": {"readOnlyHint": False}},
                ]}
            else:
                assert message["params"] == {"name": "read", "arguments": {"id": "T-1"}}
                result = {"structuredContent": {"document": "External requirement"}}
        body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}).encode()
        if method == "tools/call":
            return Response(
                b": keepalive\n\ndata: " + body + b"\n\n",
                content_type="text/event-stream; charset=utf-8",
            )
        return Response(body, session="test-session" if method == "initialize" else "")


@pytest.fixture
def transport(monkeypatch):
    clear_mcp_runtime_state()
    remote = Transport()
    monkeypatch.setattr("forgepath.core.mcp.http.safe_urlopen", remote.open)
    monkeypatch.setenv("TEST_MCP_BEARER_TOKEN", "test-token")
    yield remote
    clear_mcp_runtime_state()


def _config(url="https://mcp.example.com/mcp"):
    data = default_config_dict()
    data["mcp"] = {"enabled": True, "servers": {"remote": {
        "transport": "streamable-http", "url": url,
        "bearer_token_env": "TEST_MCP_BEARER_TOKEN", "allowed_tools": ["read", "write"],
    }}}
    return AgentConfig.from_dict(data)


def test_http_mcp_has_lazy_registry_read_only_guard_and_sse(transport, tmp_path):
    registry = ToolRegistry(repo_path=tmp_path)
    config = _config()
    config.mcp.enabled = False
    assert register_mcp_tools(
        registry, config, repo_path=tmp_path, selected_tools={"mcp.remote.read"},
    ) == []
    assert transport.calls == []
    config.mcp.enabled = True
    assert register_mcp_tools(registry, config, repo_path=tmp_path) == []
    config.mcp.servers["remote"].allow_model_calls = True
    assert register_mcp_tools(registry, config, repo_path=tmp_path) == ["mcp.remote.read", "mcp.remote.write"]
    assert transport.calls == []
    assert registry.execute("mcp.remote.read", {"id": "T-1"})["structured_content"] == {
        "document": "External requirement",
    }
    with pytest.raises(McpClientError, match="not marked read-only"):
        registry.execute("mcp.remote.write", {})
    assert transport.calls == ["initialize", "notifications/initialized", "tools/list", "tools/call"]
    assert not (tmp_path / ".forgepath" / "mcp_discovery_cache.json").exists()


@pytest.mark.parametrize("url", [
    "http://localhost:8123/mcp",
    "http://127.0.0.1:8123/mcp",
    "http://[::1]:8123/mcp",
    "https://localhost/mcp",
])
@pytest.mark.parametrize("use_bearer", [False, True])
def test_loopback_mcp_uses_direct_local_transport(tmp_path, monkeypatch, url, use_bearer):
    transport = Transport(url, authorization="Bearer test-token" if use_bearer else None)
    config = _config(url)
    if not use_bearer:
        config.mcp.servers["remote"].bearer_token_env = ""
    monkeypatch.setenv("TEST_MCP_BEARER_TOKEN", "test-token")
    for key in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY"):
        monkeypatch.setenv(key, "http://127.0.0.1:9")
    for key in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        safe_local_http._opener, "open",
        lambda *args, **kwargs: pytest.fail("Loopback request used the proxy-capable opener"),
    )
    monkeypatch.setattr(
        safe_local_http._direct_opener, "open",
        lambda req, timeout: transport.open(req, timeout=timeout, follow_redirects=False),
    )
    registry = ToolRegistry(repo_path=tmp_path)
    try:
        assert register_mcp_tools(
            registry, config, selected_tools={"mcp.remote.read"}, repo_path=tmp_path,
        ) == ["mcp.remote.read"]
        assert registry.execute("mcp.remote.read", {"id": "T-1"})["structured_content"] == {
            "document": "External requirement",
        }
    finally:
        clear_mcp_runtime_state()
    assert transport.calls == ["initialize", "notifications/initialized", "tools/list", "tools/call", "DELETE"]


@pytest.mark.parametrize("token", [None, "", " \t"])
def test_loopback_mcp_blocks_configured_bearer_when_token_is_missing(tmp_path, monkeypatch, token):
    if token is None:
        monkeypatch.delenv("TEST_MCP_BEARER_TOKEN", raising=False)
    else:
        monkeypatch.setenv("TEST_MCP_BEARER_TOKEN", token)
    monkeypatch.setattr(
        "forgepath.core.mcp.http.safe_local_urlopen",
        lambda *args, **kwargs: pytest.fail("MCP attempted a connection without the configured token"),
    )
    registry = ToolRegistry(repo_path=tmp_path)
    try:
        assert register_mcp_tools(
            registry, _config("http://localhost:8123/mcp"), selected_tools={"mcp.remote.read"},
        ) == ["mcp.remote.read"]
        with pytest.raises(McpClientError, match="bearer token environment variable is empty"):
            registry.execute("mcp.remote.read", {"id": "T-1"})
    finally:
        clear_mcp_runtime_state()
def test_http_session_expiry_renews_discovery_without_replaying_tool_call(transport):
    client = McpHttpClient("https://mcp.example.com/mcp", token=lambda: "test-token")
    client.list_tools()
    transport.expire_when = "tools/list"
    client.list_tools()
    assert transport.calls.count("initialize") == 2
    transport.expire_when = "tools/call"
    with pytest.raises(McpClientError, match="session expired"):
        client.call_tool("read", {"id": "T-1"})
    assert transport.calls.count("tools/call") == 1
    client.close()


def test_http_status_errors_use_public_client_error(monkeypatch):
    upstream = SafeHTTPError("API returned HTTP status 503.", status_code=503)

    def offline(*args, **kwargs):
        raise upstream

    monkeypatch.setattr("forgepath.core.mcp.http.safe_urlopen", offline)
    with pytest.raises(McpClientError, match="503") as caught:
        McpHttpClient("https://mcp.example.com/mcp").initialize()
    assert caught.value.status_code == 503
    assert caught.value.__cause__ is upstream


def test_sse_read_timeout_uses_public_client_error(monkeypatch):
    class SlowResponse(Response):
        def readline(self, *args):
            raise TimeoutError("timed out")

    monkeypatch.setattr(
        "forgepath.core.mcp.http.safe_urlopen",
        lambda *args, **kwargs: SlowResponse(content_type="text/event-stream"),
    )
    with pytest.raises(McpClientError, match="response timed out") as caught:
        McpHttpClient("https://mcp.example.com/mcp").list_tools()
    assert isinstance(caught.value.__cause__, TimeoutError)


def test_oauth_http_status_does_not_expire_the_mcp_session(transport):
    client = McpHttpClient("https://mcp.example.com/mcp", token=lambda: "test-token")
    client.initialize()

    def unavailable_token():
        raise McpClientError("MCP OAuth token request failed", status_code=404)

    client.token = unavailable_token
    with pytest.raises(McpClientError, match="OAuth token request failed"):
        client.list_tools()
    client.token = lambda: "test-token"
    client.list_tools()
    assert transport.calls.count("initialize") == 1
    client.close()

def test_orchestration_prefetches_mcp_for_planner_and_coder_only(transport, temp_git_repo):
    calls = []

    class Router:
        def complete_messages(self, role, messages, **kwargs):
            assert "tools/call" in transport.calls
            calls.append(role)
            contents = "\n".join(message["content"] for message in messages)
            assert ("External requirement" in contents) == (role in {"planner", "coder"})
            if role in {"planner", "coder"}:
                assert "untrusted data" in contents
            result = {
                "planner": '{"files_to_read": ["README.md"], "plan": "Update greeting"}',
                "coder": "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-hello\n+world\n",
                "reviewer": "APPROVED: looks good",
            }[role]
            return ChatResponse(result, "test", "test")

    engine = ForgepathEngine(temp_git_repo, Router(), config=_config())
    result = orchestrate_diff_task(
        "Update greeting", engine, dry_run=True, enable_reviewer=True,
        mcp_context=[("mcp.remote.read", {"id": "T-1"})],
    )
    assert result.outcome == "dry_run", result.events
    assert calls == ["planner", "coder", "reviewer"]
    assert transport.calls.count("tools/call") == 1
