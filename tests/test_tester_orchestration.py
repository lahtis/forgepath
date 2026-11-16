from pathlib import Path

from coding_agent.core.config import AgentConfig
from coding_agent.core.engine import CodingAgentEngine
from coding_agent.core.orchestrator import orchestrate_diff_task
from coding_agent.core.roles import TestResults
from coding_agent.core.router import ChatResponse


class SeqRouter:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append({"role": role, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]})
        return ChatResponse(self.responses.pop(0) if self.responses else "", "mock", "mock")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append({"role": role, "messages": messages})
        return ChatResponse(self.responses.pop(0) if self.responses else "", "mock", "mock")


def _make_engine(tmp_path: Path, router, roles_extra=None):
    import subprocess
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    roles = {
        "planner": {"chain": ["p"]},
        "coder": {"chain": ["p"]},
        "reviewer": {"chain": ["p"]},
    }
    if roles_extra:
        roles.update(roles_extra)
    cfg = AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": roles,
    })
    eng = CodingAgentEngine(tmp_path, router, config=cfg)
    return eng


def _diff():
    return """```diff
--- a/a.py
+++ b/a.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""


def test_tester_runs_success_and_reviewer_sees_results(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": True}})

    import coding_agent.core.orchestrator as orch

    monkeypatch.setattr(
        orch,
        "_run_tester",
        lambda engine, emit=None: TestResults(ran=True, exit_code=0, summary="Tests passed.\n1 passed", failures=[], command="python3 -m pytest -q", tool="run_tests"),
    )

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_tester=True)
    assert result.outcome == "dry_run"
    assert result.test_results and result.test_results["ran"] is True
    assert result.test_results["exit_code"] == 0

    reviewer_calls = [c for c in router.calls if c["role"] == "reviewer"]
    assert reviewer_calls, "reviewer should be called"
    reviewer_text = "\n".join(m["content"] for m in reviewer_calls[-1]["messages"])
    assert "Automated test/validation observations" in reviewer_text
    assert "Tests passed" in reviewer_text


def test_tester_failure_triggers_reviewer_changes_then_retry(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),             # coder attempt 1
        "CHANGES: fix tests",# reviewer after failed tests
        _diff(),             # coder retry
        "APPROVED: ok",      # reviewer after passing tests
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": True}})

    import coding_agent.core.orchestrator as orch

    results = [
        TestResults(ran=True, exit_code=1, summary="Tests failed.\nFAILED a.py::t", failures=["FAILED a.py::t"], command="python3 -m pytest -q", tool="run_tests"),
        TestResults(ran=True, exit_code=0, summary="Tests passed.\n1 passed", failures=[], command="python3 -m pytest -q", tool="run_tests"),
    ]

    def fake_run(engine, emit=None):
        return results.pop(0)

    monkeypatch.setattr(orch, "_run_tester", fake_run)

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_tester=True)
    assert result.outcome == "dry_run"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) >= 2  # initial + retry
    assert result.test_results and result.test_results["exit_code"] == 0


def test_tester_disabled_does_not_run(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": False}})

    import coding_agent.core.orchestrator as orch

    called = {"n": 0}

    def fake_run(engine, emit=None):
        called["n"] += 1
        return TestResults(ran=True, exit_code=0, summary="should not run")

    monkeypatch.setattr(orch, "_run_tester", fake_run)

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_tester=False)
    assert result.outcome == "dry_run"
    assert called["n"] == 0
    assert result.test_results is None


def test_tester_timeout_handled_without_crash(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": True}})

    import coding_agent.core.orchestrator as orch

    monkeypatch.setattr(
        orch,
        "_run_tester",
        lambda engine, emit=None: TestResults(
            ran=True, exit_code=124, summary="Tests timed out.", failures=[], timed_out=True,
            command="python3 -m pytest -q", tool="run_tests"
        ),
    )

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_tester=True)
    # reviewer still approved; orchestration should not crash
    assert result.outcome == "dry_run"
    assert result.test_results and result.test_results["timed_out"] is True
