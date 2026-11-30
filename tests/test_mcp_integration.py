import json
import sys
import textwrap

import pytest

from forgepath.core.audit import AuditLog
from forgepath.core.config import AgentConfig, default_config_dict
from forgepath.core.mcp.integration import clear_mcp_discovery_cache, register_mcp_tools
from forgepath.core.tools.builtin import create_builtin_tools
from forgepath.core.tools.registry import ToolRegistry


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


def test_mcp_non_stdio_transport_blocked(tmp_path):
    reg = ToolRegistry(repo_path=tmp_path)
    cfg = make_config(enabled=True, loading_strategy="eager", server={
        "transport": "streamable-http", "url": "https://example.invalid/mcp",
        "allowed_tools": ["echo"],
    })
    names = register_mcp_tools(reg, cfg, repo_path=tmp_path)
    assert names == []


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
    with pytest.raises(Exception):
        reg.execute("mcp.fake.echo", {"text": "hello"})
