from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import AgentConfig, McpServerConfig
from ..tools.registry import Tool, ToolRegistry
from .client import McpClientError, McpStdioClient


def register_mcp_tools(registry: ToolRegistry, config: AgentConfig, *, repo_path: Path | None = None) -> list[str]:
    """Register allowed read-only MCP tools into the local ToolRegistry.

    Phase 2: opt-in, read-only only, explicit allowlist required. Errors are
    isolated per server so normal tools remain available.
    """
    mcp = getattr(config, "mcp", None)
    if mcp is None or not bool(getattr(mcp, "enabled", False)):
        return []
    if str(getattr(mcp, "loading_strategy", "lazy")).lower() == "disabled":
        return []

    registered: list[str] = []
    for sname, srv in (getattr(mcp, "servers", {}) or {}).items():
        try:
            registered.extend(_register_server_tools(registry, sname, srv, mcp))
        except Exception:
            # Isolate MCP failures; core tools must still work.
            continue
    return registered


def _register_server_tools(registry: ToolRegistry, server_name: str, srv: McpServerConfig, mcp_cfg: Any) -> list[str]:
    if not bool(getattr(srv, "enabled", True)):
        return []
    allowed = {str(x) for x in (getattr(srv, "allowed_tools", []) or []) if str(x)}
    if not allowed:
        # Phase 2 safety: explicit allowlist required.
        return []
    if str(getattr(srv, "transport", "stdio")).lower() != "stdio":
        # Phase 2 start: stdio only.
        return []

    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    if not command:
        return []

    timeout = min(30.0, max(1.0, float(getattr(mcp_cfg, "idle_timeout", 30) or 30)))
    client = McpStdioClient(command, args, timeout=timeout)
    try:
        tools = client.list_tools()
    finally:
        client.close()

    out: list[str] = []
    for t in tools:
        if t.name not in allowed:
            continue
        if t.read_only_hint is not True:
            continue
        reg_name = f"mcp.{server_name}.{t.name}"
        if registry.get(reg_name) is not None:
            continue

        def _make_func(c=client.__class__, cmd=command, argv=args, tool_name=t.name, to=timeout):
            def _call(**kwargs: Any) -> dict[str, Any]:
                with c(cmd, argv, timeout=to) as cli:
                    res = cli.call_tool(tool_name, kwargs, read_only_only=True)
                return {
                    "status": "ok" if not res.is_error else "error",
                    "tool": tool_name,
                    "text": res.text,
                    "content": res.content,
                    "is_error": res.is_error,
                }
            _call.__name__ = reg_name.replace(".", "_")
            return _call

        desc = (t.description or "").strip()
        if desc:
            desc = f"[MCP:{server_name}] {desc}"
        else:
            desc = f"[MCP:{server_name}] {t.name}"
        schema = t.input_schema if isinstance(t.input_schema, dict) else {"type": "object", "properties": {}}
        registry.register(
            Tool.from_func(
                _make_func(),
                name=reg_name,
                description=desc,
                parameters=schema,
                risk="low",
                idempotent=True,
                priority_group="mcp",
                source_type="external-mcp",
                use_when=f"When the task needs read-only data from MCP server '{server_name}' tool '{t.name}'.",
            )
        )
        out.append(reg_name)
    return out
