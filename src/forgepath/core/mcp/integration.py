from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import AgentConfig, McpServerConfig
from ..tools.registry import Tool, ToolRegistry
from .client import McpStdioClient
from .types import McpTool


@dataclass
class _DiscoveryCacheEntry:
    tools: list[McpTool]
    expires_at: float


_DISCOVERY_CACHE: dict[tuple[str, str, tuple[str, ...]], _DiscoveryCacheEntry] = {}


def clear_mcp_discovery_cache() -> None:
    _DISCOVERY_CACHE.clear()


def _cache_key(server_name: str, srv: McpServerConfig) -> tuple[str, str, tuple[str, ...]]:
    return (
        str(server_name),
        str(getattr(srv, "command", "") or ""),
        tuple(str(x) for x in (getattr(srv, "args", []) or [])),
    )


def register_mcp_tools(registry: ToolRegistry, config: AgentConfig, *, repo_path: Path | None = None) -> list[str]:
    """Register allowed read-only MCP tools into the local ToolRegistry.

    Phase 2+: opt-in, read-only only, explicit allowlist required. Errors are
    isolated per server so normal tools remain available.

    Strategies:
    - disabled: register nothing
    - eager: discover at build time, register only allowed read-only tools
    - lazy/manual/hybrid: register lazy stubs from allowlist at build time,
      validate readOnlyHint and connect on demand at call time
    """
    mcp = getattr(config, "mcp", None)
    if mcp is None or not bool(getattr(mcp, "enabled", False)):
        return []
    strategy = str(getattr(mcp, "loading_strategy", "lazy") or "lazy").strip().lower()
    if strategy == "disabled":
        return []

    max_servers = max(0, int(getattr(mcp, "max_active_servers", 3) or 0))
    max_tools = max(0, int(getattr(mcp, "max_active_tools", 8) or 0))

    registered: list[str] = []
    active_servers = 0
    for sname, srv in (getattr(mcp, "servers", {}) or {}).items():
        if max_servers and active_servers >= max_servers:
            break
        if max_tools and len(registered) >= max_tools:
            break
        try:
            names = _register_server_tools(
                registry,
                str(sname),
                srv,
                mcp,
                strategy=strategy,
                remaining_tools=None if not max_tools else max(0, max_tools - len(registered)),
            )
            if names:
                registered.extend(names)
                active_servers += 1
        except Exception:
            # Isolate MCP failures; core tools must still work.
            continue
    return registered


def _server_allowed_and_supported(server_name: str, srv: McpServerConfig) -> tuple[set[str] | None, str, list[str], float | None]:
    if not bool(getattr(srv, "enabled", True)):
        return None, "", [], None
    allowed = {str(x) for x in (getattr(srv, "allowed_tools", []) or []) if str(x)}
    if not allowed:
        # Phase 2 safety: explicit allowlist required.
        return None, "", [], None
    if str(getattr(srv, "transport", "stdio")).lower() != "stdio":
        # Phase 2+: stdio only.
        return None, "", [], None
    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    if not command:
        return None, "", [], None
    return allowed, command, args, None


def _discovery_ttl_seconds(mcp_cfg: Any) -> int:
    try:
        return max(0, int(getattr(mcp_cfg, "discovery_cache_ttl", 3600) or 0))
    except Exception:
        return 3600


def _discovery_cache_enabled(mcp_cfg: Any) -> bool:
    disc = getattr(mcp_cfg, "discovery", None)
    if disc is None:
        return True
    if not bool(getattr(disc, "enabled", True)):
        return False
    return bool(getattr(disc, "cache_enabled", True))


def _list_tools_cached(server_name: str, srv: McpServerConfig, mcp_cfg: Any, *, force_refresh: bool = False) -> list[McpTool]:
    key = _cache_key(server_name, srv)
    ttl = _discovery_ttl_seconds(mcp_cfg)
    use_cache = _discovery_cache_enabled(mcp_cfg) and ttl > 0
    now = time.monotonic()
    if use_cache and not force_refresh:
        entry = _DISCOVERY_CACHE.get(key)
        if entry and entry.expires_at > now:
            return list(entry.tools)

    timeout = min(30.0, max(1.0, float(getattr(mcp_cfg, "idle_timeout", 30) or 30)))
    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    client = McpStdioClient(command, args, timeout=timeout)
    try:
        tools = client.list_tools()
    finally:
        client.close()

    if use_cache:
        _DISCOVERY_CACHE[key] = _DiscoveryCacheEntry(tools=list(tools), expires_at=now + ttl)
    return tools


def _register_server_tools(
    registry: ToolRegistry,
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    *,
    strategy: str,
    remaining_tools: int | None,
) -> list[str]:
    allowed, command, args, _ = _server_allowed_and_supported(server_name, srv)
    if not allowed:
        return []

    timeout = min(30.0, max(1.0, float(getattr(mcp_cfg, "idle_timeout", 30) or 30)))

    if strategy == "eager":
        try:
            tools = _list_tools_cached(server_name, srv, mcp_cfg)
        except Exception:
            return []
        return _register_discovered_tools(registry, server_name, srv, mcp_cfg, allowed, tools, timeout=timeout, remaining_tools=remaining_tools)

    # lazy/manual/hybrid: register stubs from allowlist, no connect at build.
    return _register_lazy_stubs(registry, server_name, srv, mcp_cfg, allowed, timeout=timeout, remaining_tools=remaining_tools)


def _register_discovered_tools(
    registry: ToolRegistry,
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    allowed: set[str],
    tools: list[McpTool],
    *,
    timeout: float,
    remaining_tools: int | None,
) -> list[str]:
    out: list[str] = []
    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    for t in tools:
        if remaining_tools is not None and len(out) >= remaining_tools:
            break
        if t.name not in allowed:
            continue
        if t.read_only_hint is not True:
            continue
        reg_name = f"mcp.{server_name}.{t.name}"
        if registry.get(reg_name) is not None:
            continue
        schema = t.input_schema if isinstance(t.input_schema, dict) and t.input_schema else {"type": "object", "properties": {}}
        desc = _tool_description(server_name, t.name, t.description)
        registry.register(
            Tool.from_func(
                _make_call_func(command, args, t.name, timeout),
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


def _register_lazy_stubs(
    registry: ToolRegistry,
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    allowed: set[str],
    *,
    timeout: float,
    remaining_tools: int | None,
) -> list[str]:
    out: list[str] = []
    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    for tool_name in sorted(allowed):
        if remaining_tools is not None and len(out) >= remaining_tools:
            break
        reg_name = f"mcp.{server_name}.{tool_name}"
        if registry.get(reg_name) is not None:
            continue

        # Prefer cached discovered schema/description, but do not connect.
        cached = _get_cached_tool(server_name, srv, mcp_cfg, tool_name)
        desc = _tool_description(server_name, tool_name, cached.description if cached else "")
        if cached is None:
            desc = desc + " (lazy MCP stub; schema verified on first call)"
        schema = (
            cached.input_schema
            if cached and isinstance(cached.input_schema, dict) and cached.input_schema
            else {"type": "object", "properties": {}, "additionalProperties": True}
        )
        registry.register(
            Tool.from_func(
                _make_lazy_call_func(server_name, srv, mcp_cfg, command, args, tool_name, timeout),
                name=reg_name,
                description=desc,
                parameters=schema,
                risk="low",
                idempotent=True,
                priority_group="mcp",
                source_type="external-mcp",
                use_when=f"When the task needs read-only data from MCP server '{server_name}' tool '{tool_name}'.",
            )
        )
        out.append(reg_name)
    return out


def _get_cached_tool(server_name: str, srv: McpServerConfig, mcp_cfg: Any, tool_name: str) -> McpTool | None:
    if not _discovery_cache_enabled(mcp_cfg):
        return None
    key = _cache_key(server_name, srv)
    entry = _DISCOVERY_CACHE.get(key)
    if not entry or entry.expires_at <= time.monotonic():
        return None
    for t in entry.tools:
        if t.name == tool_name:
            return t
    return None


def _tool_description(server_name: str, tool_name: str, description: str) -> str:
    desc = (description or "").strip()
    if desc:
        return f"[MCP:{server_name}] {desc}"
    return f"[MCP:{server_name}] {tool_name}"


def _make_call_func(command: str, args: list[str], tool_name: str, timeout: float):
    def _call(**kwargs: Any) -> dict[str, Any]:
        with McpStdioClient(command, args, timeout=timeout) as cli:
            res = cli.call_tool(tool_name, kwargs, read_only_only=True)
        return _result_dict(tool_name, res)

    _call.__name__ = f"mcp_{tool_name}".replace(".", "_").replace("-", "_")
    return _call


def _make_lazy_call_func(
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    command: str,
    args: list[str],
    tool_name: str,
    timeout: float,
):
    def _call(**kwargs: Any) -> dict[str, Any]:
        # Lazy activation: discover/verify on demand, then call. readOnlyHint enforced.
        tools = _list_tools_cached(server_name, srv, mcp_cfg)
        target = next((t for t in tools if t.name == tool_name), None)
        if target is None:
            # Refresh once in case cache is stale or tool appeared later.
            tools = _list_tools_cached(server_name, srv, mcp_cfg, force_refresh=True)
            target = next((t for t in tools if t.name == tool_name), None)
        if target is None:
            raise RuntimeError(f"MCP tool '{tool_name}' not found on server '{server_name}'")
        if target.read_only_hint is not True:
            raise RuntimeError(f"MCP tool '{tool_name}' is not marked read-only; blocked")

        with McpStdioClient(command, args, timeout=timeout) as cli:
            res = cli.call_tool(tool_name, kwargs, read_only_only=True)
        return _result_dict(tool_name, res)

    _call.__name__ = f"mcp_{tool_name}".replace(".", "_").replace("-", "_")
    return _call


def _result_dict(tool_name: str, res: Any) -> dict[str, Any]:
    return {
        "status": "ok" if not getattr(res, "is_error", False) else "error",
        "tool": tool_name,
        "text": getattr(res, "text", ""),
        "content": getattr(res, "content", []),
        "is_error": bool(getattr(res, "is_error", False)),
    }
