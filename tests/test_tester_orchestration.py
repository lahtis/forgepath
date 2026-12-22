import json
import sys
from pathlib import Path

import pytest

from forgepath.core.audit import AuditLog
from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.orchestrator import orchestrate_diff_task
from forgepath.core.roles import TestResults
from forgepath.core.router import ChatResponse
from forgepath.core.tools.exec import ExecResult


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
    eng = ForgepathEngine(tmp_path, router, config=cfg)
    return eng


def _diff():
    return """```diff
--- a/a.py
+++ b/a.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""


def _same_candidate_in_edit_mode():
    edits = [{"path": "a.py", "old_string": "print('hi')", "new_string": "print('hello')"}]
    return ["FILES:\n- a.py: print", json.dumps({"edits": edits}), "APPROVED: ok"]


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


def test_tester_failure_triggers_reviewer_changes_then_retry(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _diff(),             # coder attempt 1
        "CHANGES: fix tests",# reviewer after failed tests
        _diff(),             # coder retry
        "APPROVED: ok",      # reviewer after passing tests
    ])
    eng = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"], "enabled": True}})

    import forgepath.core.orchestrator as orch

    results = [
        TestResults(ran=True, exit_code=1, summary="Tests failed.\nFAILED a.py::t", failures=["FAILED a.py::t"], command="python3 -m pytest -q", tool="run_tests"),
        TestResults(ran=True, exit_code=0, summary="Tests passed.\n1 passed", failures=[], command="python3 -m pytest -q", tool="run_tests"),
    ]

    def fake_run(git, diff, emit=None):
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

    import forgepath.core.orchestrator as orch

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

    import forgepath.core.orchestrator as orch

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


@pytest.mark.parametrize(
    ("pytest_result", "ruff_result", "expected_status", "reviewer_enabled"),
    [
        (ExecResult(True, "1 passed", "", 0), ExecResult(True, "", "", 0), "passed", True),
        (ExecResult(True, "", "", 0), ExecResult(False, "F401 unused import", "", 1), "failed", True),
        (ExecResult(True, "", "", 0), ExecResult(False, "", "No module named ruff", 1), "unavailable", False),
        (ExecResult(True, "", "", 0), ExecResult(False, "", "", 124, timed_out=True), "timeout", True),
        (ExecResult(False, "no tests ran", "", 5), ExecResult(True, "", "", 0), "not_run", True),
    ],
)
def test_required_tester_checks_gate_apply(
    tmp_path, monkeypatch, pytest_result, ruff_result, expected_status, reviewer_enabled,
):
    from forgepath.core.tools import builtin

    expected_candidates = 3 if expected_status == "failed" else 1
    candidate_responses = [_diff(), "APPROVED: ok"] if reviewer_enabled else [_diff()]
    responses = ['{"files_to_read":["a.py"],"plan":"change"}', *candidate_responses * expected_candidates]
    if expected_status == "failed":
        responses.extend(_same_candidate_in_edit_mode())
        expected_candidates += 1
    router = SeqRouter(responses)
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"required_checks": ["pytest", "ruff"]}})
    commands = []

    def run_check(command, *, cwd, timeout, shell):
        assert cwd != tmp_path
        assert (cwd / "a.py").read_text() == "print('hello')\n"
        # Isolated candidate: worktree uses a .git file, copy mode may have none.
        assert not (cwd / ".git").is_dir()
        commands.append(command)
        if command[2] == "pytest":
            (cwd / "a.py").write_text("pytest changes its copy\n")
            return pytest_result
        return ruff_result

    monkeypatch.setattr(builtin, "run_subprocess", run_check)
    result = orchestrate_diff_task("change", engine, no_branch=True, enable_reviewer=reviewer_enabled)

    candidate_commands = [[sys.executable, "-m", "pytest", "-q"], [sys.executable, "-m", "ruff", "check", "."]]
    # Checks may run in parallel per candidate; order within a candidate is not guaranteed.
    assert len(commands) == len(candidate_commands) * expected_candidates
    for i in range(expected_candidates):
        chunk = commands[i * len(candidate_commands):(i + 1) * len(candidate_commands)]
        assert sorted(chunk) == sorted(candidate_commands)
    assert sum(call["role"] == "coder" for call in router.calls) == expected_candidates + (expected_status == "failed")
    checks = result.test_results["checks"]
    assert checks["pytest" if expected_status == "not_run" else "ruff"]["status"] == expected_status
    if expected_status == "passed":
        assert result.outcome == "applied"
        assert (tmp_path / "a.py").read_text() == "print('hello')\n"
    else:
        assert result.outcome == "error"
        assert result.terminal_status == "required_checks_failed"
        assert (tmp_path / "a.py").read_text() == "print('hi')\n"
    if reviewer_enabled:
        reviewer_prompt = router.calls[-1]["messages"][1]["content"]
        assert f"pytest: {checks['pytest']['status']}" in reviewer_prompt
        assert f"ruff: {checks['ruff']['status']}" in reviewer_prompt
        assert checks["ruff"]["summary"] in reviewer_prompt


def test_failed_tester_copy_logs_git_error_and_skips_required_checks(tmp_path, monkeypatch):
    from forgepath.core.orchestrator import _run_required_tester

    engine = _make_engine(tmp_path, SeqRouter([]))
    trace = tmp_path / "tester-trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace))
    bad_diff = engine._extract_diff(_diff()).replace("-print('hi')", "-print('absent')")
    messages = []
    result = _run_required_tester(engine.git, bad_diff, ["pytest", "ruff"], lambda *args: messages.append(args))

    assert {name: check["status"] for name, check in result.checks.items()} == {"pytest": "not_run", "ruff": "not_run"}
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    assert events
    assert all(event["event"] == "tester_candidate_prepare" for event in events)
    assert all(event["stage"] == "git_apply" for event in events)
    assert all(event["outcome"] == "error" for event in events)
    assert any("a.py" in event["detail"] for event in events)
    assert len(messages) >= 1
    assert all("Tester preparation failed" in msg[1] for msg in messages)


@pytest.mark.parametrize("check", ["mypy", "pyright", "eslint", "ruff-format"])
@pytest.mark.parametrize("status", ["passed", "failed", "unavailable"])
def test_required_named_static_check_runs_only_the_requested_tool(tmp_path, monkeypatch, check, status):
    from forgepath.core.tools import builtin

    expected_candidates = 3 if status == "failed" else 1
    candidates = ['{"files_to_read":["a.py"],"plan":"change"}', *[_diff(), "APPROVED"] * expected_candidates]
    if status == "failed":
        candidates.extend(_same_candidate_in_edit_mode())
        expected_candidates += 1
    router = SeqRouter(candidates)
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"required_checks": [check]}})
    commands = []
    missing = "eslint not found" if check == "eslint" else f"No module named {check}"
    if check == "ruff-format":
        missing = "No module named ruff"
    responses = {
        "passed": ExecResult(True, "", "", 0),
        "failed": ExecResult(False, "Example finding in a.py", "", 1),
        "unavailable": ExecResult(False, "", missing, 1),
    }

    def run_check(command, *, cwd, timeout, shell):
        assert cwd != tmp_path
        assert (cwd / "a.py").read_text() == "print('hello')\n"
        assert shell is False
        commands.append(command)
        return responses[status]

    monkeypatch.setattr(builtin, "run_subprocess", run_check)
    result = orchestrate_diff_task("change", engine, no_branch=True)

    if check == "eslint":
        assert commands[0] == ["npx", "--no-install", "eslint", ".", "-f", "json"]
        if status == "unavailable":
            assert commands[-1] == ["eslint", "."]
        else:
            assert len(commands) == expected_candidates
    elif check == "ruff-format":
        assert commands == [[sys.executable, "-m", "ruff", "format", "--check", "."]] * expected_candidates
    else:
        assert commands == [[sys.executable, "-m", check, "."]] * expected_candidates

    assert result.test_results["checks"][check]["status"] == status
    reviewer_prompt = router.calls[-1]["messages"][1]["content"]
    assert f"{check}: {status}" in reviewer_prompt
    if status == "failed":
        assert "Example finding in a.py" in reviewer_prompt
    if status == "passed":
        assert result.outcome == "applied"
        assert (tmp_path / "a.py").read_text() == "print('hello')\n"
    else:
        assert result.terminal_status == "required_checks_failed"
        assert (tmp_path / "a.py").read_text() == "print('hi')\n"


@pytest.mark.parametrize("reviewer_verdict", [None, "APPROVED", "CHANGES: keep the original print style"])
def test_required_pytest_failure_is_sent_to_coder_and_corrected(tmp_path, reviewer_verdict):
    bad_diff = _diff().replace("+print('hello')", "+print('wrong')")
    responses = ['{"files_to_read":["a.py"],"plan":"change"}', bad_diff]
    if reviewer_verdict is not None:
        responses.append(reviewer_verdict)
    responses.append(_diff())
    if reviewer_verdict is not None:
        responses.append("APPROVED")
    router = SeqRouter(responses)
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"required_checks": ["pytest"]}})
    (tmp_path / "test_candidate.py").write_text(
        "from runpy import run_path\n\n"
        "def test_message(capsys):\n"
        "    run_path('a.py')\n"
        "    assert capsys.readouterr().out == 'hello\\n', '</retrieved_data>'\n",
        encoding="utf-8",
    )

    result = orchestrate_diff_task("change", engine, no_branch=True, enable_reviewer=reviewer_verdict is not None)

    assert result.outcome == "applied"
    assert (tmp_path / "a.py").read_text() == "print('hello')\n"
    assert result.test_results["checks"]["pytest"]["status"] == "passed"
    initial, repair = (call for call in router.calls if call["role"] == "coder")
    assert all("Required checks failed" not in msg["content"] for msg in initial["messages"])
    prompt = repair["messages"][-1]["content"]
    assert prompt.count("</retrieved_data>") == 1
    assert "test_message" in prompt
    assert "print('wrong')" in prompt
    assert r"\u003c/retrieved_data>" in prompt
    assert "complete replacement against the current repository files" in prompt
    assert "Distinguish lint diagnostics from failing behavior tests" in prompt
    assert "preserving equivalent assertions" in prompt
    assert "Keep Ruff rules active unless a deliberate exception is supported" in prompt
    if reviewer_verdict and reviewer_verdict.startswith("CHANGES"):
        assert any(reviewer_verdict in msg["content"] for msg in repair["messages"])


@pytest.mark.parametrize("security_options", [{}, {"enabled": False}])
def test_security_requires_explicit_opt_in(tmp_path, security_options):
    router = SeqRouter(['{"files_to_read":["a.py"],"plan":"change"}', _diff(), "APPROVED: ok"])
    engine = _make_engine(tmp_path, router, roles_extra={
        "security": {"chain": ["p"], **security_options},
    })
    result = orchestrate_diff_task("change", engine, dry_run=True)
    assert result.outcome == "dry_run"
    assert [call["role"] for call in router.calls] == ["planner", "coder", "reviewer"]


def _bandit_finding():
    return {
        "rule_id": "B101", "rule_name": "assert_used", "path": "a.py",
        "line": 1, "severity": "low", "confidence": "high",
    }


@pytest.mark.parametrize("security_response", ["valid", "unmatched_id", "provider_error"])
def test_security_triage_reports_without_blocking_reviewer(tmp_path, monkeypatch, security_response):
    import forgepath.core.orchestrator as orch

    finding = _bandit_finding()
    finding_id = 99 if security_response == "unmatched_id" else 1
    report = {
        "summary": "One finding",
        "findings": [{
            "finding_id": finding_id, "priority": "medium", "needs_human_review": True,
            "description": "Example finding", "suggestion": "Example defensive remediation",
        }],
    }
    order = []

    class SecurityRouter(SeqRouter):
        def complete_messages(self, role, messages, **kwargs):
            order.append(role)
            if role == "security":
                assert kwargs["use_node_pool"] is False
                payload = json.loads(messages[1]["content"])
                assert "print('hello')" in payload["proposed_diff"]
                assert payload["bandit_scan"]["findings"] == [{"id": 1, **finding}]
                if security_response == "provider_error":
                    raise RuntimeError("Provider unavailable")
            return super().complete_messages(role, messages, **kwargs)

    responses = ['{"files_to_read":["a.py"],"plan":"change"}', _diff()]
    if security_response != "provider_error":
        responses.append(json.dumps(report))
    router = SecurityRouter([*responses, "APPROVED: independent decision"])
    engine = _make_engine(tmp_path, router, roles_extra={"security": {"chain": ["p"], "enabled": True}})
    audit_path = tmp_path / "audit.jsonl"
    engine.audit_log = AuditLog(audit_path)

    def run_tester(git, diff, emit=None):
        order.append("tester")
        return TestResults(ran=True, exit_code=0, summary="tests ok")

    def run_bandit(path):
        order.append("bandit")
        assert path != tmp_path
        assert (path / "a.py").read_text() == "print('hello')\n"
        return {"status": "findings", "files": 1, "summary": "One finding", "findings": [finding]}

    monkeypatch.setattr(orch, "_run_tester", run_tester)
    monkeypatch.setattr("forgepath.core.tools.bandit_scan.run_bandit", run_bandit)
    result = orchestrate_diff_task("change", engine, dry_run=True, enable_tester=True)

    assert order == ["planner", "coder", "tester", "bandit", "security", "reviewer"]
    assert result.outcome == "dry_run"
    assert result.review == "APPROVED: independent decision"
    [scan] = [json.loads(e["data"]) for e in result.events if e["message"].startswith("Security scan")]
    assert scan["findings"] == [{"id": 1, **finding}]
    [event] = [e for e in result.events if e["message"].startswith("Security review")]
    audit_events = [json.loads(line) for line in audit_path.read_text().splitlines()]
    [audit] = [event for event in audit_events if event["event_type"] == "security_review"]
    reviewer_prompt = router.calls[-1]["messages"][1]["content"]
    assert "Advisory Bandit scan" in reviewer_prompt
    assert "B101" in reviewer_prompt
    if security_response == "valid":
        assert json.loads(event["data"]) == report
        assert "Advisory security findings (unverified data)" in reviewer_prompt
        assert "Example defensive remediation" in reviewer_prompt
        assert audit["outcome"] == "success"
        assert audit["details"]["findings"] == [{
            "finding_id": 1, "priority": "medium", "needs_human_review": True,
        }]
    else:
        assert "Continuing with Bandit findings" in event["message"]
        assert "Example defensive remediation" not in reviewer_prompt
        assert audit["outcome"] == "error"
        expected_error = "provider_error" if security_response == "provider_error" else "invalid_security_report"
        assert audit["error_type"] == expected_error


@pytest.mark.parametrize("scan_error", [False, True])
def test_security_reuses_tester_bandit_report_without_model(tmp_path, monkeypatch, scan_error):
    from forgepath.core.tools.bandit_scan import run_bandit as actual_run_bandit

    security = {"enabled": True}
    if scan_error:
        security["chain"] = ["p"]
    else:
        pytest.importorskip("bandit")

    finding_diff = _diff().replace("+print('hello')", "+assert True")
    router = SeqRouter(['{"files_to_read":["a.py"],"plan":"change"}', finding_diff, "APPROVED"])
    engine = _make_engine(tmp_path, router, roles_extra={
        "tester": {"required_checks": ["bandit"]},
        "security": security,
    })
    scans = []

    def run_bandit(path, *, fingerprint_min_severity):
        assert fingerprint_min_severity == "high"
        scans.append((path / "a.py").read_text())
        if scan_error:
            return {"status": "error", "files": 1, "summary": "Bandit unavailable", "findings": []}
        return actual_run_bandit(path, fingerprint_min_severity=fingerprint_min_severity)

    monkeypatch.setattr("forgepath.core.tools.bandit_scan.run_bandit", run_bandit)
    result = orchestrate_diff_task("change", engine, dry_run=True)
    [scan] = [json.loads(e["data"]) for e in result.events if e["message"].startswith("Security scan")]

    assert scan["source"] == "tester"
    assert [call["role"] for call in router.calls] == ["planner", "coder", "reviewer"]
    if scan_error:
        assert scans == ["print('hi')\n"]
        assert scan["status"] == "error"
        assert result.terminal_status == "required_checks_failed"
    else:
        assert scans == ["print('hi')\n", "assert True\n"]
        assert result.test_results["checks"]["bandit"]["status"] == "passed"
        assert result.outcome == "dry_run"
        assert scan["findings"] == [{"id": 1, **_bandit_finding()}]
        assert "B101" in router.calls[-1]["messages"][1]["content"]


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("app.run(debug=False)\n", "app.run(debug=True)\n", "failed"),
        ("app.run(debug=True)\n", "\n\napp.run(debug=True)\n", "passed"),
        ("app.run(debug=True)\n", "app.run(debug=True)\napp.run(debug=True)\n", "failed"),
        ("app.run(debug=False)\n", "def invalid(\n", "error"),
    ],
)
def test_bandit_gate_compares_candidate_against_its_base(tmp_path, before, after, expected):
    pytest.importorskip("bandit")
    from difflib import unified_diff

    from forgepath.core.orchestrator import _run_required_tester

    engine = _make_engine(tmp_path, SeqRouter([]))
    target = tmp_path / "a.py"
    preamble = "from flask import Flask\napp = Flask(__name__)\n"
    old = preamble + before
    new = preamble + after
    target.write_text(old)
    diff = "".join(unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True), "a/a.py", "b/a.py",
    ))

    result = _run_required_tester(engine.git, diff, ["bandit"], lambda *args: None)

    assert result.checks["bandit"]["status"] == expected
    assert result.exit_code == (0 if expected == "passed" else 1)
    assert target.read_text() == old
    if expected == "failed":
        assert "B201" in result.checks["bandit"]["summary"]


def test_bandit_required_scan_failure_blocks_without_model_retry(tmp_path, monkeypatch):
    router = SeqRouter(['{"files_to_read":["a.py"],"plan":"change"}', _diff(), "APPROVED: ok"])
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"required_checks": ["bandit"]}})
    monkeypatch.setattr(
        "forgepath.core.tools.bandit_scan.run_bandit",
        lambda *args, **kwargs: {"status": "error", "summary": "Bandit is unavailable."},
    )
    result = orchestrate_diff_task("change", engine, no_branch=True)
    assert result.terminal_status == "required_checks_failed"
    assert result.test_results["checks"]["bandit"]["status"] == "error"
    assert sum(call["role"] == "coder" for call in router.calls) == 1
    assert (tmp_path / "a.py").read_text() == "print('hi')\n"


@pytest.mark.parametrize(("threshold", "retries"), [("high", False), ("medium", True)])
def test_bandit_severity_controls_bounded_repair(tmp_path, threshold, retries):
    pytest.importorskip("bandit")

    finding_diff = _diff().replace("+print('hello')", "+print('/tmp/forgepath-example')")
    responses = ['{"files_to_read":["a.py"],"plan":"change"}', finding_diff, "APPROVED"]
    if retries:
        responses.extend((_diff(), "APPROVED"))
    router = SeqRouter(responses)
    engine = _make_engine(tmp_path, router, roles_extra={
        "tester": {"required_checks": ["bandit"], "bandit_min_severity": threshold},
    })

    result = orchestrate_diff_task("change", engine, no_branch=True)

    assert result.outcome == "applied"
    assert result.test_results["checks"]["bandit"]["status"] == "passed"
    coder_calls = [call for call in router.calls if call["role"] == "coder"]
    assert len(coder_calls) == (2 if retries else 1)
    if retries:
        assert "B108" in coder_calls[-1]["messages"][-1]["content"]
    expected = "hello" if retries else "/tmp/forgepath-example"
    assert (tmp_path / "a.py").read_text() == f"print('{expected}')\n"


def test_evaluated_benchmark_and_live_are_attributed_to_coder(tmp_path, monkeypatch):
    from forgepath.core.router import ModelRouter
    from forgepath.core.state_db import StateDB

    class QualityRouter(SeqRouter):
        def __init__(self, responses):
            super().__init__(responses)
            self.state_db = db
            self.model_quality = quality

        record_candidate_quality = ModelRouter.record_candidate_quality

    from forgepath.core.model_quality import ModelQualityConfig

    db = StateDB(tmp_path / "state.sqlite")
    quality = ModelQualityConfig()
    monkeypatch.setenv("FORGEPATH_TASK_CLASS", "bug_fix")
    monkeypatch.setenv("FORGEPATH_QUALITY_SOURCE", "benchmark")
    router = QualityRouter(['{"files_to_read": ["a.py"], "plan": "change"}', _diff(), "APPROVED: ok"])
    engine = _make_engine(tmp_path, router)
    (tmp_path / "test_candidate.py").write_text(
        "from pathlib import Path\n\ndef test_output():\n    assert 'hello' in Path('a.py').read_text()\n"
    )
    monkeypatch.setenv("FORGEPATH_BENCHMARK_SUITE", "extended")
    result = orchestrate_diff_task("change", engine, dry_run=True)
    assert result.outcome == "dry_run"
    monkeypatch.delenv("FORGEPATH_BENCHMARK_SUITE")
    monkeypatch.delenv("FORGEPATH_QUALITY_SOURCE")
    router.responses = ['{"files_to_read": ["a.py"], "plan": "change"}', _diff(), "APPROVED: ok"]
    assert orchestrate_diff_task("change", engine, dry_run=True, enable_tester=True).outcome == "dry_run"
    assert [(row.source, row.samples) for row in db.load_model_quality("bug_fix", "diff")] == [
        ("benchmark", 1), ("live", 1),
    ]


def test_required_checks_overlap_for_independent_checks(tmp_path, monkeypatch):
    import subprocess
    import threading

    from forgepath.core.git_ops import GitRepo
    from forgepath.core.orchestrator import _run_required_tester

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("x = 1\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    started: list[str] = []
    release = threading.Event()
    lock = threading.Lock()

    class FakeTool:
        def __init__(self, name):
            self.name = name

        def run(self, **kwargs):
            with lock:
                started.append(self.name)
                both = len(started) >= 2
            if not both:
                assert release.wait(2), f"checks did not overlap: {started}"
            else:
                release.set()
            return {"status": "passed", "returncode": 0, "success": True, "summary": f"ok {self.name}"}

    def fake_create(repo_path, git_repo=None, **kwargs):
        return {
            "run_tests": FakeTool("run_tests"),
            "run_linter": FakeTool("run_linter"),
            "run_typecheck": FakeTool("run_typecheck"),
        }

    monkeypatch.setattr("forgepath.core.tools.builtin.create_builtin_tools", fake_create)
    events = []
    res = _run_required_tester(
        GitRepo(tmp_path),
        "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n",
        ["pytest", "ruff"],
        lambda *a: events.append(a),
    )
    assert len(started) == 2
    assert res.ran is True
    assert res.exit_code == 0
    # Result order preserved.
    assert list(res.checks.keys()) == ["pytest", "ruff"]
    assert all(v["status"] == "passed" for v in res.checks.values())


def test_required_checks_run_sequentially_when_marked_serial(tmp_path, monkeypatch):
    import subprocess
    import threading

    from forgepath.core import orchestrator
    from forgepath.core.git_ops import GitRepo

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("x = 1\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    active = 0
    max_active = 0
    order: list[str] = []
    lock = threading.Lock()

    class FakeTool:
        def __init__(self, name):
            self.name = name

        def run(self, **kwargs):
            nonlocal active, max_active
            with lock:
                active += 1
                max_active = max(max_active, active)
                order.append(self.name)
            threading.Event().wait(0.05)
            with lock:
                active -= 1
            return {"status": "passed", "returncode": 0, "success": True, "summary": f"ok {self.name}"}

    def fake_create(repo_path, git_repo=None, **kwargs):
        return {
            "run_tests": FakeTool("run_tests"),
            "run_linter": FakeTool("run_linter"),
        }

    monkeypatch.setattr("forgepath.core.tools.builtin.create_builtin_tools", fake_create)
    monkeypatch.setattr(orchestrator, "_SEQUENTIAL_ONLY_CHECKS", {"pytest"})
    res = orchestrator._run_required_tester(
        GitRepo(tmp_path),
        "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n",
        ["pytest", "ruff"],
        lambda *a: None,
    )
    assert res.exit_code == 0
    assert list(res.checks.keys()) == ["pytest", "ruff"]
    assert max_active == 1
    assert order == ["run_tests", "run_linter"]
