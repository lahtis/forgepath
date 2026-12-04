"""Opt-in MCP clients for stdio and Streamable HTTP, with OAuth PKCE login.

Imports do not start a process, contact a server, or open a browser. Forgepath
uses configured, allowlisted read-only tools in enabled runs or explicitly
requested MCP context calls.
"""

from .client import McpClientError, McpStdioClient
from .http import McpHttpClient
from .oauth import login as login_oauth
from .types import McpTool, McpToolCallResult

__all__ = ["McpClientError", "McpHttpClient", "McpStdioClient", "McpTool", "McpToolCallResult", "login_oauth"]
