from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .client import McpStdioClient
from .http import McpHttpClient


@dataclass
class _ManagedClient:
    client: McpStdioClient | McpHttpClient
    last_used: float = field(default_factory=time.monotonic)


class McpConnectionManager:
    """Process-local MCP connection manager with idle timeout."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._clients: dict[tuple[str, str, tuple[str, ...]], _ManagedClient] = {}

    def get_client(self, server_name: str, command: str, args: list[str], *, timeout: float, idle_timeout: float) -> McpStdioClient:
        key = (str(server_name), str(command), tuple(str(x) for x in args))
        now = time.monotonic()
        with self._lock:
            self.close_idle(idle_timeout, _now=now)
            entry = self._clients.get(key)
            if entry is not None and isinstance(entry.client, McpStdioClient):
                # If process died, drop it.
                proc = getattr(entry.client, "_proc", None)
                if proc is not None and proc.poll() is None:
                    entry.last_used = now
                    return entry.client
                try:
                    entry.client.close()
                except Exception:
                    pass
                self._clients.pop(key, None)
            client = McpStdioClient(command, list(args), timeout=timeout)
            client.start()
            self._clients[key] = _ManagedClient(client=client, last_used=now)
            return client

    def get_http_client(
        self, server_name: str, url: str, auth_key: list[str], *,
        token: Callable[[], str] | None, timeout: float, idle_timeout: float,
    ) -> McpHttpClient:
        key = (server_name, url, tuple(auth_key))
        now = time.monotonic()
        with self._lock:
            self.close_idle(idle_timeout, _now=now)
            entry = self._clients.get(key)
            if entry is not None and isinstance(entry.client, McpHttpClient):
                entry.last_used = now
                return entry.client
            client = McpHttpClient(url, timeout=timeout, token=token)
            self._clients[key] = _ManagedClient(client, now)
            return client

    def mark_used(self, server_name: str, command: str, args: list[str]) -> None:
        key = (str(server_name), str(command), tuple(str(x) for x in args))
        with self._lock:
            entry = self._clients.get(key)
            if entry is not None:
                entry.last_used = time.monotonic()

    def close_idle(self, idle_timeout: float, *, _now: float | None = None) -> int:
        now = _now if _now is not None else time.monotonic()
        if idle_timeout <= 0:
            return 0
        closed = 0
        with self._lock:
            stale = [key for key, entry in self._clients.items() if now - entry.last_used >= idle_timeout]
            entries = [self._clients.pop(key) for key in stale]
        for entry in entries:
            try:
                entry.client.close()
            except Exception:
                pass
            closed += 1
        return closed

    def close_all(self) -> None:
        with self._lock:
            entries = list(self._clients.values())
            self._clients.clear()
        for entry in entries:
            try:
                entry.client.close()
            except Exception:
                pass

    def has_tools_list_changed(self, server_name: str, command: str, args: list[str]) -> bool:
        key = (str(server_name), str(command), tuple(str(x) for x in args))
        with self._lock:
            entry = self._clients.get(key)
            if entry is None:
                return False
            return bool(getattr(entry.client, "tools_list_changed", False))

    def ack_tools_list_changed(self, server_name: str, command: str, args: list[str]) -> bool:
        key = (str(server_name), str(command), tuple(str(x) for x in args))
        with self._lock:
            entry = self._clients.get(key)
            if entry is None:
                return False
            fn = getattr(entry.client, "ack_tools_list_changed", None)
            if callable(fn):
                return bool(fn())
            return False
