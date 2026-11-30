from __future__ import annotations

import json
import os
import queue
import shlex
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .utils.env import get_env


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
    if len(body) != length:
        return None
    if isinstance(body, (bytes, bytearray)):
        body = body.decode("utf-8", errors="replace")
    try:
        data = json.loads(body)
        return data if isinstance(data, dict) else None
    except (ValueError, RecursionError):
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
        self._lock = threading.RLock()
        self._opened: set[str] = set()
        self.diagnostics: dict[str, list[dict[str, Any]]] = {}
        self.notifications: list[dict[str, Any]] = []

    def start(self):
        with self._lock:
            self._start()

    def _start(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        self._close_process()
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
                "applyEdit": False,
                "workspaceEdit": {"documentChanges": True},
            },
        }
        try:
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
        except BaseException:
            self._close_process(force=True)
            raise

    def stop(self):
        with self._lock:
            if not self.proc:
                return
            try:
                self.request("shutdown", None)
                self.notify("exit", None)
            except (OSError, RuntimeError, ValueError):
                pass
            finally:
                self._close_process()

    def _close_process(self, *, force: bool = False, worker: threading.Thread | None = None) -> None:
        proc, self.proc = self.proc, None
        if proc is None:
            return
        if force:
            proc.kill()
        try:
            proc.wait(timeout=0.2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        self._opened.clear()
        self.diagnostics.clear()
        self.notifications.clear()
        if worker is not None:
            worker.join(timeout=0.1)
        # Closing a buffered stream can block while an inherited pipe is active.
        if worker is None or not worker.is_alive():
            for pipe in (proc.stdin, proc.stdout):
                if pipe is not None:
                    try:
                        pipe.close()
                    except OSError:
                        pass

    def _run_io(self, method: str, operation: Callable[[], Any]) -> Any:
        outcome: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

        def run() -> None:
            try:
                outcome.put((True, operation()))
            except Exception as exc:
                outcome.put((False, exc))

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        try:
            ok, value = outcome.get(timeout=self.timeout)
        except queue.Empty:
            self._close_process(force=True, worker=worker)
            raise TimeoutError(f"LSP method {method} timed out after {self.timeout:g}s") from None
        except BaseException:
            self._close_process(force=True, worker=worker)
            raise
        if not ok:
            raise value
        return value

    def notify(self, method: str, params: Any):
        with self._lock:
            if not self.proc or not self.proc.stdin:
                raise RuntimeError("LSP process not running")
            stdin = self.proc.stdin
            payload = {"jsonrpc": "2.0", "method": method, "params": params}
            self._run_io(method, lambda: _write_message(stdin, payload))

    def _handle_incoming(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "textDocument/publishDiagnostics" and isinstance(params, dict):
            uri = params.get("uri")
            diags = params.get("diagnostics") or []
            if isinstance(uri, str):
                self.diagnostics[uri] = diags if isinstance(diags, list) else []
        if method:
            self.notifications.append({"method": method, "params": params})
            if len(self.notifications) > 200:
                self.notifications[:] = self.notifications[-200:]

    def request(self, method: str, params: Any) -> Any:
        with self._lock:
            if not self.proc or not self.proc.stdin or not self.proc.stdout:
                raise RuntimeError("LSP process not running")
            stdin, stdout = self.proc.stdin, self.proc.stdout
            self._id += 1
            req_id = self._id

            def exchange() -> Any:
                _write_message(stdin, {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
                while (msg := _read_message(stdout)) is not None:
                    if "method" in msg:
                        if "id" in msg:
                            _write_message(stdin, {
                                "jsonrpc": "2.0", "id": msg["id"],
                                "error": {"code": -32601, "message": "Method not found"},
                            })
                        else:
                            self._handle_incoming(msg)
                    elif msg.get("id") == req_id:
                        if "error" in msg:
                            raise RuntimeError(f"LSP error: {msg['error']}")
                        return msg.get("result")
                raise RuntimeError(f"No response for LSP method {method}")

            return self._run_io(method, exchange)

    def open_document(self, path: Path, language_id: str | None = None) -> str:
        p = path.resolve()
        uri = p.as_uri()
        with self._lock:
            if uri not in self._opened:
                text = p.read_bytes().decode("utf-8", errors="replace")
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
        ln = max(0, int(line) - 1) if int(line) > 0 else 0
        c = max(0, int(column))
        return {"line": ln, "character": c}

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
        except RuntimeError:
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
    cmd = get_env("FORGEPATH_LSP_COMMAND", "").strip()
    if not cmd:
        return None
    try:
        parts = shlex.split(cmd)
    except Exception:
        parts = [cmd]
    root_uri = repo_path.resolve().as_uri()
    lang = get_env("FORGEPATH_LSP_LANGUAGE", "python").strip() or "python"
    return LspServerConfig(command=parts, root_uri=root_uri, language_id=lang)
