from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import AgentConfig, McpServerConfig
from ..tools.registry import Tool, ToolRegistry
from .client import McpStdioClient
from .manager import McpConnectionManager
from .types import McpTool


@dataclass
class _DiscoveryCacheEntry:
    tools: list[McpTool]
    expires_at: float
    fingerprint: str


_DISCOVERY_CACHE: dict[tuple[str, str, tuple[str, ...], str], _DiscoveryCacheEntry] = {}
_DEFAULT_MANAGER = McpConnectionManager()


def clear_mcp_discovery_cache() -> None:
    _DISCOVERY_CACHE.clear()
    _DEFAULT_MANAGER.close_all()


def clear_mcp_runtime_state() -> None:
    clear_mcp_discovery_cache()


def get_default_mcp_connection_manager() -> McpConnectionManager:
    return _DEFAULT_MANAGER


def _cache_key(server_name: str, srv: McpServerConfig, fingerprint: str) -> tuple[str, str, tuple[str, ...], str]:
    return (
        str(server_name),
        str(getattr(srv, "command", "") or ""),
        tuple(str(x) for x in (getattr(srv, "args", []) or [])),
        str(fingerprint),
    )


def _server_fingerprint(srv: McpServerConfig) -> str:
    # Include permission/config scope so cache invalidates on allowlist/transport changes.
    payload = {
        "transport": str(getattr(srv, "transport", "") or ""),
        "command": str(getattr(srv, "command", "") or ""),
        "args": [str(x) for x in (getattr(srv, "args", []) or [])],
        "allowed_tools": sorted({str(x) for x in (getattr(srv, "allowed_tools", []) or []) if str(x)}),
        "enabled": bool(getattr(srv, "enabled", True)),
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)


def register_mcp_tools(
    registry: ToolRegistry,
    config: AgentConfig,
    *,
    repo_path: Path | None = None,
    manager: McpConnectionManager | None = None,
) -> list[str]:
    """Register allowed read-only MCP tools into the local ToolRegistry.

    Strategies:
    - disabled: register nothing
    - eager: discover at build time, register only allowed read-only tools
    - lazy/manual: register lazy stubs from allowlist at build time; verify on call
    - hybrid: eager for autoload servers, lazy stubs for others
    """
    mcp = getattr(config, "mcp", None)
    if mcp is None or not bool(getattr(mcp, "enabled", False)):
        return []
    strategy = str(getattr(mcp, "loading_strategy", "lazy") or "lazy").strip().lower()
    if strategy == "disabled":
        return []

    mgr = manager or _DEFAULT_MANAGER
    mgr.close_idle(float(getattr(mcp, "idle_timeout", 300) or 0))

    max_servers = max(0, int(getattr(mcp, "max_active_servers", 3) or 0))
    max_tools = max(0, int(getattr(mcp, "max_active_tools", 8) or 0))
    max_schema_tokens = max(0, int(getattr(mcp, "max_tool_schema_tokens", 2400) or 0))

    registered: list[str] = []
    active_servers = 0
    schema_tokens_used = 0
    for sname, srv in (getattr(mcp, "servers", {}) or {}).items():
        if max_servers and active_servers >= max_servers:
            break
        if max_tools and len(registered) >= max_tools:
            break
        try:
            names, used_tokens = _register_server_tools(
                registry,
                str(sname),
                srv,
                mcp,
                strategy=strategy,
                remaining_tools=None if not max_tools else max(0, max_tools - len(registered)),
                remaining_schema_tokens=None if not max_schema_tokens else max(0, max_schema_tokens - schema_tokens_used),
                repo_path=repo_path,
                manager=mgr,
            )
            if names:
                registered.extend(names)
                active_servers += 1
                schema_tokens_used += used_tokens
        except Exception:
            # Isolate MCP failures; core tools must still work.
            continue
    return registered


def _server_allowed_and_supported(srv: McpServerConfig) -> tuple[set[str] | None, str, list[str]]:
    if not bool(getattr(srv, "enabled", True)):
        return None, "", []
    allowed = {str(x) for x in (getattr(srv, "allowed_tools", []) or []) if str(x)}
    if not allowed:
        return None, "", []
    if str(getattr(srv, "transport", "stdio")).lower() != "stdio":
        return None, "", []
    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    if not command:
        return None, "", []
    return allowed, command, args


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


def _discovery_cache_path(repo_path: Path | None) -> Path | None:
    if repo_path is None:
        return None
    try:
        return repo_path.resolve() / ".forgepath" / "mcp_discovery_cache.json"
    except Exception:
        return None


def _load_persistent_cache(repo_path: Path | None) -> dict[str, Any]:
    p = _discovery_cache_path(repo_path)
    if p is None or not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_persistent_cache(repo_path: Path | None, data: dict[str, Any]) -> None:
    p = _discovery_cache_path(repo_path)
    if p is None:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except Exception:
        return


def _persistent_key(server_name: str, srv: McpServerConfig) -> str:
    return f"{server_name}|{_server_fingerprint(srv)}"


def _tool_from_dict(d: Any) -> McpTool | None:
    if not isinstance(d, dict):
        return None
    name = str(d.get("name", "") or "")
    if not name:
        return None
    return McpTool(
        name=name,
        description=str(d.get("description", "") or ""),
        input_schema=d.get("inputSchema") if isinstance(d.get("inputSchema"), dict) else {},
        annotations=d.get("annotations") if isinstance(d.get("annotations"), dict) else {},
    )


def _tool_to_dict(t: McpTool) -> dict[str, Any]:
    return {
        "name": t.name,
        "description": t.description,
        "inputSchema": t.input_schema,
        "annotations": t.annotations,
    }


def _get_cached_tools(server_name: str, srv: McpServerConfig, mcp_cfg: Any, repo_path: Path | None) -> list[McpTool] | None:
    if not _discovery_cache_enabled(mcp_cfg):
        return None
    ttl = _discovery_ttl_seconds(mcp_cfg)
    if ttl <= 0:
        return None
    fp = _server_fingerprint(srv)
    key = _cache_key(server_name, srv, fp)
    now = time.monotonic()
    entry = _DISCOVERY_CACHE.get(key)
    if entry and entry.expires_at > now and entry.fingerprint == fp:
        return list(entry.tools)
    # persistent cache fallback
    pdata = _load_persistent_cache(repo_path)
    raw = pdata.get(_persistent_key(server_name, srv))
    if isinstance(raw, dict):
        expires_at = float(raw.get("expires_at", 0) or 0)
        if expires_at > time.time():
            tools = [t for t in (_tool_from_dict(x) for x in (raw.get("tools") or [])) if t is not None]
            _DISCOVERY_CACHE[key] = _DiscoveryCacheEntry(tools=list(tools), expires_at=now + max(0.0, expires_at - time.time()), fingerprint=fp)
            return tools
    return None


def _store_cached_tools(server_name: str, srv: McpServerConfig, mcp_cfg: Any, repo_path: Path | None, tools: list[McpTool]) -> None:
    if not _discovery_cache_enabled(mcp_cfg):
        return
    ttl = _discovery_ttl_seconds(mcp_cfg)
    if ttl <= 0:
        return
    fp = _server_fingerprint(srv)
    key = _cache_key(server_name, srv, fp)
    now_mono = time.monotonic()
    _DISCOVERY_CACHE[key] = _DiscoveryCacheEntry(tools=list(tools), expires_at=now_mono + ttl, fingerprint=fp)
    pdata = _load_persistent_cache(repo_path)
    pdata[_persistent_key(server_name, srv)] = {
        "expires_at": time.time() + ttl,
        "tools": [_tool_to_dict(t) for t in tools],
    }
    _save_persistent_cache(repo_path, pdata)


def _invalidate_cached_tools(server_name: str, srv: McpServerConfig, repo_path: Path | None) -> None:
    fp = _server_fingerprint(srv)
    key = _cache_key(server_name, srv, fp)
    _DISCOVERY_CACHE.pop(key, None)
    pdata = _load_persistent_cache(repo_path)
    pk = _persistent_key(server_name, srv)
    if pk in pdata:
        pdata.pop(pk, None)
        _save_persistent_cache(repo_path, pdata)


def _estimate_schema_tokens(schema: dict[str, Any] | None) -> int:
    try:
        txt = json.dumps(schema or {}, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        txt = str(schema or {})
    # rough estimate: ~4 chars/token
    return max(1, (len(txt) + 3) // 4)


def _list_tools(server_name: str, srv: McpServerConfig, mcp_cfg: Any, repo_path: Path | None, manager: McpConnectionManager, *, force_refresh: bool = False) -> list[McpTool]:
    if not force_refresh:
        cached = _get_cached_tools(server_name, srv, mcp_cfg, repo_path)
        if cached is not None:
            # If active connection reports list_changed, invalidate and refresh.
            command = str(getattr(srv, "command", "") or "").strip()
            args = [str(x) for x in (getattr(srv, "args", []) or [])]
            if manager.has_tools_list_changed(server_name, command, args):
                manager.ack_tools_list_changed(server_name, command, args)
                _invalidate_cached_tools(server_name, srv, repo_path)
            else:
                return cached

    command = str(getattr(srv, "command", "") or "").strip()
    args = [str(x) for x in (getattr(srv, "args", []) or [])]
    timeout = min(30.0, max(1.0, float(getattr(mcp_cfg, "idle_timeout", 30) or 30)))
    idle_timeout = float(getattr(mcp_cfg, "idle_timeout", 300) or 0)
    client = manager.get_client(server_name, command, args, timeout=timeout, idle_timeout=idle_timeout)
    tools = client.list_tools()
    manager.mark_used(server_name, command, args)
    if client.ack_tools_list_changed():
        # We just refreshed after change; cache new list below.
        pass
    _store_cached_tools(server_name, srv, mcp_cfg, repo_path, list(tools))
    return tools


def _register_server_tools(
    registry: ToolRegistry,
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    *,
    strategy: str,
    remaining_tools: int | None,
    remaining_schema_tokens: int | None,
    repo_path: Path | None,
    manager: McpConnectionManager,
) -> tuple[list[str], int]:
    allowed, command, args = _server_allowed_and_supported(srv)
    if not allowed:
        return [], 0

    mode = strategy
    if strategy == "hybrid":
        mode = "eager" if bool(getattr(srv, "autoload", False)) else "lazy"
    elif strategy == "manual":
        mode = "lazy"  # no automatic build-time discovery; stubs only

    timeout = min(30.0, max(1.0, float(getattr(mcp_cfg, "idle_timeout", 30) or 30)))
    if mode == "eager":
        try:
            tools = _list_tools(server_name, srv, mcp_cfg, repo_path, manager)
        except Exception:
            return [], 0
        return _register_discovered_tools(registry, server_name, srv, allowed, tools, command=command, args=args, timeout=timeout, remaining_tools=remaining_tools, remaining_schema_tokens=remaining_schema_tokens, mcp_cfg=mcp_cfg, repo_path=repo_path, manager=manager)

    return _register_lazy_stubs(registry, server_name, srv, mcp_cfg, allowed, command=command, args=args, timeout=timeout, remaining_tools=remaining_tools, remaining_schema_tokens=remaining_schema_tokens, repo_path=repo_path, manager=manager)


def _register_discovered_tools(
    registry: ToolRegistry,
    server_name: str,
    srv: McpServerConfig,
    allowed: set[str],
    tools: list[McpTool],
    *,
    command: str,
    args: list[str],
    timeout: float,
    remaining_tools: int | None,
    remaining_schema_tokens: int | None,
    mcp_cfg: Any,
    repo_path: Path | None,
    manager: McpConnectionManager,
) -> tuple[list[str], int]:
    out: list[str] = []
    used_tokens = 0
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
        est = _estimate_schema_tokens(schema)
        if remaining_schema_tokens is not None and (used_tokens + est) > remaining_schema_tokens:
            continue
        desc = _tool_description(server_name, t.name, t.description)
        registry.register(
            Tool.from_func(
                _make_lazy_call_func(server_name, srv, mcp_cfg, command, args, t.name, timeout, repo_path=repo_path, manager=manager),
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
        used_tokens += est
    return out, used_tokens


def _register_lazy_stubs(
    registry: ToolRegistry,
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    allowed: set[str],
    *,
    command: str,
    args: list[str],
    timeout: float,
    remaining_tools: int | None,
    remaining_schema_tokens: int | None,
    repo_path: Path | None,
    manager: McpConnectionManager,
) -> tuple[list[str], int]:
    out: list[str] = []
    used_tokens = 0
    for tool_name in sorted(allowed):
        if remaining_tools is not None and len(out) >= remaining_tools:
            break
        reg_name = f"mcp.{server_name}.{tool_name}"
        if registry.get(reg_name) is not None:
            continue
        cached = _get_cached_tool(server_name, srv, mcp_cfg, repo_path, tool_name)
        desc = _tool_description(server_name, tool_name, cached.description if cached else "")
        if cached is None:
            desc = desc + " (lazy MCP stub; schema verified on first call)"
        schema = (
            cached.input_schema
            if cached and isinstance(cached.input_schema, dict) and cached.input_schema
            else {"type": "object", "properties": {}, "additionalProperties": True}
        )
        est = _estimate_schema_tokens(schema)
        if remaining_schema_tokens is not None and (used_tokens + est) > remaining_schema_tokens:
            continue
        registry.register(
            Tool.from_func(
                _make_lazy_call_func(server_name, srv, mcp_cfg, command, args, tool_name, timeout, repo_path=repo_path, manager=manager),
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
        used_tokens += est
    return out, used_tokens


def _get_cached_tool(server_name: str, srv: McpServerConfig, mcp_cfg: Any, repo_path: Path | None, tool_name: str) -> McpTool | None:
    tools = _get_cached_tools(server_name, srv, mcp_cfg, repo_path)
    if not tools:
        return None
    for t in tools:
        if t.name == tool_name:
            return t
    return None


def _tool_description(server_name: str, tool_name: str, description: str) -> str:
    desc = (description or "").strip()
    if desc:
        return f"[MCP:{server_name}] {desc}"
    return f"[MCP:{server_name}] {tool_name}"


def _make_lazy_call_func(
    server_name: str,
    srv: McpServerConfig,
    mcp_cfg: Any,
    command: str,
    args: list[str],
    tool_name: str,
    timeout: float,
    *,
    repo_path: Path | None,
    manager: McpConnectionManager,
):
    def _call(**kwargs: Any) -> dict[str, Any]:
        tools = _list_tools(server_name, srv, mcp_cfg, repo_path, manager)
        target = next((t for t in tools if t.name == tool_name), None)
        if target is None:
            tools = _list_tools(server_name, srv, mcp_cfg, repo_path, manager, force_refresh=True)
            target = next((t for t in tools if t.name == tool_name), None)
        if target is None:
            raise RuntimeError(f"MCP tool '{tool_name}' not found on server '{server_name}'")
        if target.read_only_hint is not True:
            raise RuntimeError(f"MCP tool '{tool_name}' is not marked read-only; blocked")

        idle_timeout = float(getattr(mcp_cfg, "idle_timeout", 300) or 0)
        client = manager.get_client(server_name, command, args, timeout=timeout, idle_timeout=idle_timeout)
        res = client.call_tool(tool_name, kwargs, read_only_only=True)
        manager.mark_used(server_name, command, args)
        if client.ack_tools_list_changed():
            _invalidate_cached_tools(server_name, srv, repo_path)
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
