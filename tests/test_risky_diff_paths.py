from __future__ import annotations

from pathlib import Path

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ChatResponse


class FakeRouter:
    def __init__(self, responses):
        self._responses = list(responses)

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, **kwargs):
        return ChatResponse(content=(self._responses.pop(0) if self._responses else ""), provider_used="fake", model_used="fake")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        return ChatResponse(content=(self._responses.pop(0) if self._responses else ""), provider_used="fake", model_used="fake")


def _cfg():
    return AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://127.0.0.1:1/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"load_dotenv": False, "verify_default": False},
    })


def test_risky_diff_path_blocked_without_confirm(temp_git_repo: Path):
    (temp_git_repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "app.py"], cwd=temp_git_repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=temp_git_repo, check=True, capture_output=True)

    diff = """--- /dev/null
+++ b/.github/workflows/ci.yml
@@ -0,0 +1 @@
+name: CI
"""
    router = FakeRouter(['{"files_to_read":["app.py"],"plan":"add ci"}', diff])
    engine = ForgepathEngine(temp_git_repo, router, config=_cfg())
    events = list(engine.run_task("add ci", no_branch=True))

    assert any(e.type == "error" and "requires --confirm" in e.message for e in events)
    assert not (temp_git_repo / ".github/workflows/ci.yml").exists()


def test_risky_diff_path_warns_on_dry_run(temp_git_repo: Path):
    (temp_git_repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "app.py"], cwd=temp_git_repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=temp_git_repo, check=True, capture_output=True)

    diff = """--- /dev/null
+++ b/.git/hooks/pre-commit
@@ -0,0 +1 @@
+#!/bin/sh
"""
    router = FakeRouter(['{"files_to_read":["app.py"],"plan":"add hook"}', diff])
    engine = ForgepathEngine(temp_git_repo, router, config=_cfg())
    events = list(engine.run_task("add hook", no_branch=True, dry_run=True))

    assert any("sensitive paths" in e.message.lower() for e in events)
    assert any(e.type == "success" and "Dry run complete" in e.message for e in events)
    assert not (temp_git_repo / ".git/hooks/pre-commit").exists()
