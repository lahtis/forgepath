import subprocess
from pathlib import Path

from coding_agent.core.engine import CodingAgentEngine
from coding_agent.core.router import ChatResponse


class MockRouter:
    def __init__(self):
        self.calls = 0

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
        self.calls += 1
        if role == "planner":
            return ChatResponse(
                content='{"files_to_read":["app.py"],"plan":"päivitä tervehdys"}',
                provider_used="mock",
                model_used="mock",
            )
        if role == "coder":
            return ChatResponse(
                content="""```diff
--- a/app.py
+++ b/app.py
@@ -1,2 +1,2 @@
 def greet():
-    return "hi"
+    return "hello"
```""",
                provider_used="mock",
                model_used="mock",
            )
        return ChatResponse(content="", provider_used="mock", model_used="mock")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        return self.complete(role, "", "", temperature=temperature, role_hint=role_hint, **kwargs)


def test_integration_temp_repo_mocked_models_apply_diff(tmp_path: Path):
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text('def greet():\n    return "hi"\n', encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    engine = CodingAgentEngine(tmp_path, MockRouter())
    events = list(engine.run_task("päivitä tervehdys", dry_run=False, no_branch=True))

    assert events[-1].type == "success"
    content = (tmp_path / "app.py").read_text(encoding="utf-8")
    assert 'return "hello"' in content
    diff = subprocess.run(["git", "diff"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert "hello" in diff
