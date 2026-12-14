from __future__ import annotations

from pathlib import Path

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ChatResponse


class FakeRouter:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = 0

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, **kwargs):
        self.calls += 1
        return ChatResponse(content=(self._responses.pop(0) if self._responses else ""), provider_used="fake", model_used="fake")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        self.calls += 1
        return ChatResponse(content=(self._responses.pop(0) if self._responses else ""), provider_used="fake", model_used="fake")


def test_run_deadline_stops_cleanly(temp_git_repo: Path, monkeypatch):
    (temp_git_repo / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "app.py"], cwd=temp_git_repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=temp_git_repo, check=True, capture_output=True)

    cfg = AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://127.0.0.1:1/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"load_dotenv": False, "verify_default": False, "run_deadline_seconds": 1, "max_retries": 2},
    })
    router = FakeRouter(['{"files_to_read":["app.py"],"plan":"x"}', '--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,2 @@\n def ok():\n-    return 1\n+    return 2\n'])
    engine = ForgepathEngine(temp_git_repo, router, config=cfg)

    # first monotonic() in run_task sets deadline (100+1=101), loop check sees 102 => exceeded
    times = iter([100.0, 102.0, 102.0, 102.0, 102.0])
    monkeypatch.setattr("time.monotonic", lambda: next(times, 102.0))
    events = list(engine.run_task("change", no_branch=True))

    assert any(e.type == "error" and "deadline exceeded" in e.message.lower() for e in events)
    # should stop before making LLM calls / applying
    assert (temp_git_repo / "app.py").read_text(encoding="utf-8") == "def ok():\n    return 1\n"


def test_max_retries_is_configurable():
    cfg = AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://127.0.0.1:1/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"max_retries": 5, "run_deadline_seconds": 30},
    })
    assert cfg.max_retries == 5
    assert cfg.run_deadline_seconds == 30
