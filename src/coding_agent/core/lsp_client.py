from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class LspServerConfig:
    command: list[str]
    root_uri: str
    language_id: str = "python"


def _read_message(stdout) -> dict | None:
    headers = {}
    while True:
        line = stdout.readline()
        if not line:
            return None
        line = line.decode("utf-8", errors="replace") if isinstance(line, (bytes, bytearray)) else line
        if line in ("\r\n", "\n", ""):
            break
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0") or 0)
    if length <= 0:
        return None
    body = stdout.read(length)
    if not body:
        return None
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8", errors="replace")
    try:
        return json.loads(body)
    except Exception:
        return None


def _write_message(stdin, payload: dict) -> None:
    body = json.dumps(payload)
    msg = f"Content-Length: {len(body.encode('utf-8'))}\r\n\r\n{body}"
    data = msg.encode("utf-8")
    stdin.write(data)
    stdin.flush()


class SimpleLspClient:
    """Minimal synchronous LSP stdio client for basic requests (optional integration)."""

    def __init__(self, cfg: LspServerConfig, timeout: float = 15.0):
        self.cfg = cfg
        self.timeout = timeout
        self.proc: subprocess.Popen | None = None
        self._id = 0
        self._lock = threading.Lock()
        self._opened: set[str] = set()
        self.diagnostics: dict[str, list[dict[str, Any]]] = {}
        self.notifications: list[dict[str, Any]] = []

    def start(self):
        if self.proc:
            return
        self.proc = subprocess.Popen(
            self.cfg.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=None,
        )
        capabilities = {
            "textDocument": {
                "definition": {"dynamicRegistration": False},
                "references": {"dynamicRegistration": False},
                "hover": {"dynamicRegistration": False, "contentFormat": ["plaintext", "markdown"]},
                "synchronization": {"didOpen": True, "didClose": True, "didSave": True},
                "publishDiagnostics": {"relatedInformation": True},
                "codeAction": {"dynamicRegistration": False},
                "rename": {"dynamicRegistration": False},
            },
            "workspace": {
                "workspaceFolders": True,
                "applyEdit": True,
                "workspaceEdit": {"documentChanges": True},
            },
        }
        self.request(
            "initialize",
            {
                "processId": os.getpid(),
                "rootUri": self.cfg.root_uri,
                "capabilities": capabilities,
                "workspaceFolders": [{"uri": self.cfg.root_uri, "name": Path(self.cfg.root_uri.replace("file://", "")).name or "workspace"}],
            },
        )
        self.notify("initialized", {})

    def stop(self):
        if not self.proc:
            return
        try:
            self.request("shutdown", None)
        except Exception:
            pass
        try:
            self.notify("exit", None)
        except Exception:
            pass
        try:
            self.proc.terminate()
        except Exception:
            pass
        self.proc = None

    def notify(self, method: str, params: Any):
        if not self.proc or not self.proc.stdin:
            raise RuntimeError("LSP process not running")
        _write_message(self.proc.stdin, {"jsonrpc": "2.0", "method": method, "params": params})

    def _handle_incoming(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "textDocument/publishDiagnostics":
            uri = params.get("uri")
            diags = params.get("diagnostics") or []
            if isinstance(uri, str):
                self.diagnostics[uri] = diags if isinstance(diags, list) else []
        if method:
            self.notifications.append({"method": method, "params": params})
            if len(self.notifications) > 200:
                self.notifications[:] = self.notifications[-200:]

    def request(self, method: str, params: Any) -> Any:
        if not self.proc or not self.proc.stdin or not self.proc.stdout:
            raise RuntimeError("LSP process not running")
        with self._lock:
            self._id += 1
            req_id = self._id
            _write_message(self.proc.stdin, {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            # simplistic synchronous read loop; captures notifications (e.g. diagnostics) while waiting
            for _ in range(600):
                msg = _read_message(self.proc.stdout)
                if msg is None:
                    break
                if msg.get("id") == req_id:
                    if "error" in msg:
                        raise RuntimeError(f"LSP error: {msg['error']}")
                    return msg.get("result")
                # handle server->client notifications/requests (best-effort, no responses to server requests here)
                if "id" not in msg and msg.get("method"):
                    self._handle_incoming(msg)
                elif "id" in msg and "method" in msg:
                    # server request; minimal client cannot fulfill most requests, ignore
                    pass
            raise RuntimeError(f"No response for LSP method {method}")

    def open_document(self, path: Path, language_id: str | None = None) -> str:
        p = path.resolve()
        uri = p.as_uri()
        if uri in self._opened:
            return uri
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            text = p.read_text(encoding="utf-8", errors="replace")
        lang = language_id or self.cfg.language_id or "plaintext"
        self.notify(
            "textDocument/didOpen",
            {"textDocument": {"uri": uri, "languageId": lang, "version": 1, "text": text}},
        )
        self._opened.add(uri)
        return uri

    @staticmethod
    def _pos(line: int, column: int) -> dict[str, int]:
        # accepts 1-based line or 0-based; column treated as 0-based
        l = max(0, int(line) - 1) if int(line) > 0 else 0
        c = max(0, int(column))
        return {"line": l, "character": c}

    def definition(self, path: Path, line: int, column: int) -> Any:
        uri = self.open_document(path)
        return self.request("textDocument/definition", {"textDocument": {"uri": uri}, "position": self._pos(line, column)})

    def references(self, path: Path, line: int, column: int, include_declaration: bool = True) -> Any:
        uri = self.open_document(path)
        return self.request(
            "textDocument/references",
            {"textDocument": {"uri": uri}, "position": self._pos(line, column), "context": {"includeDeclaration": include_declaration}},
        )

    def hover(self, path: Path, line: int, column: int) -> Any:
        uri = self.open_document(path)
        return self.request("textDocument/hover", {"textDocument": {"uri": uri}, "position": self._pos(line, column)})

    def workspace_symbol(self, query: str) -> Any:
        return self.request("workspace/symbol", {"query": query})

    def diagnostics_for(self, path: Path) -> list[dict[str, Any]]:
        uri = self.open_document(path)
        # try to prompt server; diagnostics may arrive asynchronously but we capture seen notifications
        try:
            self.request("textDocument/documentSymbol", {"textDocument": {"uri": uri}})
        except Exception:
            pass
        return list(self.diagnostics.get(uri, []))

    def code_actions(self, path: Path, line: int, column: int, diagnostics: list[dict[str, Any]] | None = None) -> Any:
        uri = self.open_document(path)
        rng = {"start": self._pos(line, column), "end": self._pos(line, column)}
        ctx = {"diagnostics": diagnostics or []}
        return self.request("textDocument/codeAction", {"textDocument": {"uri": uri}, "range": rng, "context": ctx})

    def rename(self, path: Path, line: int, column: int, new_name: str) -> Any:
        uri = self.open_document(path)
        return self.request("textDocument/rename", {"textDocument": {"uri": uri}, "position": self._pos(line, column), "newName": new_name})


def lsp_config_from_env(repo_path: Path) -> LspServerConfig | None:
    cmd = os.environ.get("CODING_AGENT_LSP_COMMAND", "").strip()
    if not cmd:
        return None
    try:
        parts = shlex.split(cmd)
    except Exception:
        parts = [cmd]
    root_uri = repo_path.resolve().as_uri()
    lang = os.environ.get("CODING_AGENT_LSP_LANGUAGE", "python").strip() or "python"
    return LspServerConfig(command=parts, root_uri=root_uri, language_id=lang)
