from __future__ import annotations

import json
import time
from pathlib import Path

from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ChatResponse


class FakeRouter:
    """Deterministic mock router for golden regression tasks."""

    def __init__(self, responses: list[str], *, usage=None):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.usage = usage or {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}

    def _take(self, role: str, kind: str):
        self.calls.append({"role": role, "kind": kind})
        content = self._responses.pop(0) if self._responses else ""
        return ChatResponse(content=content, provider_used="mock", model_used="mock-v1", usage=dict(self.usage))

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, **kwargs):
        return self._take(role, "text")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        return self._take(role, "messages")


def _cfg():
    return AgentConfig.from_dict({
        "providers": {"mock": {"base_url": "http://127.0.0.1:1/v1", "model": "mock-v1"}},
        "roles": {"planner": {"chain": ["mock"]}, "coder": {"chain": ["mock"]}},
        "agent": {"load_dotenv": False, "verify_default": False, "max_retries": 3},
    })


def _init_repo(tmp_path: Path) -> Path:
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    (repo / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


def _run_task(repo: Path, prompt: str, responses: list[str], *, verify_default=False):
    cfg = AgentConfig.from_dict({
        "providers": {"mock": {"base_url": "http://127.0.0.1:1/v1", "model": "mock-v1"}},
        "roles": {"planner": {"chain": ["mock"]}, "coder": {"chain": ["mock"]}},
        "agent": {"load_dotenv": False, "verify_default": verify_default, "max_retries": 3},
    })
    router = FakeRouter(responses)
    engine = ForgepathEngine(repo, router, config=cfg)
    t0 = time.monotonic()
    events = list(engine.run_task(prompt, no_branch=True))
    dt_ms = (time.monotonic() - t0) * 1000
    applied = any(e.type == "success" and e.message == "Task complete." for e in events)
    errored = [e for e in events if e.type == "error"]
    total_tokens = sum(int((c.get("kind") and 1) and router.usage.get("total_tokens", 0)) for c in router.calls)
    return {
        "applied": applied,
        "errors": [e.message[:200] for e in errored],
        "calls": len(router.calls),
        "total_tokens": total_tokens,
        "duration_ms": round(dt_ms, 2),
        "events": [e.type for e in events],
    }


GOLDEN_TASKS = [
    {
        "name": "fix_simple_bug",
        "prompt": "Fix add() so it returns the sum.",
        "responses": [
            '{"files_to_read":["calc.py"],"plan":"Fix add to use +"}',
            """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
""",
        ],
        "expect_applied": True,
        "expect_file_contains": ("calc.py", "return a + b"),
    },
    {
        "name": "add_missing_test",
        "prompt": "Add a test for negative numbers.",
        "responses": [
            '{"files_to_read":["test_calc.py"],"plan":"Add negative test"}',
            """--- a/test_calc.py
+++ b/test_calc.py
@@ -3,3 +3,7 @@
 
 def test_add():
     assert add(2, 3) == 5
+
+
+def test_add_negative():
+    assert add(-1, -2) == -3
""",
        ],
        "expect_applied": True,
        "expect_file_contains": ("test_calc.py", "test_add_negative"),
    },
    {
        "name": "repair_after_invalid_diff",
        "prompt": "Fix add() so it returns the sum.",
        "responses": [
            '{"files_to_read":["calc.py"],"plan":"Fix add"}',
            "not a diff",
            """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
""",
        ],
        "expect_applied": True,
        "expect_file_contains": ("calc.py", "return a + b"),
    },
]


def test_golden_tasks_regression(tmp_path: Path):
    results = []
    for task in GOLDEN_TASKS:
        repo = _init_repo(tmp_path / task["name"])
        r = _run_task(repo, task["prompt"], list(task["responses"]), verify_default=False)
        r["name"] = task["name"]
        if task.get("expect_applied"):
            assert r["applied"], f"{task['name']} was not applied: {r['errors']} events={r['events']}"
        path, needle = task["expect_file_contains"]
        assert needle in (repo / path).read_text(encoding="utf-8")
        results.append(r)

    applied = sum(1 for r in results if r["applied"])
    report = {
        "suite": "golden-tasks-v1",
        "tasks": len(results),
        "applied": applied,
        "apply_rate": round(applied / len(results), 3),
        "total_tokens": sum(r["total_tokens"] for r in results),
        "total_duration_ms": round(sum(r["duration_ms"] for r in results), 2),
        "results": results,
    }

    # Stable regression thresholds for mock/local suite.
    assert report["apply_rate"] == 1.0
    assert report["total_tokens"] > 0
    assert report["total_duration_ms"] >= 0

    # Optional machine-readable artifact for prompt/routing comparisons.
    out = tmp_path / "golden-report.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert out.exists()
