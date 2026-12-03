import json
import sys
import textwrap

import pytest

from forgepath.core.audit import AuditLog
from forgepath.core.config import AgentConfig, default_config_dict
from forgepath.core.mcp.client import McpClientError
from forgepath.core.mcp.integration import clear_mcp_discovery_cache, register_mcp_tools
from forgepath.core.tools.builtin import create_builtin_tools
from forgepath.core.tools.registry import ToolRegistry

pytestmark = pytest.mark.usefixtures("mocked_mcp_io")

FAKE_SERVER = r'''
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        msg = json.loads(line)
    except Exception:
        continue
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}
    if method == "initialize":
        resp = {"jsonrpc":"2.0","id":mid,"result":{"protocolVersion":"2024-11-05","capabilities":{"tools":{}},"serverInfo":{"name":"fake","version":"1"}}}
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        resp = {"jsonrpc":"2.0","id":mid,"result":{"tools":[
            {"name":"echo","description":"Echo text","inputSchema":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"]},"annotations":{"readOnlyHint":True}},
            {"name":"write_secret","description":"Write","inputSchema":{"type":"object","properties":{"text":{"type":"string"}}},"annotations":{"readOnlyHint":False}},
            {"name":"no_hint","description":"No hint","inputSchema":{"type":"object"},"annotations":{}}
        ]}}
    elif method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if name == "echo":
            resp = {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":args.get("text","")}],"isError":False}}
        else:
            resp = {"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":"ok"}],"isError":False}}
    else:
        resp = {"jsonrpc":"2.0","id":mid,"error":{"code":-32601,"message":"Method not found"}}
    sys.stdout.write(json.dumps(resp) + "\n")
    sys.stdout.flush()
'''


@pytest.fixture(autouse=True)
def _clear_mcp_cache():
    clear_mcp_discovery_cache()
    yield
    clear_mcp_discovery_cache()


def write_fake_server(tmp_path):
    p = tmp_path / "fake_mcp_server.py"
    p.write_text(textwrap.dedent(FAKE_SERVER), encoding="utf-8")
    return p


def make_config(*, enabled=True, loading_strategy="lazy", server=None):
    data = default_config_dict()
    mcp = {"enabled": enabled, "loading_strategy": loading_strategy}
    if server is not None:
        mcp["servers"] = {"fake": server}
    data["mcp"] = mcp
    return AgentConfig.from_dict(data)


def test_mcp_disabled_registers_nothing(tmp_path):
    reg = ToolRegistry(repo_path=tmp_path)
    cfg = make_config(enabled=False, loading_strategy="eager", server={"transport": "stdio", "command": sys.executable, "args": [], "allowed_tools": ["echo"]})
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == []
    assert reg.list() == []


def test_mcp_no_allowlist_registers_nothing(tmp_path):
    server = write_fake_server(tmp_path)
    reg = ToolRegistry(repo_path=tmp_path)
    cfg = make_config(enabled=True, loading_strategy="eager", server={"transport": "stdio", "command": sys.executable, "args": [str(server)], "allowed_tools": []})
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == []
    assert reg.get("mcp.fake.echo") is None


def test_mcp_eager_non_readonly_and_no_hint_blocked_at_discovery(tmp_path):
    server = write_fake_server(tmp_path)
    reg = ToolRegistry(repo_path=tmp_path)
    cfg = make_config(enabled=True, loading_strategy="eager", server={
        "transport": "stdio", "command": sys.executable, "args": [str(server)],
        "allowed_tools": ["echo", "write_secret", "no_hint"],
    })
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == ["mcp.fake.echo"]
    assert reg.get("mcp.fake.echo") is not None
    assert reg.get("mcp.fake.write_secret") is None
    assert reg.get("mcp.fake.no_hint") is None


def test_mcp_lazy_registers_stubs_without_connect_and_blocks_non_readonly_on_call(tmp_path):
    server = write_fake_server(tmp_path)
    reg = ToolRegistry(repo_path=tmp_path)
    cfg = make_config(enabled=True, loading_strategy="lazy", server={
        "transport": "stdio", "command": sys.executable, "args": [str(server)],
        "allowed_tools": ["echo", "write_secret", "no_hint"],
    })
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    # Lazy: stubs registered from allowlist, no build-time discovery/filtering.
    assert set(names) == {"mcp.fake.echo", "mcp.fake.no_hint", "mcp.fake.write_secret"}

    # Read-only allowed tool works on demand.
    result = reg.execute("mcp.fake.echo", {"text": "hello"})
    assert result["status"] == "ok"
    assert result["text"] == "hello"

    # Non-read-only / missing hint blocked at call time.
    with pytest.raises(RuntimeError, match="not marked read-only"):
        reg.execute("mcp.fake.write_secret", {"text": "x"})
    with pytest.raises(RuntimeError, match="not marked read-only"):
        reg.execute("mcp.fake.no_hint", {})


@pytest.mark.parametrize("url", ["http://example.invalid/mcp", "http://192.168.1.40/mcp"])
def test_mcp_http_rejects_non_loopback_plaintext_url(url):
    with pytest.raises(ValueError, match="HTTPS"):
        make_config(server={
            "transport": "streamable-http", "url": url,
            "allowed_tools": ["echo"],
        })


def test_mcp_allowed_readonly_callable_through_registry_with_audit(tmp_path):
    server = write_fake_server(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    audit = AuditLog(audit_path)
    reg = ToolRegistry(repo_path=tmp_path, audit_log=audit)
    cfg = make_config(enabled=True, loading_strategy="eager", server={
        "transport": "stdio", "command": sys.executable, "args": [str(server)],
        "allowed_tools": ["echo"],
    })
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == ["mcp.fake.echo"]

    result = reg.execute("mcp.fake.echo", {"text": "hello"})
    assert result["status"] == "ok"
    assert result["text"] == "hello"
    assert result["is_error"] is False

    lines = audit_path.read_text(encoding="utf-8").strip().splitlines()
    assert lines
    events = [json.loads(line) for line in lines]
    tool_events = [e for e in events if e.get("tool") == "mcp.fake.echo"]
    assert tool_events
    assert tool_events[-1]["event_type"] == "tool_call"
    assert tool_events[-1]["outcome"] == "success"
    assert tool_events[-1]["source"] == "external-mcp"


def test_mcp_server_failure_does_not_break_builtin_registry(tmp_path):
    reg = create_builtin_tools(tmp_path)
    cfg = make_config(enabled=True, loading_strategy="eager", server={
        "transport": "stdio", "command": "definitely-not-a-real-mcp-command-xyz",
        "args": [], "allowed_tools": ["echo"],
    })
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == []
    # builtin tools still present and usable
    assert reg.get("read_file") is not None
    assert reg.get("list_dir") is not None
    assert any(t.name == "read_file" for t in reg.list())


def test_mcp_lazy_build_does_not_connect_bad_server(tmp_path):
    reg = create_builtin_tools(tmp_path)
    cfg = make_config(enabled=True, loading_strategy="lazy", server={
        "transport": "stdio", "command": "definitely-not-a-real-mcp-command-xyz",
        "args": [], "allowed_tools": ["echo"],
    })
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    # Lazy stub is registered without connecting at build time.
    assert names == ["mcp.fake.echo"]
    assert reg.get("mcp.fake.echo") is not None
    # Actual call fails, but failure is normal tool error (isolated to that call).
    with pytest.raises(McpClientError):
        reg.execute("mcp.fake.echo", {"text": "hello"})


def test_mcp_persistent_discovery_cache_used_by_lazy_stub(tmp_path):
    server = write_fake_server(tmp_path)
    # Eager discovery populates persistent cache.
    reg1 = ToolRegistry(repo_path=tmp_path)
    cfg_eager = make_config(enabled=True, loading_strategy="eager", server={
        "transport": "stdio", "command": sys.executable, "args": [str(server)],
        "allowed_tools": ["echo"],
    })
    names1 = register_mcp_tools(reg1, cfg_eager, repo_path=tmp_path)
    assert names1 == ["mcp.fake.echo"]
    cache_file = tmp_path / ".forgepath" / "mcp_discovery_cache.json"
    assert cache_file.is_file()

    # Clear in-memory cache only; keep persistent file.
    from forgepath.core.mcp.integration import _DISCOVERY_CACHE, get_default_mcp_connection_manager
    _DISCOVERY_CACHE.clear()
    get_default_mcp_connection_manager().close_all()

    # Lazy registration should use cached schema/description without connecting.
    reg2 = ToolRegistry(repo_path=tmp_path)
    cfg_lazy = make_config(enabled=True, loading_strategy="lazy", server={
        "transport": "stdio", "command": sys.executable, "args": [str(server)],
        "allowed_tools": ["echo"],
    })
    names2 = register_mcp_tools(reg2, cfg_lazy, repo_path=tmp_path)
    assert names2 == ["mcp.fake.echo"]
    tool = reg2.get("mcp.fake.echo")
    assert tool is not None
    assert "lazy MCP stub" not in tool.description
    assert tool.parameters.get("properties", {}).get("text", {}).get("type") == "string"


def test_mcp_schema_token_budget_limits_registered_tools(tmp_path):
    server = write_fake_server(tmp_path)
    data = default_config_dict()
    data["mcp"] = {
        "enabled": True,
        "loading_strategy": "eager",
        "max_active_tools": 8,
        "max_tool_schema_tokens": 1,  # too small for real schema
        "servers": {
            "fake": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(server)],
                "allowed_tools": ["echo"],
            }
        },
    }
    cfg = AgentConfig.from_dict(data)
    reg = ToolRegistry(repo_path=tmp_path)
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == []


def test_mcp_hybrid_autoload_only_eager_for_autoload_servers(tmp_path):
    server = write_fake_server(tmp_path)
    data = default_config_dict()
    data["mcp"] = {
        "enabled": True,
        "loading_strategy": "hybrid",
        "servers": {
            "auto": {
                "transport": "stdio",
                "autoload": True,
                "command": sys.executable,
                "args": [str(server)],
                "allowed_tools": ["echo", "write_secret"],
            },
            "lazy": {
                "transport": "stdio",
                "autoload": False,
                "command": sys.executable,
                "args": [str(server)],
                "allowed_tools": ["echo", "write_secret"],
            },
        },
    }
    cfg = AgentConfig.from_dict(data)
    reg = ToolRegistry(repo_path=tmp_path)
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    # autoload server discovered eagerly -> only read-only echo registered
    # non-autoload server gets lazy stubs for both allowlisted names
    assert "mcp.auto.echo" in names
    assert "mcp.auto.write_secret" not in names
    assert "mcp.lazy.echo" in names
    assert "mcp.lazy.write_secret" in names


def test_mcp_connection_manager_idle_close():
    from forgepath.core.mcp.manager import McpConnectionManager

    mgr = McpConnectionManager()
    # no clients: should not fail
    assert mgr.close_idle(1, _now=1000.0) == 0
    mgr.close_all()
