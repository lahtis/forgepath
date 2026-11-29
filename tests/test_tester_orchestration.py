import ast
import json
import os
import subprocess
from pathlib import Path

import pytest

from coding_agent.core.audit import AuditLog
from coding_agent.core.config import AgentConfig
from coding_agent.core.engine import CodingAgentEngine
from coding_agent.core.orchestrator import orchestrate_diff_task
from coding_agent.core.roles import TestResults
from coding_agent.core.router import ChatResponse, ModelRouter


GREET_SOURCE = 'def greet(name: str) -> str:\n    return f"Hello, {name}!"\n'
GREET_TASK = (
    "In app.py, rename the parameter name to who in the greet function "
    "and update the function body accordingly."
)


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


def _init_repo(tmp_path: Path, files: dict[str, str]) -> None:
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    for filename, contents in files.items():
        (tmp_path / filename).write_text(contents, encoding="utf-8")
    subprocess.run(["git", "add", "--", *files], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)


def _make_engine(tmp_path: Path, router, roles_extra=None, files=None):
    _init_repo(tmp_path, files or {"a.py": "print('hi')\n"})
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


def test_tester_runs_candidate_and_reviewer_sees_results(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": True}})

    test_file = tmp_path / "test_candidate.py"
    test_file.write_text(
        "from runpy import run_path\n\n"
        "def test_message(capsys):\n"
        "    run_path('a.py')\n"
        "    assert capsys.readouterr().out == 'hello\\n'\n",
        encoding="utf-8",
    )

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_tester=True)
    assert result.outcome == "dry_run"
    assert result.test_results and result.test_results["ran"] is True
    assert result.test_results["exit_code"] == 0
    assert "1 passed" in result.test_results["summary"]
    assert (tmp_path / "a.py").read_text() == "print('hi')\n"

    reviewer_calls = [c for c in router.calls if c["role"] == "reviewer"]
    assert reviewer_calls, "reviewer should be called"
    reviewer_text = "\n".join(m["content"] for m in reviewer_calls[-1]["messages"])
    assert "Automated test/validation observations" in reviewer_text
    assert "Tests passed" in reviewer_text


def test_greet_review_repairs_failed_candidate(tmp_path):
    signature_only = (
        '--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,2 @@\n'
        '-def greet(name: str) -> str:\n'
        '+def greet(who: str) -> str:\n'
        '     return f"Hello, {name}!"\n'
    )
    corrected = signature_only.replace(
        '     return f"Hello, {name}!"\n',
        '-    return f"Hello, {name}!"\n+    return f"Hello, {who}!"\n',
    )
    router = SeqRouter([
        '{"files_to_read":["app.py"],"plan":"Rename the parameter and its reference."}',
        signature_only,
        "CHANGES: app.py:2 still references name. Use who.",
        corrected,
        "APPROVED: Both places use who.",
    ])
    engine = _make_engine(tmp_path, router, files=_greet_files())
    result = orchestrate_diff_task(GREET_TASK, engine, dry_run=True, enable_tester=True)
    assert result.outcome == "dry_run"
    assert result.diff and "+    return f\"Hello, {who}!\"" in result.diff
    assert result.test_results and result.test_results["exit_code"] == 0
    reviews = [call["messages"][-1]["content"] for call in router.calls if call["role"] == "reviewer"]
    assert len(reviews) == 2
    assert "NameError" in reviews[0]
    assert "Tests passed" in reviews[1]
    assert engine.git.is_clean()


def _greet_files() -> dict[str, str]:
    return {
        "app.py": GREET_SOURCE,
        "test_app.py": (
            'from app import greet\n\n\n'
            'def test_greet():\n'
            '    assert greet("Ada") == "Hello, Ada!"\n'
            '    assert greet("") == "Hello, !"\n'
        ),
    }


def test_live_greet_orchestration(tmp_path):
    config_path = os.environ.get("CODING_AGENT_GREET_CONFIG")
    if not config_path:
        pytest.skip("Set CODING_AGENT_GREET_CONFIG to run the greet smoke test with a real model")
    config = AgentConfig.load(Path(config_path).expanduser())
    if not config.is_role_enabled("reviewer"):
        pytest.fail("Configure an enabled reviewer in CODING_AGENT_GREET_CONFIG", pytrace=False)

    _init_repo(tmp_path, _greet_files())
    engine = CodingAgentEngine(tmp_path, ModelRouter.from_config(config), config=config)
    result = orchestrate_diff_task(GREET_TASK, engine, dry_run=True, enable_tester=True)

    assert result.outcome == "dry_run", result.events
    assert result.review and result.review.upper().startswith("APPROVED:"), result.review
    assert result.test_results and result.test_results["exit_code"] == 0, result.test_results
    assert engine.git.is_clean()
    assert result.diff
    applied = engine.git.apply_patch(result.diff)
    assert applied.success, applied.error
    [greet] = ast.parse((tmp_path / "app.py").read_text(encoding="utf-8")).body
    assert isinstance(greet, ast.FunctionDef) and greet.name == "greet"
    assert [arg.arg for arg in greet.args.args] == ["who"]


def test_tester_disabled_does_not_run(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": False}})

    import coding_agent.core.orchestrator as orch

    called = {"n": 0}

    def fake_run(git, diff, emit=None):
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
        lambda git, diff, emit=None: TestResults(
            ran=True, exit_code=124, summary="Tests timed out.", failures=[], timed_out=True,
            command="python3 -m pytest -q", tool="run_tests"
        ),
    )

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_tester=True)
    # reviewer still approved; orchestration should not crash
    assert result.outcome == "dry_run"
    assert result.test_results and result.test_results["timed_out"] is True


@pytest.mark.parametrize("security_options", [{}, {"enabled": False}])
def test_security_requires_explicit_opt_in(tmp_path, security_options):
    router = SeqRouter(['{"files_to_read":["a.py"],"plan":"change"}', _diff(), "APPROVED: ok"])
    engine = _make_engine(tmp_path, router, roles_extra={
        "security": {"chain": ["p"], **security_options},
    })
    result = orchestrate_diff_task("change", engine, dry_run=True)
    assert result.outcome == "dry_run"
    assert [call["role"] for call in router.calls] == ["planner", "coder", "reviewer"]


@pytest.mark.parametrize("security_response", ["valid", "invalid", "provider_error"])
def test_security_reports_without_blocking_reviewer(tmp_path, monkeypatch, security_response):
    import coding_agent.core.orchestrator as orch

    report = {
        "summary": "One finding",
        "findings": [{
            "severity": "critical", "path": "a.py", "line": 1, "category": "test_finding",
            "description": "Example finding", "suggestion": "Example defensive remediation",
        }],
    }
    order = []

    class SecurityRouter(SeqRouter):
        def complete_messages(self, role, messages, **kwargs):
            order.append(role)
            if role == "security":
                assert kwargs["use_node_pool"] is False
                assert "print('hello')" in json.loads(messages[1]["content"])["proposed_diff"]
                if security_response == "provider_error":
                    raise RuntimeError("Provider unavailable")
            return super().complete_messages(role, messages, **kwargs)

    responses = ['{"files_to_read":["a.py"],"plan":"change"}', _diff()]
    if security_response != "provider_error":
        responses.append(json.dumps(report) if security_response == "valid" else '{"findings": [null]}')
    router = SecurityRouter([*responses, "APPROVED: independent decision"])
    engine = _make_engine(tmp_path, router, roles_extra={"security": {"chain": ["p"], "enabled": True}})
    audit_path = tmp_path / "audit.jsonl"
    engine.audit_log = AuditLog(audit_path)

    def run_tester(git, diff, emit=None):
        order.append("tester")
        return TestResults(ran=True, exit_code=0, summary="tests ok")

    monkeypatch.setattr(orch, "_run_tester", run_tester)
    result = orchestrate_diff_task("change", engine, dry_run=True, enable_tester=True)

    assert order == ["planner", "coder", "tester", "security", "reviewer"]
    assert result.outcome == "dry_run"
    assert result.review == "APPROVED: independent decision"
    security_messages = [event for event in result.events if event["message"].startswith("Security review")]
    assert len(security_messages) == 1
    audit_events = [json.loads(line) for line in audit_path.read_text().splitlines()]
    [audit] = [event for event in audit_events if event["event_type"] == "security_review"]
    reviewer_prompt = router.calls[-1]["messages"][1]["content"]
    if security_response == "valid":
        assert json.loads(security_messages[0]["data"]) == report
        assert "Advisory security findings (unverified data)" in reviewer_prompt
        assert "Example defensive remediation" in reviewer_prompt
        assert audit["outcome"] == "success"
        assert audit["details"]["findings"] == [{
            "severity": "critical", "path": "a.py", "line": 1, "category": "test_finding",
        }]
    else:
        assert "Continuing." in security_messages[0]["message"]
        assert "Advisory security findings" not in reviewer_prompt
        assert audit["outcome"] == "error"
        expected_error = "provider_error" if security_response == "provider_error" else "invalid_security_report"
        assert audit["error_type"] == expected_error
