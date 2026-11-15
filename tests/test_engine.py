from dataclasses import dataclass
from pathlib import Path

from coding_agent.core.engine import CodingAgentEngine
from coding_agent.core.router import ChatResponse


@dataclass
class FakeRouter:
    responses: list[str]

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def complete(self, role, system_prompt, user_prompt, temperature=0.1):
        self.calls.append((role, system_prompt, user_prompt))
        content = self._responses.pop(0) if self._responses else ""
        return ChatResponse(content=content, provider_used="fake", model_used="fake-model")


def collect_events(engine: CodingAgentEngine, prompt: str, **kwargs):
    return list(engine.run_task(prompt, **kwargs))


def test_engine_dry_run_success(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    planner = '{"files_to_read":["hello.py"],"plan":"muuta viesti"}'
    diff = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""
    router = FakeRouter([planner, diff])
    engine = CodingAgentEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta viesti", dry_run=True, no_branch=True)
    types = [e.type for e in events]
    assert "plan" in types
    assert "patch" in types
    assert types[-1] == "success"
    assert "Dry-run" in events[-1].message
    # tiedosto ei muuttunut
    assert "print('hi')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")


def test_engine_apply_success_creates_branch_and_applies(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "hello.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add hello"], cwd=temp_git_repo, check=True, capture_output=True)

    planner = '{"files_to_read":["hello.py"],"plan":"muuta viesti"}'
    diff = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""
    router = FakeRouter([planner, diff])
    engine = CodingAgentEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta viesti", dry_run=False, no_branch=False)
    assert events[-1].type == "success"
    assert "print('hello')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")
    # haara vaihtui agent-haaraan
    import subprocess
    branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=temp_git_repo, capture_output=True, text=True).stdout.strip()
    assert branch.startswith("agent/")


def test_engine_invalid_diff_then_retry_success(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    import subprocess
    subprocess.run(["git", "add", "hello.py"], cwd=temp_git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add hello"], cwd=temp_git_repo, check=True, capture_output=True)

    planner = '{"files_to_read":["hello.py"],"plan":"muuta"}'
    bad = "ei diffiä ollenkaan"
    good = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hei')
```"""
    router = FakeRouter([planner, bad, good])
    engine = CodingAgentEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta", no_branch=True)
    assert events[-1].type == "success"
    assert len([c for c in router.calls if c[0] == "coder"]) == 2
    assert "print('hei')" in (temp_git_repo / "hello.py").read_text(encoding="utf-8")


def test_engine_planner_parse_failure_fallback(temp_git_repo: Path):
    (temp_git_repo / "hello.py").write_text("print('hi')\n", encoding="utf-8")
    planner = "tämä ei ole json"
    diff = """```diff
--- a/hello.py
+++ b/hello.py
@@ -1 +1 @@
-print('hi')
+print('hei')
```"""
    router = FakeRouter([planner, diff])
    engine = CodingAgentEngine(temp_git_repo, router)
    events = collect_events(engine, "muuta", dry_run=True)
    # ei kaadu, saa suunnitelma/patch/success
    assert any(e.type == "plan" for e in events)
    assert events[-1].type == "success"
