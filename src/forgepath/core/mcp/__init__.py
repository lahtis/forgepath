"""Optional MCP integration (phase 2 skeleton).

This package provides minimal interfaces and a stdio client for listing tools
from configured MCP servers. Runtime integration is opt-in and restricted.
"""

from .client import McpClientError, McpStdioClient
from .types import McpTool, McpToolCallResult

__all__ = ["McpClientError", "McpStdioClient", "McpTool", "McpToolCallResult"]
