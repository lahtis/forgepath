import sys
import textwrap

import pytest

from forgepath.core.mcp import McpClientError, McpStdioClient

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
            {"name":"echo","description":"Echo text","inputSchema":{"type":"object","properties":{"text":{"type":"string"}}},"annotations":{"readOnlyHint":True}},
            {"name":"write_secret","description":"Write","inputSchema":{"type":"object"},"annotations":{"readOnlyHint":False}}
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


def write_fake_server(tmp_path):
    p = tmp_path / "fake_mcp_server.py"
    p.write_text(textwrap.dedent(FAKE_SERVER), encoding="utf-8")
    return p


def test_stdio_client_list_tools(tmp_path):
    server = write_fake_server(tmp_path)
    with McpStdioClient(sys.executable, [str(server)], timeout=5) as c:
        tools = c.list_tools()
    names = [t.name for t in tools]
    assert names == ["echo", "write_secret"]
    assert tools[0].read_only_hint is True


def test_stdio_client_call_read_only_tool(tmp_path):
    server = write_fake_server(tmp_path)
    with McpStdioClient(sys.executable, [str(server)], timeout=5) as c:
        res = c.call_tool("echo", {"text": "hello"}, read_only_only=True)
    assert res.text == "hello"
    assert res.is_error is False


def test_stdio_client_blocks_non_read_only(tmp_path):
    server = write_fake_server(tmp_path)
    with McpStdioClient(sys.executable, [str(server)], timeout=5) as c:
        with pytest.raises(McpClientError, match="not marked read-only"):
            c.call_tool("write_secret", {}, read_only_only=True)


def test_stdio_serialization_error_uses_public_client_error(tmp_path):
    with McpStdioClient(sys.executable, [str(write_fake_server(tmp_path))]) as client:
        with pytest.raises(McpClientError, match="Invalid MCP stdio request") as caught:
            client.request("tools/list", {"invalid": object()})
    assert isinstance(caught.value.__cause__, TypeError)
