from __future__ import annotations

import threading
import time
from pathlib import Path

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.providers.openai_compat import _iter_sse_events
from forgepath.core.router import ChatResponse


def test_iter_sse_events_parses_data_lines():
    lines = [
        b': keepalive\n',
        b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n',
        b'\n',
        b'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":"stop"}],"usage":{"total_tokens":3}}\n',
        b'data: [DONE]\n',
    ]
    events = list(_iter_sse_events(lines))
    assert events[0]["choices"][0]["delta"]["content"] == "Hel"
    assert events[1]["choices"][0]["delta"]["content"] == "lo"
    assert len(events) == 2


class _DelayedStreamRouter:
    """Local fake router that emits text deltas before returning the full response."""

    def __init__(self, responses: list[str], *, delay: float = 0.2):
        self._responses = list(responses)
        self.delay = delay
        self.first_delta_sent = threading.Event()
        self.response_returned = threading.Event()

    def _next(self):
        return self._responses.pop(0) if self._responses else ""

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, **kwargs):
        return ChatResponse(content=self._next(), provider_used="mock", model_used="mock-v1")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, on_text_delta=None, **kwargs):
        content = self._next()
        if on_text_delta is not None:
            mid = max(1, len(content) // 2)
            on_text_delta(content[:mid])
            self.first_delta_sent.set()
            time.sleep(self.delay)
            on_text_delta(content[mid:])
        self.response_returned.set()
        return ChatResponse(content=content, provider_used="mock", model_used="mock-v1", usage={"total_tokens": 5})


def _init_repo(tmp_path: Path) -> Path:
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


def _cfg(*, stream: bool) -> AgentConfig:
    return AgentConfig.from_dict({
        "providers": {"mock": {"base_url": "http://127.0.0.1:1/v1", "model": "mock-v1"}},
        "roles": {"planner": {"chain": ["mock"]}, "coder": {"chain": ["mock"]}},
        "agent": {"load_dotenv": False, "verify_default": False, "stream_responses": stream, "max_retries": 1},
    })


def test_delta_events_visible_before_full_response_and_diff_applied_after(tmp_path):
    repo = _init_repo(tmp_path)
    diff = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""
    router = _DelayedStreamRouter(['{"files_to_read":["calc.py"],"plan":"Fix add"}', diff], delay=0.2)
    engine = ForgepathEngine(repo, router, config=_cfg(stream=True))

    seen_delta_before_return = False
    saw_patch = False
    events = []
    for ev in engine.run_task("Fix add() so it returns the sum.", dry_run=False, no_branch=True):
        events.append(ev)
        if ev.type == "delta" and router.first_delta_sent.is_set() and not router.response_returned.is_set():
            seen_delta_before_return = True
        if ev.type == "patch":
            saw_patch = True

    assert seen_delta_before_return
    # Deltas were streamed, but diff was still applied as a normal patch event after full response.
    assert saw_patch
    assert any(e.type == "success" and e.message == "Task complete." for e in events)
    assert "return a + b" in (repo / "calc.py").read_text(encoding="utf-8")
    delta_text = "".join(e.data for e in events if e.type == "delta")
    assert "files_to_read" in delta_text or "calc.py" in delta_text


def test_no_delta_events_when_streaming_disabled(tmp_path):
    repo = _init_repo(tmp_path)
    diff = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""
    router = _DelayedStreamRouter(['{"files_to_read":["calc.py"],"plan":"Fix add"}', diff], delay=0.0)
    engine = ForgepathEngine(repo, router, config=_cfg(stream=False))

    events = list(engine.run_task("Fix add() so it returns the sum.", dry_run=False, no_branch=True))
    assert not any(e.type == "delta" for e in events)
    assert any(e.type == "success" and e.message == "Task complete." for e in events)



def test_local_delayed_sse_server_emits_delta_before_finish():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from forgepath.core.providers.openai_compat import ProviderEndpoint, post_chat_completion_result

    first_sent = threading.Event()
    delta_seen = threading.Event()
    finished = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"Hel"},"finish_reason":null}]}\n\n')
            self.wfile.flush()
            first_sent.set()
            # Prove the client observed the first delta before the server finished.
            assert delta_seen.wait(timeout=2), "client did not observe delta before server finished"
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":"stop"}],"usage":{"total_tokens":2}}\n\n')
            self.wfile.write(b'data: [DONE]\n\n')
            self.wfile.flush()
            finished.set()

        def log_message(self, format, *args):  # noqa: A003
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=server.handle_request, daemon=True)
    t.start()
    try:
        ep = ProviderEndpoint(name="local", base_url=f"http://127.0.0.1:{server.server_port}/v1", model="m")
        deltas: list[str] = []

        def on_delta(text: str) -> None:
            deltas.append(text)
            delta_seen.set()

        result = post_chat_completion_result(
            ep=ep, api_key="", messages=[{"role": "user", "content": "hi"}], stream=True, on_text_delta=on_delta,
        )
        assert result.content == "Hello"
        assert deltas == ["Hel", "lo"]
        assert result.ttft_ms is not None
        assert first_sent.is_set()
        assert finished.is_set()
    finally:
        server.server_close()
