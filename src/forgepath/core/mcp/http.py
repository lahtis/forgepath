from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable
from http.client import HTTPException, HTTPResponse
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request

from forgepath._version import __version__

from ..utils import SafeHTTPError, safe_local_urlopen, safe_urlopen
from ..utils.safe_http_common import read_limited_response
from ..utils.safe_local_http import LOOPBACK_HOSTS
from .client import McpClientError, McpToolClient

_PROTOCOL = "2025-11-25"
_SUPPORTED = {_PROTOCOL, "2025-06-18", "2025-03-26"}
_MAX_RESPONSE_BYTES = 1024 * 1024
_ACCESS_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")


class _McpHttpRequestError(McpClientError):
    """Failure from the MCP endpoint itself, rather than its token supplier."""


class McpHttpClient(McpToolClient):
    """MCP Streamable HTTP client for bounded request/response exchanges."""

    def __init__(
        self, url: str, *, timeout: float = 30.0, token: Callable[[], str] | None = None,
    ) -> None:
        self.url = url
        try:
            self._endpoint = urlsplit(url)
            self._port = self._endpoint.port
        except ValueError as exc:
            raise McpClientError("Invalid MCP HTTP endpoint") from exc
        self.timeout = timeout
        self.token = token
        self._lock = threading.RLock()
        self._next_id = 1
        self._session = ""
        self._version = ""
        self._server_info: dict[str, Any] | None = None
        self._tools_list_changed = False

    @property
    def tools_list_changed(self) -> bool:
        return self._tools_list_changed

    def ack_tools_list_changed(self) -> bool:
        with self._lock:
            changed, self._tools_list_changed = self._tools_list_changed, False
            return changed

    def initialize(self) -> dict[str, Any]:
        with self._lock:
            if self._server_info is not None:
                return self._server_info
            try:
                response = self.request("initialize", {
                    "protocolVersion": _PROTOCOL,
                    "capabilities": {},
                    "clientInfo": {"name": "forgepath", "version": __version__},
                })
                version = response.get("protocolVersion") if isinstance(response, dict) else None
                if not isinstance(version, str) or version not in _SUPPORTED:
                    raise McpClientError("Unsupported MCP HTTP protocol version")
                self._version = version
                self._exchange("POST", {"jsonrpc": "2.0", "method": "notifications/initialized"})
            except McpClientError:
                self._reset()
                raise
            self._server_info = response
            return response

    def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        with self._lock:
            message = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params or {}}
            self._next_id += 1
            try:
                return self._exchange("POST", message)
            except _McpHttpRequestError as exc:
                if exc.status_code != 404 or not self._session:
                    raise
                self._reset()
                if method != "tools/list":
                    raise McpClientError(
                        "MCP HTTP session expired. Retry the tool explicitly.", status_code=404,
                    ) from exc
                self.initialize()
                return self._exchange("POST", message)

    def close(self) -> None:
        with self._lock:
            try:
                if self._session:
                    self._exchange("DELETE")
            except McpClientError:
                pass
            finally:
                self._reset()

    def _reset(self) -> None:
        self._session = self._version = ""
        self._server_info = None
        self._tool_cache = {}
        self._tools_list_changed = True

    def _exchange(self, verb: str, message: dict[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/json, text/event-stream"}
        if self.token is not None:
            try:
                token = self.token()
            except (OSError, SafeHTTPError) as exc:
                raise McpClientError("Could not obtain an MCP bearer token") from exc
            if not isinstance(token, str) or not _ACCESS_TOKEN.fullmatch(token):
                raise McpClientError("Missing or invalid MCP bearer token")
            headers["Authorization"] = f"Bearer {token}"
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        if self._version:
            headers["MCP-Protocol-Version"] = self._version
        data = None
        try:
            if message is not None:
                headers["Content-Type"] = "application/json"
                data = json.dumps(message).encode()
            request = Request(self.url, data=data, headers=headers, method=verb)
        except (TypeError, ValueError, RecursionError) as exc:
            raise McpClientError("Invalid MCP HTTP request") from exc
        timeout = min(self.timeout, 2.0) if verb == "DELETE" else self.timeout
        req_id = message.get("id") if message is not None else None
        try:
            with self._open_request(request, timeout) as response:
                if req_id is None:
                    return None
                session = response.headers.get("Mcp-Session-Id", "")
                if message and message.get("method") == "initialize" and session:
                    if not re.fullmatch(r"[!-~]{1,1024}", session):
                        raise McpClientError("Invalid MCP HTTP session ID")
                    self._session = session
                media_type = response.headers.get_content_type()
                if media_type == "application/json":
                    item = self._decode(read_limited_response(response, _MAX_RESPONSE_BYTES))
                elif media_type == "text/event-stream":
                    item = self._read_events(response, req_id)
                else:
                    raise McpClientError("Unexpected MCP HTTP response content type")
        except SafeHTTPError as exc:
            raise _McpHttpRequestError(f"MCP HTTP request failed: {exc}", status_code=exc.status_code) from exc
        except TimeoutError as exc:
            raise McpClientError("MCP HTTP response timed out") from exc
        except (OSError, HTTPException) as exc:
            raise McpClientError("Could not read the MCP HTTP response") from exc
        if item.get("jsonrpc") != "2.0" or type(item.get("id")) is not int or item["id"] != req_id:
            raise McpClientError("Mismatched MCP HTTP response ID")
        if "error" in item or "result" not in item:
            raise McpClientError(f"MCP HTTP request failed: {message['method']}")
        return item["result"]

    def _open_request(self, request: Request, timeout: float) -> HTTPResponse:
        if self._endpoint.hostname in LOOPBACK_HOSTS:
            port = self._port or (443 if self._endpoint.scheme == "https" else 80)
            return safe_local_urlopen(
                request, timeout=timeout, allowed_hosts=LOOPBACK_HOSTS, allowed_ports={port}, direct=True,
            )
        return safe_urlopen(request, timeout=timeout, follow_redirects=False)

    @staticmethod
    def _decode(payload: bytes) -> dict[str, Any]:
        try:
            item = json.loads(payload)
        except (ValueError, RecursionError) as exc:
            raise McpClientError("Invalid MCP HTTP JSON message") from exc
        if not isinstance(item, dict):
            raise McpClientError("Invalid MCP HTTP JSON message")
        return item

    def _read_events(self, response: HTTPResponse, req_id: int) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        remaining = _MAX_RESPONSE_BYTES
        data: list[bytes] = []
        while remaining and time.monotonic() < deadline:
            line = response.readline(remaining + 1)
            if not line or len(line) > remaining:
                break
            remaining -= len(line)
            line = line.rstrip(b"\r\n")
            if line.startswith(b"data:"):
                data.append(line[5:].removeprefix(b" "))
            elif not line and data:
                payload = b"\n".join(data)
                data.clear()
                if not payload:
                    continue
                item = self._decode(payload)
                if item.get("method") == "notifications/tools/list_changed":
                    self._tools_list_changed = True
                    self._tool_cache = {}
                if item.get("id") == req_id and "method" not in item:
                    return item
        raise McpClientError("MCP event stream ended or exceeded its limits before the response")
