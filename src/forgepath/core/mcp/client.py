from __future__ import annotations

import json
import os
import subprocess
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .types import McpTool, McpToolCallResult


class McpClientError(RuntimeError):
    """Public failure type for MCP operations across transports and OAuth."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class _Pending:
    event: threading.Event
    response: dict[str, Any] | None = None
    error: Exception | None = None


class McpToolClient(ABC):
    """Shared MCP tool discovery and read-only calls."""

    _tool_cache: dict[str, McpTool]

    @abstractmethod
    def initialize(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        ...

    def list_tools(self) -> list[McpTool]:
        self.initialize()
        tools: list[McpTool] = []
        cursor: str | None = None
        previous_cursors: set[str] = set()
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            resp = self.request("tools/list", params)
            page = resp.get("tools") if isinstance(resp, dict) else None
            if not isinstance(page, list):
                raise McpClientError("Invalid MCP tools/list response")
            for item in page:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", "") or "")
                if not name:
                    continue
                tools.append(
                    McpTool(
                        name=name,
                        description=str(item.get("description", "") or ""),
                        input_schema=item.get("inputSchema") if isinstance(item.get("inputSchema"), dict) else {},
                        annotations=item.get("annotations") if isinstance(item.get("annotations"), dict) else {},
                    )
                )
            cursor = resp.get("nextCursor")
            if not cursor:
                break
            if not isinstance(cursor, str) or cursor in previous_cursors or len(previous_cursors) >= 31:
                raise McpClientError("Invalid or excessive MCP tool pagination")
            previous_cursors.add(cursor)
        self._tool_cache = {tool.name: tool for tool in tools}
        return tools

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None, *, read_only_only: bool = True) -> McpToolCallResult:
        self.initialize()
        if read_only_only:
            # enforce read-only hint when present; if unknown, block in this phase
            tool = self._find_tool(name)
            if tool is None:
                # try refreshing once
                tool = self._find_tool(name, refresh=True)
            if tool is None:
                raise McpClientError(f"MCP tool not found: {name}")
            if tool.read_only_hint is not True:
                raise McpClientError(f"MCP tool '{name}' is not marked read-only; blocked in phase 2")
        resp = self.request("tools/call", {"name": name, "arguments": dict(arguments or {})})
        if not isinstance(resp, dict):
            return McpToolCallResult(raw={"result": resp})
        content = resp.get("content")
        if not isinstance(content, list):
            content = []
        return McpToolCallResult(content=[c for c in content if isinstance(c, dict)], is_error=bool(resp.get("isError", False)), raw=resp)

    def _find_tool(self, name: str, refresh: bool = False) -> McpTool | None:
        if refresh or not hasattr(self, "_tool_cache"):
            self._tool_cache = {t.name: t for t in self.list_tools()}
        return self._tool_cache.get(name)


class McpStdioClient(McpToolClient):
    """Minimal MCP stdio client (newline-delimited JSON-RPC 2.0).

    Phase 2 scope: initialize, tools/list, tools/call (read-only only when enforced).
    """

    def __init__(
        self,
        command: str,
        args: list[str] | None = None,
        *,
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.command = command
        self.args = list(args or [])
        self.env = env
        self.cwd = cwd
        self.timeout = float(timeout)
        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._lock = threading.Lock()
        self._pending: dict[int, _Pending] = {}
        self._next_id = 1
        self._initialized = False
        self._server_info: dict[str, Any] = {}
        self._tools_list_changed = False

    def start(self) -> None:
        if self._proc is not None:
            return
        cmd = [self.command, *self.args]
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=self.cwd,
                env=self.env if self.env is not None else os.environ.copy(),
            )
        except Exception as e:
            raise McpClientError(f"Failed to start MCP server {cmd!r}: {e}") from e
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        with self._lock:
            for p in self._pending.values():
                p.error = McpClientError("MCP client closed")
                p.event.set()
            self._pending.clear()

    def __enter__(self) -> McpStdioClient:
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @property
    def tools_list_changed(self) -> bool:
        with self._lock:
            return bool(self._tools_list_changed)

    def ack_tools_list_changed(self) -> bool:
        with self._lock:
            changed = bool(self._tools_list_changed)
            self._tools_list_changed = False
            return changed

    def initialize(self) -> dict[str, Any]:
        self.start()
        if self._initialized:
            return self._server_info
        resp = self.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "forgepath", "version": "0.0.0"},
            },
        )
        self._server_info = resp if isinstance(resp, dict) else {}
        # send initialized notification (best-effort)
        try:
            self.notify("notifications/initialized", {})
        except Exception:
            pass
        self._initialized = True
        return self._server_info

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self.start()
        with self._lock:
            req_id = self._next_id
            self._next_id += 1
            pending = _Pending(event=threading.Event())
            self._pending[req_id] = pending
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
            if not pending.event.wait(timeout=self.timeout):
                raise McpClientError(f"MCP request timed out: {method}")
            if pending.error is not None:
                raise pending.error
            resp = pending.response or {}
            if "error" in resp:
                err = resp.get("error")
                raise McpClientError(f"MCP error {method}: {err}")
            return resp.get("result")
        finally:
            with self._lock:
                self._pending.pop(req_id, None)

    def _send(self, msg: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise McpClientError("MCP process is not running")
        try:
            line = json.dumps(msg, separators=(",", ":"), ensure_ascii=False)
        except (TypeError, ValueError, RecursionError) as exc:
            raise McpClientError("Invalid MCP stdio request") from exc
        try:
            with self._lock:
                proc.stdin.write(line + "\n")
                proc.stdin.flush()
        except Exception as e:
            raise McpClientError(f"Failed to send MCP message: {e}") from e

    def _read_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            if not isinstance(msg, dict):
                continue
            msg_id = msg.get("id")
            if msg_id is None:
                method = str(msg.get("method", "") or "")
                if method == "notifications/tools/list_changed":
                    with self._lock:
                        self._tools_list_changed = True
                continue
            if type(msg_id) is not int:
                continue
            with self._lock:
                pending = self._pending.get(msg_id)
            if pending is None:
                continue
            pending.response = msg
            pending.event.set()
