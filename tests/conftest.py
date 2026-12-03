import socket
import subprocess
import urllib.request
import webbrowser
from pathlib import Path

import pytest


@pytest.fixture
def mocked_mcp_io(monkeypatch):
    resolve = socket.getaddrinfo

    def resolve_loopback(host, *args, **kwargs):
        if host not in {"localhost", "127.0.0.1", "::1"}:
            pytest.fail("MCP tests must mock external DNS resolution")
        return resolve(host, *args, **kwargs)

    def block_http(*args, **kwargs):
        pytest.fail("MCP tests must mock HTTP requests")

    def block_browser(*args, **kwargs):
        pytest.fail("MCP tests must not open a browser")

    monkeypatch.setattr(socket, "getaddrinfo", resolve_loopback)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", block_http)
    monkeypatch.setattr(webbrowser, "open", block_browser)


@pytest.fixture
def temp_git_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=tmp_path, check=True)
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True, text=True)
    return tmp_path
