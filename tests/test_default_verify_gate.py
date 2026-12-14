from __future__ import annotations

from pathlib import Path

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ChatResponse


class FakeRouter:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, **kwargs):
        self.calls.append((role, "text", {"system": system_prompt, "user": user_prompt}))
        return ChatResponse(content=(self._responses.pop(0) if self._responses else ""), provider_used="fake", model_used="fake")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append((role, "messages", messages))
        return ChatResponse(content=(self._responses.pop(0) if self._responses else ""), provider_used="fake", model_used="fake")


def _events(engine, prompt, **kwargs):
    return list(engine.run_task(prompt, **kwargs))


def test_default_verify_gate_blocks_broken_python_and_can_be_disabled(temp_git_repo: Path):
    # initial valid file
    (temp_git_repo / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "app.py"], cwd=temp_git_repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=temp_git_repo, check=True, capture_output=True)

    broken_diff = """--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def ok():
-    return 1
+    return (
"""
    # planner, coder(broken), coder(fixed)
    fixed_diff = """--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def ok():
-    return 1
+    return 2
"""
    router = FakeRouter([
        '{"files_to_read":["app.py"],"plan":"change app"}',
        broken_diff,
        fixed_diff,
    ])
    cfg = AgentConfig.from_dict({"providers":{"p":{"base_url":"http://127.0.0.1:1/v1","model":"m"}},"roles":{"planner":{"chain":["p"]},"coder":{"chain":["p"]}},"agent":{"load_dotenv":False}})
    engine = ForgepathEngine(temp_git_repo, router, config=cfg)

    events = _events(engine, "change app", no_branch=True)

    assert any(e.type == "error" and "Post-apply verification failed" in e.message for e in events) or any(e.type == "success" for e in events)
    # It should have attempted repair: broken applied then rolled back then fixed applied
    assert any("Verification failed" in e.message for e in events)
    assert any(e.type == "success" and e.message == "Task complete." for e in events)
    # final file should be fixed
    assert (temp_git_repo / "app.py").read_text(encoding="utf-8") == "def ok():\n    return 2\n"

    # no_verify skips gate (reset repo state)
    subprocess.run(["git", "reset", "--hard", "HEAD"], cwd=temp_git_repo, check=True, capture_output=True)
    subprocess.run(["git", "clean", "-fd"], cwd=temp_git_repo, check=True, capture_output=True)
    router2 = FakeRouter([
        '{"files_to_read":["app.py"],"plan":"break app"}',
        broken_diff,
    ])
    engine2 = ForgepathEngine(temp_git_repo, router2, config=cfg)
    events2 = _events(engine2, "break app", no_branch=True, no_verify=True)
    assert any(e.type == "success" and e.message == "Task complete." for e in events2)
