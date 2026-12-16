import json
import sys
from pathlib import Path

import pytest

from forgepath.core import prompts
from forgepath.core.audit import AuditLog
from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.git_ops import GitRepo
from forgepath.core.orchestrator import (
    _prepare_tester_candidate,
    _simulate_diff_from_contents,
    orchestrate_diff_task,
)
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
        self.calls.append({"role": role, "messages": list(messages)})
        return ChatResponse(self.responses.pop(0) if self.responses else "", "mock", "mock")


def _init_repo(tmp_path: Path):
    import subprocess
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py", "b.txt"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)


def _make_engine(tmp_path: Path, router, *, audit_log=None, roles_extra=None):
    _init_repo(tmp_path)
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
    return ForgepathEngine(tmp_path, router, config=cfg, audit_log=audit_log)


def _read_events(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _edits_json(edits):
    return json.dumps({"edits": edits})


def test_edit_mode_preview_is_applicable_without_final_newline(temp_git_repo):
    (temp_git_repo / "README.md").write_bytes(b"hello")
    diff = _simulate_diff_from_contents({"README.md": "hello"}, {"README.md": "world"}, ["README.md"])
    assert diff.count("\\ No newline at end of file\n") == 2
    result = GitRepo(temp_git_repo).apply_patch(diff, check_only=True)
    assert result.success, result.error


@pytest.mark.parametrize("second_path", ["b.txt", "tiedosto välilyönnillä.txt"])
def test_multifile_edit_preview_applies_to_tester_copy(tmp_path, second_path):
    source = tmp_path / "source"
    source.mkdir()
    _init_repo(source)
    (source / second_path).write_text("hello\n", encoding="utf-8")
    before = {"a.py": "def f():\n    return 1\n", second_path: "hello\n"}
    after = {"a.py": "def f():\n    return 2\n", second_path: "goodbye\n"}

    patch = _simulate_diff_from_contents(before, after, list(before))
    copy_path = tmp_path / "test-copy"
    copy_path.mkdir()
    candidate = _prepare_tester_candidate(GitRepo(source), patch, str(copy_path))

    assert patch.count("diff --git ") == 2
    for name in before:
        assert (candidate.repo_path / name).read_text(encoding="utf-8") == after[name]
        assert (source / name).read_text(encoding="utf-8") == before[name]


def test_edit_mode_dry_run_dirty_tree_allowed_and_no_changes(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    # make tree dirty (uncommitted change) - dry-run preview should still work
    (tmp_path / "b.txt").write_text("dirty\n", encoding="utf-8")
    result = orchestrate_diff_task("change", eng, dry_run=True, edit_mode=True)
    assert result.outcome == "dry_run"
    assert result.diff and "+    return 2" in result.diff
    # file not actually modified by edit-mode apply; b.txt remains dirty user change
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 1\n"
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "dirty\n"


def test_edit_mode_apply_requires_clean_worktree(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    (tmp_path / "b.txt").write_text("dirty\n", encoding="utf-8")
    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=True, edit_mode=True)
    assert result.outcome == "error"
    assert "clean working tree" in (str(result.events) + " ".join(e.get("message", "") for e in result.events)).lower() or any(
        e.get("type") == "error" and "clean working tree" in e.get("message", "").lower() for e in result.events
    )
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 1\n"


def test_edit_mode_apply_success(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=True, edit_mode=True)
    assert result.outcome == "applied"
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 2\n"
    assert result.diff and "+    return 2" in result.diff


def test_edit_mode_confirm_reject_no_changes(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    eng._confirm_apply = lambda diff: False
    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=True, confirm=True, edit_mode=True)
    assert result.outcome == "rejected"
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 1\n"
    evs = _read_events(audit_path)
    apply_evs = [e for e in evs if e.get("event_type") == "apply"]
    assert apply_evs and apply_evs[-1].get("outcome") == "skipped"


def test_edit_mode_confirm_accept_applies_and_audits(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    eng._confirm_apply = lambda diff: True
    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=True, confirm=True, edit_mode=True)
    assert result.outcome == "applied"
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 2\n"
    evs = _read_events(audit_path)
    edit_apply = [e for e in evs if e.get("event_type") == "edit_apply"]
    assert edit_apply and edit_apply[-1].get("outcome") == "success"


def test_edit_mode_not_found_then_retry_succeeds(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 999", "new_string": "return 2"}]),
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    result = orchestrate_diff_task("change", eng, dry_run=True, edit_mode=True)
    assert result.outcome == "dry_run"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 3  # coverage + bad edit + retry
    assert any("edit failed" in (m.get("content") or "").lower() or "old_string_not_found" in (m.get("content") or "").lower() for m in coder_calls[2]["messages"] if m.get("role") == "user")
    evs = _read_events(audit_path)
    checks = [e for e in evs if e.get("event_type") == "edit_check"]
    assert checks and checks[0].get("details", {}).get("reason") == "old_string_not_found"
    assert "return 999" in (checks[0].get("details", {}).get("failed_old_string") or "")
    assert isinstance(checks[0].get("details", {}).get("near_match_found"), bool)


def test_edit_mode_not_unique_fails_validation(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["b.txt"],"plan":"change"}',
        "FILES:\n- b.txt: change",
        _edits_json([{"path": "b.txt", "old_string": "l", "new_string": "L"}]),  # 'hello' has 2 l's
        _edits_json([{"path": "b.txt", "old_string": "l", "new_string": "L"}]),
        _edits_json([{"path": "b.txt", "old_string": "l", "new_string": "L"}]),
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=True, edit_mode=True)
    assert result.outcome == "error"


def test_edit_mode_multiple_edits_same_file_chained(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([
            {"path": "a.py", "old_string": "return 1", "new_string": "return 2"},
            {"path": "a.py", "old_string": "return 2", "new_string": "return 3"},
        ]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=True, edit_mode=True)
    assert result.outcome == "applied"
    assert "return 3" in (tmp_path / "a.py").read_text(encoding="utf-8")


def test_edit_mode_apply_failure_rolls_back(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    router = SeqRouter([
        '{"files_to_read":["a.py","b.txt"],"plan":"change"}',
        "FILES:\n- a.py: return\n- b.txt: return",
        _edits_json([
            {"path": "a.py", "old_string": "return 1", "new_string": "return 2"},
            {"path": "b.txt", "old_string": "hello", "new_string": "world"},
        ]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))

    def confirm_and_tamper(diff):
        # mutate b.txt after validation/confirm but before transactional apply
        (tmp_path / "b.txt").write_text("tampered\n", encoding="utf-8")
        return True

    eng._confirm_apply = confirm_and_tamper
    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=True, confirm=True, edit_mode=True)
    assert result.outcome == "error"
    # rollback should restore tracked files to pre-apply state
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 1\n"
    # b.txt was modified to tampered (tracked) and rollback should revert it too
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "hello\n"
    evs = _read_events(audit_path)
    edit_apply = [e for e in evs if e.get("event_type") == "edit_apply"]
    assert edit_apply and edit_apply[-1].get("outcome") == "error" and edit_apply[-1].get("error_type") == "edit_apply_failed"


def test_parse_coverage_plan_allows_task_context_symbols():
    from forgepath.core.orchestrator import _parse_coverage_plan

    file_ctx = "def greet(name):\n    return f'Hello, {name}!'\n"
    # format_message not in file yet, but present in task/plan extra context
    symbols, notes = _parse_coverage_plan(
        "- app.py: format_message, greet\n",
        file_context=file_ctx,
        extra_context="Refactor app.py: add a helper function format_message(name: str, kind: str) -> str",
    )
    assert "format_message" in symbols
    assert "greet" in symbols
    assert notes == []
    symbols2, notes2 = _parse_coverage_plan("- app.py: update callers\n", file_context=file_ctx)
    assert symbols2 == []
    assert notes2 == ["update callers"]


def test_coverage_plan_ignores_annotation_prose():
    from forgepath.core.orchestrator import _missing_coverage_symbols, _parse_coverage_plan

    signature = "def farewell(name: str) -> str:"
    symbols, notes = _parse_coverage_plan(
        "- app.py: farewell, return, return annotation, import Optional, Named, Alias",
        file_context=(
            "=== app.py ===\n"
            "   1 | from somewhere import Real as Alias\n"
            "   2 | class Named: pass\n"
            "   3 | # Update return annotation\n"
            f"   4 | {signature}\n"
            "   5 |     return name"
        ),
        extra_context="Import Optional from typing and use Optional[str] as the return annotation of farewell.",
    )
    assert symbols == ["farewell", "Optional", "Named", "Alias"]
    assert notes == ["return annotation"]
    assert _missing_coverage_symbols(symbols[:2], [{
        "old_string": signature,
        "new_string": signature.replace("-> str", "-> Optional[str]"),
    }]) == []
    assert _missing_coverage_symbols(symbols[:2], [{
        "old_string": signature,
        "new_string": signature,
    }]) == ["Optional"]


def test_near_match_hint_tolerates_quotes_and_blank_lines():
    from forgepath.core.orchestrator import _find_near_match_hint

    file_text = (
        "def greet(name: str) -> str:\n"
        "    return f\"Hello, {name}!\"\n\n"
        "def farewell(name: str) -> str:\n"
        "    return f\"Goodbye, {name}!\"\n"
        "    \n"
        "def shout(name: str) -> str:\n"
        "    return name.upper()\n"
    )
    old = (
        "def greet(name: str) -> str:\n"
        "    return f\"Hello, {name}!\"\n\n\n"
        "def farewell(name: str) -> str:\n"
        "    return f\"Goodbye, {name}!\"\n\n\n"
        "def shout(name: str) -> str:\n"
        "    return name.upper()"
    )
    hint = _find_near_match_hint(file_text, old)
    assert "Near-match diagnostic" in hint
    assert "100%" in hint
    assert "RECOMMENDED_OLD_STRING" in hint

    test_text = (
        "def test_shout():\n"
        "    assert shout(\"Ada\") == \"ADA\"\n"
        "    assert shout(\"hello\") == \"HELLO\"\n"
    )
    old2 = (
        "def test_shout():\n"
        "    assert shout('Ada') == 'ADA'\n"
        "    assert shout('hello') == 'HELLO'"
    )
    hint2 = _find_near_match_hint(test_text, old2)
    assert "Near-match diagnostic" in hint2
    assert "100%" in hint2


def test_empty_old_string_prepend_simulates(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"add import"}',
        "FILES:\n- a.py: import",
        _edits_json([{"path": "a.py", "old_string": "", "new_string": "from typing import Optional\n"}]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("add import", eng, dry_run=True, edit_mode=True)
    assert result.outcome == "dry_run"
    assert result.diff and "from typing import Optional" in result.diff


def test_auto_anchor_repair_on_quote_mismatch(tmp_path):
    # File has double quotes; model sends single quotes -> 100% normalized match should auto-repair.
    (tmp_path / "test_app.py").write_text(
        "from app import shout\n\n\ndef test_shout():\n    assert shout(\"Ada\") == \"ADA\"\n",
        encoding="utf-8",
    )
    router = SeqRouter([
        '{"files_to_read":["test_app.py"],"plan":"update"}',
        "FILES:\n- test_app.py: test_shout",
        _edits_json([{
            "path": "test_app.py",
            "old_string": "def test_shout():\n    assert shout('Ada') == 'ADA'",
            "new_string": "def test_shout():\n    assert shout(\"Ada\") == \"ADA\"\n    assert shout(\"hello\") == \"HELLO\"",
        }]),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("update", eng, dry_run=True, edit_mode=True)
    assert result.outcome == "dry_run"
    assert result.diff and "hello" in result.diff


@pytest.mark.parametrize("tester_outcome", [None, "unavailable", "repaired"])
def test_diff_fallback_to_edit_on_patch_check_failure(tmp_path, monkeypatch, tester_outcome):
    bad_diff = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,2 +1,2 @@
-def f():
-    return 999
+def f():
+    return 2
"""
    audit_path = tmp_path / "audit.jsonl"
    responses = [
        '{"files_to_read":["a.py"],"plan":"change"}',
        bad_diff,
        bad_diff,
        bad_diff,
        "FILES:\n- a.py: f, return",  # coverage planning after fallback
        _edits_json([{"path": "a.py", "old_string": "def f():\n    return 1", "new_string": "def f():\n    return 2"}]),
        "APPROVED: ok",
    ]
    if tester_outcome == "repaired":
        responses.extend([
            _edits_json([{"path": "a.py", "old_string": "def f():\n    return 1", "new_string": "def f():\n    return 3"}]),
            "APPROVED: ok",
        ])
    router = SeqRouter(responses)
    roles_extra = None
    if tester_outcome:
        from forgepath.core.tools import builtin

        roles_extra = {"tester": {"required_checks": ["ruff"]}}

        def run_check(command, *, cwd, timeout, shell):
            assert command == [sys.executable, "-m", "ruff", "check", "."]
            source = (cwd / "a.py").read_text()
            if tester_outcome == "unavailable":
                assert source == "def f():\n    return 2\n"
                return ExecResult(False, "", "No module named ruff", 1)
            if source == "def f():\n    return 2\n":
                return ExecResult(False, "Lint failure", "", 1)
            assert source == "def f():\n    return 3\n"
            return ExecResult(True, "", "", 0)

        monkeypatch.setattr(builtin, "run_subprocess", run_check)

    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path), roles_extra=roles_extra)
    result = orchestrate_diff_task("change", eng, dry_run=True, edit_mode=False)
    edit_messages = next(
        call["messages"] for call in router.calls
        if call["role"] == "coder" and call["messages"][0]["content"] == prompts.SYSTEM_CODER_EDIT
    )
    assert "Return ONLY the JSON object" in edit_messages[1]["content"]
    assert "Return only the diff block" not in edit_messages[1]["content"]
    if tester_outcome == "unavailable":
        assert result.outcome == "error"
        assert result.terminal_status == "required_checks_failed"
        checks = result.test_results.checks if hasattr(result.test_results, "checks") else result.test_results["checks"]
        assert checks["ruff"]["status"] == "unavailable"
    else:
        assert result.outcome == "dry_run"
    if tester_outcome == "repaired":
        assert result.diff and "return 3" in result.diff
        repair = [call for call in router.calls if call["role"] == "coder"][-1]["messages"][-1]["content"]
        assert "Lint failure" in repair
        assert "Return only the complete edit JSON object." in repair
    else:
        assert result.diff and "return 2" in result.diff

    evs = _read_events(audit_path)
    fallback_evs = [e for e in evs if e.get("event_type") == "orchestrate_fallback"]
    assert len(fallback_evs) == 1
    assert fallback_evs[0].get("details", {}).get("reason") in {"patch_check_failed", "apply_context_mismatch"}
    orch_evs = [e for e in evs if e.get("event_type") == "orchestrate"]
    assert orch_evs
    details = orch_evs[-1].get("details", {})
    assert details.get("fallback_used") is True
    assert details.get("fallback_succeeded") is (tester_outcome != "unavailable")
    assert details.get("fallback_reason") in {"patch_check_failed", "apply_context_mismatch", "empty_patch"}


def test_diff_fallback_not_used_for_devnull_diff(tmp_path):
    # Deletion diff with wrong context: apply_check fails, but /dev/null blocks fallback.
    bad_diff = """diff --git a/a.py b/a.py
deleted file mode 100644
--- a/a.py
+++ /dev/null
@@ -1,2 +0,0 @@
-def f():
-    return 999
"""
    audit_path = tmp_path / "audit.jsonl"
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"delete"}',
        bad_diff,
        bad_diff,
        bad_diff,
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    result = orchestrate_diff_task("delete", eng, dry_run=True, edit_mode=False)
    assert result.outcome == "error"
    evs = _read_events(audit_path)
    fallback_evs = [e for e in evs if e.get("event_type") == "orchestrate_fallback"]
    assert not [e for e in fallback_evs if e.get("outcome") != "prevented"]
    assert any(e.get("outcome") == "prevented" and e.get("details", {}).get("fallback_prevented_reason") == "devnull_or_new_file" for e in fallback_evs)


def test_edit_mode_content_failure_escalates_to_next_provider(tmp_path):
    audit_path = tmp_path / "audit.jsonl"

    class ProviderRouter:
        def __init__(self):
            self.calls = []

        def complete_messages(self, role, messages, temperature=0.1, role_hint=None, on_event=None, exclude_providers=None, needs=None, validator=None, output_kind="text", guard_schema=None, **kwargs):
            exclude = set(exclude_providers or [])
            self.calls.append({"role": role, "exclude": sorted(exclude), "messages": list(messages)})
            if role == "planner":
                return ChatResponse('{"files_to_read":["a.py"],"plan":"change"}', "mock", "planner-m")
            if role == "coder":
                if "badprov" not in exclude:
                    return ChatResponse("not json", "badprov", "bad-model")
                return ChatResponse(_edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]), "goodprov", "good-model")
            if role == "reviewer":
                return ChatResponse("APPROVED: ok", "mock", "reviewer-m")
            return ChatResponse("", "mock", "mock")

        def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
            return self.complete_messages(role, [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}], temperature=temperature, role_hint=role_hint, **kwargs)

    router = ProviderRouter()
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    eng.config.role_chains["coder"] = ["badprov", "goodprov"]
    eng.config.max_diff_attempts_per_provider = 3

    result = orchestrate_diff_task("change", eng, dry_run=True, edit_mode=True)
    assert result.outcome == "dry_run"
    assert result.diff and "return 2" in result.diff

    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    # 1 coverage planning + 3 badprov failures + 1 goodprov success
    edit_calls = [c for c in coder_calls if not any("List all files and symbols" in (m.get("content") or "") for m in c["messages"])]
    assert len(edit_calls) == 4
    assert [c["exclude"] for c in edit_calls] == [[], [], [], ["badprov"]]
    escalated_contents = [m.get("content", "") for m in edit_calls[3]["messages"]]
    assert not any("not valid edit json" in c.lower() for c in escalated_contents)

    evs = _read_events(audit_path)
    escalations = [e for e in evs if e.get("event_type") == "provider_escalation"]
    assert len(escalations) == 1
    d = escalations[0].get("details", {})
    assert d.get("provider") == "badprov"
    assert d.get("escalated_to") == "goodprov"
    assert d.get("outcome") == "escalated"
    assert d.get("failure_class")


def test_edit_mode_missing_edits_vs_coverage_missing_acceptance(tmp_path):
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text(
        "def greet(name: str) -> str:\n"
        "    return f\"Hello, {name}!\"\n"
        "\n"
        "\n"
        "def farewell(name: str) -> str:\n"
        "    return f\"Goodbye, {name}!\"\n",
        encoding="utf-8",
    )
    (tmp_path / "test_app.py").write_text(
        "from app import farewell, greet\n\n"
        "def test_greet():\n"
        "    assert greet('World') == 'Hello, World!'\n\n"
        "def test_farewell():\n"
        "    assert farewell('World') == 'Goodbye, World!'\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "app.py", "test_app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    raw_form = '{"plan":"add format_message and update callers"}'  # valid JSON object but missing top-level edits
    # Valid JSON/edits structure, but incomplete: misses format_message definition and farewell update.
    valid_but_incomplete = _edits_json([
        {
            "path": "app.py",
            "old_string": "def greet(name: str) -> str:\n    return f\"Hello, {name}!\"",
            "new_string": "def greet(name: str) -> str:\n    return \"Hello, \" + name + \"!\"",
        }
    ])
    complete = _edits_json([
        {
            "path": "app.py",
            "old_string": "def greet(name: str) -> str:\n    return f\"Hello, {name}!\"\n\n\ndef farewell(name: str) -> str:\n    return f\"Goodbye, {name}!\"",
            "new_string": (
                "def format_message(name: str, kind: str) -> str:\n"
                "    return f\"{kind}, {name}!\"\n\n\n"
                "def greet(name: str) -> str:\n"
                "    return format_message(name, \"Hello\")\n\n\n"
                "def farewell(name: str) -> str:\n"
                "    return format_message(name, \"Goodbye\")"
            ),
        }
    ])

    router = SeqRouter([
        '{"files_to_read":["app.py","test_app.py"],"plan":"refactor"}',
        "FILES:\n- app.py: format_message, greet, farewell, preserve behavior",
        raw_form,
        valid_but_incomplete,
        complete,
        "APPROVED",
    ])
    cfg = AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}, "reviewer": {"chain": ["p"]}},
    })
    eng = ForgepathEngine(tmp_path, router, config=cfg)
    result = orchestrate_diff_task(
        "Refactor app.py: add format_message and update greet/farewell to use it",
        eng,
        dry_run=True,
        edit_mode=True,
    )
    assert result.outcome == "dry_run"

    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    # coverage + raw_form + incomplete + complete
    assert len(coder_calls) == 4
    first_edit = coder_calls[1]["messages"]
    assert first_edit[0] == {"role": "system", "content": prompts.SYSTEM_CODER_EDIT}
    assert all(message["role"] != "assistant" for message in first_edit)
    assert any("Coverage checklist" in message["content"] for message in first_edit)
    assert all("preserve behavior" not in message["content"] for message in first_edit)
    reviewer = next(call for call in router.calls if call["role"] == "reviewer")
    assert any("def format_message" in message["content"] for message in reviewer["messages"])
    assert any('["preserve behavior"]' in message["content"] for message in reviewer["messages"])

    missing_prompt_msgs = [m.get("content", "") for m in coder_calls[2]["messages"] if m.get("role") == "user"]
    missing_prompt = "\n".join(missing_prompt_msgs)
    assert "missing the required `edits` structure" in missing_prompt.lower() or "top-level key \"edits\"" in missing_prompt
    assert '"edits"' in missing_prompt
    assert "missing_edits_key" in missing_prompt
    assert '{{"edits"' not in missing_prompt

    coverage_prompt_msgs = [m.get("content", "") for m in coder_calls[3]["messages"] if m.get("role") == "user"]
    coverage_prompt = "\n".join(coverage_prompt_msgs)
    assert "coverage check failed" in coverage_prompt.lower()
    assert "format_message" in coverage_prompt
    assert "definition" in coverage_prompt.lower()
    assert "caller" in coverage_prompt.lower() or "usages" in coverage_prompt.lower()

    # final result should be semantically correct for task 06
    # dry-run does not write file; verify simulated diff contains expected refactor
    assert "def format_message(name: str, kind: str) -> str:" in (result.diff or "")
    assert "return format_message(name, \"Hello\")" in (result.diff or "")
    assert "return format_message(name, \"Goodbye\")" in (result.diff or "")


def test_direct_edit_mode_honors_required_bandit(tmp_path, monkeypatch):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: return",
        _edits_json([{"path": "a.py", "old_string": "return 1", "new_string": "return 2"}]),
        "APPROVED: ok",
    ])
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"required_checks": ["bandit"]}})
    monkeypatch.setattr(
        "forgepath.core.tools.bandit_scan.run_bandit",
        lambda *args, **kwargs: {"status": "error", "summary": "Bandit is unavailable."},
    )
    result = orchestrate_diff_task("change", engine, no_branch=True, edit_mode=True)

    assert result.terminal_status == "required_checks_failed"
    checks = result.test_results.checks if hasattr(result.test_results, "checks") else result.test_results["checks"]
    assert checks["bandit"]["status"] == "error"
    assert (tmp_path / "a.py").read_text() == "def f():\n    return 1\n"


@pytest.mark.parametrize("preprocess_fails", [False, True])
def test_ruff_preprocessing_shares_one_candidate_with_checks_reviewer_and_apply(tmp_path, monkeypatch, preprocess_fails):
    import subprocess

    pytest.importorskip("ruff")
    unformatted = "from typing import Optional\ndef f() -> Optional[int]:\n    return( 2 )"
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: f, return",
        _edits_json([{"path": "a.py", "old_string": "def f():\n    return 1",
                      "new_string": unformatted},
                     {"path": "test_app.py", "old_string": "import os", "new_string": "import io"},
                     {"path": "test_app.py", "old_string": "import io", "new_string": "import os"}]),
        "APPROVED: ok",
    ])
    audit_path = tmp_path / "audit.jsonl"
    engine = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path), roles_extra={"tester": {
        "required_checks": ["ruff", "pytest"], "ruff_fix_imports": True, "ruff_format_edits": True,
    }})
    unchanged_test = "import sys\nimport os\n"
    (tmp_path / "test_app.py").write_text(unchanged_test)
    subprocess.run(["git", "add", "test_app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "add test fixture"], cwd=tmp_path, check=True, capture_output=True)
    seen = []

    def check(command, *, cwd, timeout, shell):
        assert (cwd / "test_app.py").read_text() == unchanged_test
        assert "--fix" not in command and "--fix-only" not in command
        seen.append((command[2], (cwd / "a.py").read_text()))
        return ExecResult(True, "", "", 0)

    monkeypatch.setattr("forgepath.core.tools.builtin.run_subprocess", check)
    if preprocess_fails:
        monkeypatch.setattr(
            "forgepath.core.tools.exec.run_subprocess",
            lambda *args, **kwargs: ExecResult(False, "", "preprocessing failed", 2),
        )
    result = orchestrate_diff_task("change", engine, no_branch=True, edit_mode=True)
    expected = unformatted + "\n" if preprocess_fails else "from typing import Optional\n\n\ndef f() -> Optional[int]:\n    return 2\n"
    assert result.outcome == "applied"
    # Checks run in isolated candidates and may execute in parallel; order is not required.
    assert sorted(seen) == sorted([("ruff", expected), ("pytest", expected)])
    expected_diff_line = "+    return( 2 )" if preprocess_fails else "+    return 2"
    assert expected_diff_line in router.calls[-1]["messages"][1]["content"]
    assert (tmp_path / "a.py").read_text() == expected
    assert "test_app.py" not in result.diff
    assert (tmp_path / "test_app.py").read_text() == unchanged_test
    ruff_events = [event for event in _read_events(audit_path) if event["event_type"] == "ruff_preprocess"]
    assert len(ruff_events) == 1
    assert ruff_events[0]["outcome"] == ("error" if preprocess_fails else "changed")
    assert ruff_events[0]["details"] == {"fix_imports": True, "format_edits": True}


@pytest.mark.parametrize(("replacement", "status"), [
    ("return 2", "passed"),
    ("return( 2 )", "failed"),
])
def test_direct_edit_mode_can_require_read_only_ruff_format_check(tmp_path, replacement, status):
    pytest.importorskip("ruff")
    edits = _edits_json([{"path": "a.py", "old_string": "def f():\n    return 1", "new_string": f"def f():\n    {replacement}"}])
    router = SeqRouter(['{"files_to_read":["a.py"],"plan":"change"}', "FILES:\n- a.py: f", *([edits] * 3)])
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"required_checks": ["ruff-format"]}})

    result = orchestrate_diff_task("change", engine, dry_run=True, edit_mode=True, enable_reviewer=False)

    assert (tmp_path / "a.py").read_text() == "def f():\n    return 1\n"
    checks = result.test_results.checks if hasattr(result.test_results, "checks") else result.test_results["checks"]
    assert checks["ruff-format"]["status"] == status
    assert result.diff and f"+    {replacement}" in result.diff
    if status == "failed":
        assert result.terminal_status == "required_checks_failed"
        summary = checks["ruff-format"]["summary"]
        assert "reformat" in summary.lower()
        assert "a.py" in summary
    else:
        assert result.outcome == "dry_run"


@pytest.mark.parametrize("check_status", ["failed", "unavailable"])
def test_diff_fallback_after_required_checks(tmp_path, monkeypatch, check_status):
    diff = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2
"""
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        *([diff, "APPROVED: ok"] * 3),
        "FILES:\n- a.py: f, return",
        _edits_json([{"path": "a.py", "old_string": "def f():\n    return 1", "new_string": "def f():\n    return 3"}]),
        "APPROVED: ok",
    ])
    audit_path = tmp_path / "audit.jsonl"
    engine = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path),
                          roles_extra={"tester": {"required_checks": ["ruff"]}})
    seen = []

    def check(command, *, cwd, timeout, shell):
        source = (cwd / "a.py").read_text()
        seen.append(source)
        if check_status == "unavailable":
            return ExecResult(False, "", "No module named ruff", 1)
        if "return 2" in source:
            return ExecResult(False, "Lint failure", "", 1)
        return ExecResult(True, "", "", 0)

    monkeypatch.setattr("forgepath.core.tools.builtin.run_subprocess", check)
    result = orchestrate_diff_task("change", engine, dry_run=True)
    fallbacks = [event for event in _read_events(audit_path) if event["event_type"] == "orchestrate_fallback"]
    if check_status == "unavailable":
        assert result.terminal_status == "required_checks_failed"
        assert len(seen) == 1
        assert fallbacks == []
    else:
        assert result.outcome == "dry_run"
        assert result.diff and "return 3" in result.diff
        assert len(seen) == 4
        assert len(fallbacks) == 1
        assert fallbacks[0]["details"]["reason"] == "required_checks_failed"
        feedback = [call for call in router.calls if call["role"] == "coder"][-1]["messages"][-1]["content"]
        assert "Lint failure" in feedback
        assert "Return only the complete edit JSON object." in feedback


def test_tester_model_reviews_local_result(tmp_path, monkeypatch):
    from forgepath.core.roles import TestResults

    edits = _edits_json([{"path": "a.py", "old_string": "def f():\n    return 1", "new_string": "def f():\n    return 2"}])
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        "FILES:\n- a.py: f",
        edits,
        "Add a regression test.",
    ])
    engine = _make_engine(tmp_path, router, roles_extra={"tester": {"chain": ["p"]}})
    monkeypatch.setattr(
        "forgepath.core.orchestrator._run_tester",
        lambda *args, **kwargs: TestResults(ran=True, exit_code=0, summary="1 passed"),
    )
    result = orchestrate_diff_task(
        "change", engine, dry_run=True, edit_mode=True,
        enable_reviewer=False, enable_tester=True, tester_model=True,
    )
    assert result.outcome == "dry_run"
    tester, = [call for call in router.calls if call["role"] == "tester"]
    assert tester["messages"][-1]["content"] == "1 passed"
