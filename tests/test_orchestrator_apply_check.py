import json
from pathlib import Path

import pytest

from forgepath.core.audit import AuditLog
from forgepath.core.config import AgentConfig
from forgepath.core.engine import ForgepathEngine
from forgepath.core.orchestrator import (
    _build_apply_context,
    _diff_path_headers,
    _extract_diff_paths,
    _fix_edit_imports,
    _validate_and_simulate_edits,
    orchestrate_diff_task,
)
from forgepath.core.router import ChatResponse, ProvidersUnavailableError


class SeqRouter:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append({"role": role, "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]})
        return ChatResponse(self.responses.pop(0) if self.responses else "", "mock", "mock")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        self.calls.append({"role": role, "messages": list(messages)})
        response = self.responses.pop(0) if self.responses else ""
        if isinstance(response, Exception):
            raise response
        return ChatResponse(response, "mock", "mock")


def _init_repo(tmp_path: Path):
    import subprocess
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "a.py").write_text("print('hi')\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.py"], cwd=tmp_path, check=True)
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


def _good_diff():
    return """```diff
--- a/a.py
+++ b/a.py
@@ -1 +1 @@
-print('hi')
+print('hello')
```"""


def _bad_diff():
    # wrong context line -> git apply --check fails
    return """```diff
--- a/a.py
+++ b/a.py
@@ -1 +1 @@
-print('WRONG')
+print('hello')
```"""


def _read_events(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_extract_diff_paths_multiple_and_dev_null():
    diff = """diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1 +1 @@
-a
+b
diff --git a/new.txt b/new.txt
new file mode 100644
--- /dev/null
+++ b/new.txt
@@ -0,0 +1 @@
+hi
diff --git a/old.txt b/old.txt
deleted file mode 100644
--- a/old.txt
+++ /dev/null
@@ -1 +0,0 @@
-bye
"""
    assert _extract_diff_paths(diff) == ["a.py", "new.txt"]


def test_extract_diff_paths_quoted_paths():
    diff = '''diff --git "a/path with spaces.py" "b/path with spaces.py"
--- "a/path with spaces.py"
+++ "b/path with spaces.py"
@@ -1 +1 @@
-a
+b
'''
    assert _extract_diff_paths(diff) == ["path with spaces.py"]


def test_apply_check_passes_dry_run_proceeds(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _good_diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "dry_run"
    assert result.diff and "+print('hello')" in result.diff
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 1


def test_planner_retries_router_rejection_and_malformed_plan(tmp_path):
    rejection = RuntimeError("INVALID_JSON")
    rejection.validation_exhausted = True
    router = SeqRouter([
        rejection,
        '{"files_to_read":"a.py","plan":"change"}',
        '{"files_to_read":["a.py"],"plan":"change"}',
        _good_diff(),
        "APPROVED",
    ])
    engine = _make_engine(tmp_path, router)
    engine.config.max_planner_retries = 2

    result = orchestrate_diff_task("change", engine, dry_run=True)

    assert result.outcome == "dry_run"
    assert [call["role"] for call in router.calls] == ["planner", "planner", "planner", "coder", "reviewer"]
    assert "INVALID_JSON" in router.calls[1]["messages"][-1]["content"]
    assert "files_to_read must be an array" in router.calls[2]["messages"][-1]["content"]
    assert router.calls[2]["messages"][:-1] == router.calls[0]["messages"]


def test_planner_retry_limit_stops_before_coder(tmp_path):
    router = SeqRouter(["not JSON", "{}"])
    engine = _make_engine(tmp_path, router)
    engine.config.max_planner_retries = 1

    result = orchestrate_diff_task("change", engine, dry_run=True)

    assert result.outcome == "error"
    assert result.diff is None
    assert [call["role"] for call in router.calls] == ["planner", "planner"]
    assert "Planner failed before coding (attempt 2/2)" in result.events[-1]["message"]


def test_planner_repair_can_be_disabled(tmp_path):
    router = SeqRouter(["not JSON"])
    engine = _make_engine(tmp_path, router)
    engine.config.max_planner_retries = 0
    assert orchestrate_diff_task("change", engine, dry_run=True).outcome == "error"
    assert [call["role"] for call in router.calls] == ["planner"]


def test_apply_check_fails_then_retry_succeeds(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _bad_diff(),   # coder attempt, fails check
        _good_diff(),  # coder fix attempt, passes
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    events = []
    result = orchestrate_diff_task("change", eng, dry_run=True, on_event=lambda t, m, d="": events.append((t, m, d)))
    assert result.outcome == "dry_run"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 2
    # Second coder call should include RETRY_APPLY_FAILED context
    second_msgs = coder_calls[1]["messages"]
    user_texts = [m["content"] for m in second_msgs if m.get("role") == "user"]
    assert any("patch failed" in t.lower() or "failed with error" in t.lower() for t in user_texts)
    assert any("fix" in t.lower() or "current file contents" in t.lower() for t in user_texts)
    assert any("patch check failed" in m.lower() for t, m, _ in events if t == "status")


def test_apply_check_all_attempts_fail_no_confirm_no_branch(tmp_path, monkeypatch):
    audit_path = tmp_path / "audit.jsonl"
    # Use a non-existing target path so 2.4 diff->edit fallback is ineligible.
    bad_missing = """```diff
--- a/missing.py
+++ b/missing.py
@@ -1 +1 @@
-print('WRONG')
+print('hello')
```"""
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        bad_missing,
        bad_missing,
        bad_missing,
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    calls = {"confirm": 0, "branch": 0}
    monkeypatch.setattr(eng, "_confirm_apply", lambda d: calls.__setitem__("confirm", calls["confirm"] + 1) or True)
    real_branch = eng.git.ensure_agent_branch
    def fake_branch(task, branch_name=None):
        calls["branch"] += 1
        return real_branch(task, branch_name=branch_name)
    monkeypatch.setattr(eng.git, "ensure_agent_branch", fake_branch)

    result = orchestrate_diff_task("change", eng, dry_run=False, no_branch=False, confirm=True)
    assert result.outcome == "error"
    assert calls["confirm"] == 0
    assert calls["branch"] == 0
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 3

    evs = _read_events(audit_path)
    check_evs = [e for e in evs if e.get("event_type") == "apply_check"]
    assert len(check_evs) == 3
    assert all(e.get("outcome") == "error" for e in check_evs)
    assert all(e.get("error_type") in {"patch_check_failed", "apply_context_mismatch", "empty_patch"} for e in check_evs)
    assert all(e.get("details", {}).get("failure_class") in {"patch_check_failed", "apply_context_mismatch", "empty_patch"} for e in check_evs)
    assert [e.get("details", {}).get("fix_attempt") for e in check_evs] == [1, 2, 3]
    assert all("missing.py" in (e.get("details", {}).get("diff_paths") or []) for e in check_evs)
    # No apply recorded (never reached apply)
    assert not [e for e in evs if e.get("event_type") == "apply"]


def test_reviewer_requests_change_then_new_diff_checked_and_fixed(tmp_path, monkeypatch):
    # first candidate: check passes but reviewer requests changes
    # second candidate after review feedback: fails check once, then fixed and approved
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _good_diff(),       # attempt 1 coder -> passes check
        "CHANGES: adjust it",
        _bad_diff(),        # attempt 2 coder (after review feedback) -> fails check
        _good_diff(),       # fix -> passes check
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=True, enable_reviewer=True, reviewer_retry=True)
    assert result.outcome == "dry_run"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 3
    reviewer_calls = [c for c in router.calls if c["role"] == "reviewer"]
    assert len(reviewer_calls) == 2
    # Ensure the review-feedback coder call included review feedback
    third_msgs = coder_calls[1]["messages"]
    assert any("review feedback" in (m.get("content") or "").lower() for m in third_msgs if m.get("role") == "user")
    # And the fix call included apply-failed context
    fourth_msgs = coder_calls[2]["messages"]
    assert any("failed with error" in (m.get("content") or "").lower() or "patch failed" in (m.get("content") or "").lower() for m in fourth_msgs if m.get("role") == "user")


def test_diff_content_failure_escalates_to_next_provider(tmp_path):
    audit_path = tmp_path / "audit.jsonl"

    class ProviderRouter:
        def __init__(self):
            self.calls = []

        def complete_messages(self, role, messages, temperature=0.1, role_hint=None, on_event=None, exclude_providers=None, **kwargs):
            exclude = set(exclude_providers or [])
            self.calls.append({"role": role, "messages": list(messages), "exclude": sorted(exclude)})
            if role == "planner":
                return ChatResponse('{"files_to_read":["a.py"],"plan":"change"}', "mock", "planner-m")
            if role == "coder":
                if "badprov" not in exclude:
                    return ChatResponse(_bad_diff(), "badprov", "bad-model")
                return ChatResponse(_good_diff(), "goodprov", "good-model")
            if role == "reviewer":
                return ChatResponse("APPROVED: ok", "mock", "reviewer-m")
            return ChatResponse("", "mock", "mock")

        def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
            return self.complete_messages(role, [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}], temperature=temperature, role_hint=role_hint, **kwargs)

    router = ProviderRouter()
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    eng.config.role_chains["coder"] = ["badprov", "goodprov"]
    eng.config.max_diff_attempts_per_provider = 3

    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "dry_run"
    assert result.diff and "print('hello')" in result.diff

    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 4  # 3 badprov failures + 1 goodprov success
    assert [c["exclude"] for c in coder_calls] == [[], [], [], ["badprov"]]
    # Clean context reset on escalation: 4th call should not include RETRY_APPLY_FAILED history
    fourth_contents = [m.get("content", "") for m in coder_calls[3]["messages"]]
    assert not any("failed with error" in c.lower() or "patch failed" in c.lower() for c in fourth_contents)

    evs = _read_events(audit_path)
    escalations = [e for e in evs if e.get("event_type") == "provider_escalation"]
    assert len(escalations) == 1
    d = escalations[0].get("details", {})
    assert d.get("provider") == "badprov"
    assert d.get("reason") in {"patch_check_failed", "apply_context_mismatch", "empty_patch"}
    assert d.get("failure_class") == d.get("reason")
    assert d.get("fallback_reason") == d.get("reason")
    assert d.get("escalated_to") == "goodprov"
    assert d.get("outcome") == "escalated"
    assert d.get("failure_count") == 3


def test_diff_content_failure_all_providers_exhausted(tmp_path):
    audit_path = tmp_path / "audit.jsonl"

    class ProviderRouter:
        def __init__(self):
            self.calls = []

        def complete_messages(self, role, messages, temperature=0.1, role_hint=None, on_event=None, exclude_providers=None, **kwargs):
            exclude = set(exclude_providers or [])
            self.calls.append({"role": role, "exclude": sorted(exclude)})
            if role == "planner":
                return ChatResponse('{"files_to_read":["a.py"],"plan":"change"}', "mock", "planner-m")
            if role == "coder":
                # Always return bad diff; edit mode will also fail JSON validation.
                if "p1" not in exclude:
                    return ChatResponse(_bad_diff(), "p1", "m1")
                if "p2" not in exclude:
                    return ChatResponse(_bad_diff(), "p2", "m2")
                return ChatResponse(_bad_diff(), "p3", "m3")
            return ChatResponse("APPROVED: ok", "mock", "reviewer-m")

        def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
            return self.complete_messages(role, [{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}], temperature=temperature, role_hint=role_hint, **kwargs)

    router = ProviderRouter()
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    eng.config.role_chains["coder"] = ["p1", "p2"]
    eng.config.max_diff_attempts_per_provider = 2

    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "error"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    # p1 fails twice -> escalate; p2 fails twice -> all excluded, then diff->edit fallback clears exclusions.
    assert [c["exclude"] for c in coder_calls[:4]] == [[], [], ["p1"], ["p1"]]
    assert any(c["exclude"] == [] for c in coder_calls[4:]), "expected exclusions cleared on fallback"
    evs = _read_events(audit_path)
    escalations = [e for e in evs if e.get("event_type") == "provider_escalation"]
    # p1 escalated in diff mode; edit-mode fallback may also escalate providers (fresh strategy, same chain).
    providers = [e.get("details", {}).get("provider") for e in escalations]
    assert "p1" in providers
    assert set(providers).issubset({"p1", "p2"})


@pytest.mark.parametrize(
    ("patch", "edit_can_route", "outcome", "fallback"),
    [
        (_bad_diff(), True, "dry_run", "fallback"),
        (_bad_diff(), False, "error", "fallback"),
        (_bad_diff().replace("a.py", "missing.py"), True, "error", "prevented"),
    ],
)
def test_diff_escalation_fallback_when_providers_are_unavailable(tmp_path, patch, edit_can_route, outcome, fallback):
    audit_path = tmp_path / "audit.jsonl"
    unavailable = ProvidersUnavailableError("remaining providers are in cooldown or rate-limited")
    calls = []

    class ProviderRouter:
        def complete_messages(self, role, messages, *, exclude_providers=None, output_kind=None, **kwargs):
            if role == "planner":
                return ChatResponse('{"files_to_read":["a.py"],"plan":"change"}', "planner", "planner")
            calls.append((set(exclude_providers or []), output_kind))
            if len(calls) == 1:
                return ChatResponse(patch, "p1", "m1")
            if len(calls) == 2 or not edit_can_route:
                raise unavailable
            if output_kind == "edit_json":
                edit = {"path": "a.py", "old_string": "print('hi')", "new_string": "print('hello')"}
                return ChatResponse(json.dumps({"edits": [edit]}), "p1", "m1")
            return ChatResponse('{"symbols":[]}', "p1", "m1")

    eng = _make_engine(tmp_path, ProviderRouter(), audit_log=AuditLog(audit_path))
    eng.config.role_chains["coder"] = ["p1", "p2"]
    eng.config.max_diff_attempts_per_provider = 1

    result = orchestrate_diff_task("change", eng, dry_run=True, enable_reviewer=False)

    assert result.outcome == outcome
    assert result.terminal_status == ("dry_run" if outcome == "dry_run" else "providers_unavailable")
    assert calls[:2] == [(set(), None), ({"p1"}, None)]
    if fallback == "fallback":
        assert calls[2:] == [(set(), None), (set(), "edit_json")]
    else:
        assert len(calls) == 2
    events = _read_events(audit_path)
    decisions = [event for event in events if event["event_type"] == "orchestrate_fallback"]
    assert len(decisions) == 1
    assert decisions[0]["outcome"] == fallback
    assert decisions[0]["details"]["trigger"] == "providers_unavailable"
    if fallback == "prevented":
        assert decisions[0]["details"]["fallback_prevented_reason"] == "non_localized_paths"
    assert events[-1]["details"]["terminal_status"] == result.terminal_status
    assert events[-1]["details"]["fallback_succeeded"] is (outcome == "dry_run")


def test_diff_content_failure_unknown_provider_no_escalation(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    bad_missing = """```diff
--- a/missing.py
+++ b/missing.py
@@ -1 +1 @@
-print('WRONG')
+print('hello')
```"""

    class ProviderRouter:
        def __init__(self):
            self.calls = []

        def complete_messages(self, role, messages, temperature=0.1, role_hint=None, on_event=None, exclude_providers=None, **kwargs):
            self.calls.append({"role": role, "exclude": sorted(set(exclude_providers or []))})
            if role == "planner":
                return ChatResponse('{"files_to_read":["a.py"],"plan":"change"}', "mock", "planner-m")
            if role == "coder":
                # provider_used not in configured coder chain; fallback ineligible (missing path)
                return ChatResponse(bad_missing, "unknown-prov", "m1")
            return ChatResponse("APPROVED: ok", "mock", "reviewer-m")

        def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
            return self.complete_messages(role, [{"role":"system","content":system_prompt},{"role":"user","content":user_prompt}], temperature=temperature, role_hint=role_hint, **kwargs)

    router = ProviderRouter()
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    eng.config.role_chains["coder"] = ["p1", "p2"]
    eng.config.max_diff_attempts_per_provider = 2

    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "error"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 2
    assert [c["exclude"] for c in coder_calls] == [[], []]
    evs = _read_events(audit_path)
    assert not [e for e in evs if e.get("event_type") == "provider_escalation"]


def test_terminal_status_not_masked_by_prior_reviewer_rejection(tmp_path):
    """Apply-check exhaustion after reviewer rejections must report apply error, not reviewer_rejected."""
    audit_path = tmp_path / "audit.jsonl"
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _good_diff(),   # attempt 1: passes check
        "CHANGES: fix scope",
        _bad_diff(),    # attempt 2: reviewer feedback applied, fails check
        _bad_diff(),    # fix 2
        _bad_diff(),    # fix 3 -> exhausted on last outer attempt
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    result = orchestrate_diff_task("change", eng, dry_run=True, enable_reviewer=True, reviewer_retry=True)
    assert result.outcome == "error"
    assert result.terminal_status == "error"
    assert result.terminal_status != "reviewer_rejected"
    evs = _read_events(audit_path)
    orch = [e for e in evs if e.get("event_type") == "orchestrate"]
    assert orch
    assert orch[-1]["details"]["terminal_status"] == "error"
    assert orch[-1]["details"]["review_approved"] is False
    assert orch[-1]["details"]["reviewer_feedback_count"] >= 1


def test_reviewer_retry_prompt_includes_task_and_context(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _good_diff(),
        "CHANGES: adjust naming",
        _good_diff(),
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("Rename parameter carefully", eng, dry_run=True, enable_reviewer=True, reviewer_retry=True)
    assert result.outcome == "dry_run"
    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 2
    retry_msgs = coder_calls[1]["messages"]
    user_texts = [m.get("content", "") for m in retry_msgs if m.get("role") == "user"]
    assert any("review feedback" in t.lower() for t in user_texts)
    assert any("rename parameter carefully" in t.lower() for t in user_texts)
    assert any("current file context" in t.lower() or "authoritative" in t.lower() for t in user_texts)
    assert any("Current proposed diff" in t and "Verify each review claim" in t for t in user_texts)


def test_fallback_prevented_reason_recorded(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    # Deletion diff with wrong context: apply_check fails, but /dev/null blocks fallback.
    bad_devnull_diff = """```diff
diff --git a/a.py b/a.py
deleted file mode 100644
--- a/a.py
+++ /dev/null
@@ -1,2 +0,0 @@
-def f():
-    return 999
```"""
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"delete"}',
        bad_devnull_diff,
        bad_devnull_diff,
        bad_devnull_diff,
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    result = orchestrate_diff_task("delete", eng, dry_run=True)
    assert result.outcome == "error"
    evs = _read_events(audit_path)
    prevented = [e for e in evs if e.get("event_type") == "orchestrate_fallback" and e.get("outcome") == "prevented"]
    assert prevented, "expected fallback_prevented audit event"
    d = prevented[-1].get("details", {})
    assert d.get("fallback_prevented_reason") == "devnull_or_new_file"
    assert d.get("failure_class") in {"patch_check_failed", "apply_context_mismatch", "empty_patch"}


def test_fallback_allowed_on_last_outer_attempt(tmp_path):
    """Single-file localized apply-check failure on last outer attempt should still be able to fallback to edit."""
    audit_path = tmp_path / "audit.jsonl"
    good_edit = '{"edits":[{"path":"a.py","old_string":"print(\'hi\')","new_string":"print(\'hello\')"}]}'
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _good_diff(),
        "CHANGES: still wrong scope",
        _good_diff(),
        "CHANGES: still wrong",
        _bad_diff(),   # attempt 3 fix 1
        _bad_diff(),   # attempt 3 fix 2
        _bad_diff(),   # attempt 3 fix 3 -> fallback should trigger
        "",            # edit-mode coverage planning (no symbols)
        good_edit,     # edit-mode coder
        "APPROVED: ok",
    ])
    eng = _make_engine(tmp_path, router, audit_log=AuditLog(audit_path))
    result = orchestrate_diff_task("change", eng, dry_run=True, enable_reviewer=True, reviewer_retry=True)
    assert result.outcome == "dry_run"
    evs = _read_events(audit_path)
    fallbacks = [e for e in evs if e.get("event_type") == "orchestrate_fallback"]
    assert any(e.get("outcome") == "fallback" for e in fallbacks)
    assert not any(e.get("outcome") == "prevented" and e.get("details", {}).get("fallback_prevented_reason") == "last_outer_attempt" for e in fallbacks)


def test_extract_diff_paths_no_b_prefix():
    diff = """--- app.py
+++ app.py
@@ -1 +1 @@
-a
+b
"""
    assert _extract_diff_paths(diff) == ["app.py"]


def test_extract_diff_paths_from_git_header_only():
    diff = """diff --git a/src/app.py b/src/app.py
index 111..222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1 +1 @@
-a
+b
"""
    assert _extract_diff_paths(diff) == ["src/app.py"]


def test_extract_diff_paths_quoted_b_prefix():
    diff = '''--- "a/app.py"
+++ "b/app.py"
@@ -1 +1 @@
-a
+b
'''
    assert _extract_diff_paths(diff) == ["app.py"]


def test_extract_diff_paths_mixed_headers_collect_valid_only():
    diff = """garbage
--- 
+++ app.py
@@ -1 +1 @@
-a
+b
"""
    # "+++ app.py" is valid; "--- " normalizes to empty and is ignored
    assert _extract_diff_paths(diff) == ["app.py"]


def test_diff_path_headers_truncated():
    diff = "\n".join([f"--- a/f{i}.py" for i in range(10)])
    headers = _diff_path_headers(diff, limit=8)
    assert len(headers) == 8
    assert headers[0] == "--- a/f0.py"


def test_extract_diff_paths_unparsed_headers_returns_empty():
    diff = """--- 
+++ 
@@ -1 +1 @@
-a
+b
"""
    assert _extract_diff_paths(diff) == []
    assert _diff_path_headers(diff) == ["--- ", "+++ "]


def test_extract_diff_paths_mixed_git_and_plain_prefers_valid():
    diff = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-a
+b
"""
    assert _extract_diff_paths(diff) == ["app.py"]


def test_generic_coder_exception_triggers_fallback_with_last_patch_failure(tmp_path):
    # 2 bad diffs produce last_patch_failure, next coder call raises generic Exception
    # -> fallback to edit (same eligibility rules as ProvidersUnavailableError path).
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        _bad_diff(),
        _bad_diff(),
        RuntimeError("transient coder error"),
        "",  # coverage planning response
        '{"edits":[{"path":"a.py","old_string":"print(\'hi\')\\n","new_string":"print(\'hello\')\\n"}]}',
        "APPROVED",
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "dry_run"
    assert result.diff and "+print('hello')" in result.diff


def test_generic_coder_exception_without_last_patch_failure_is_error(tmp_path):
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"change"}',
        RuntimeError("boom"),
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "error"


def test_generic_coder_exception_no_fallback_on_devnull(tmp_path):
    # Delete-file diff has /dev/null; even with last_patch_failure, fallback must be prevented.
    bad_delete = """```diff
--- a/a.py
+++ /dev/null
@@ -1 +0,0 @@
-print('WRONG')
```"""
    router = SeqRouter([
        '{"files_to_read":["a.py"],"plan":"delete file"}',
        bad_delete,
        bad_delete,
        bad_delete,
        RuntimeError("transient coder error"),
    ])
    eng = _make_engine(tmp_path, router)
    result = orchestrate_diff_task("change", eng, dry_run=True)
    assert result.outcome == "error"


def test_apply_check_retry_prompt_includes_hunk_lines_and_git_error_app_py(tmp_path):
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
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    bad_diff = """```diff
--- a/app.py
+++ b/app.py
@@ -1,6 +1,11 @@
-def greet(name: str) -> str:
-    return f"WRONG, {name}!"
+def format_message(name: str, kind: str) -> str:
+    return f"{kind}, {name}!"
+
+
+def greet(name: str) -> str:
+    return format_message(name, "Hello")
 
 
 def farewell(name: str) -> str:
-    return f"Goodbye, {name}!"
+    return format_message(name, "Goodbye")
```"""
    good_diff = """```diff
--- a/app.py
+++ b/app.py
@@ -1,6 +1,11 @@
-def greet(name: str) -> str:
-    return f"Hello, {name}!"
+def format_message(name: str, kind: str) -> str:
+    return f"{kind}, {name}!"
+
+
+def greet(name: str) -> str:
+    return format_message(name, "Hello")
 
 
 def farewell(name: str) -> str:
-    return f"Goodbye, {name}!"
+    return format_message(name, "Goodbye")
```"""
    router = SeqRouter([
        '{"files_to_read":["app.py"],"plan":"refactor"}',
        bad_diff,
        good_diff,
        "APPROVED",
    ])
    cfg = AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}, "reviewer": {"chain": ["p"]}},
    })
    eng = ForgepathEngine(tmp_path, router, config=cfg)
    result = orchestrate_diff_task("refactor app.py", eng, dry_run=True)
    assert result.outcome == "dry_run"
    assert result.diff
    # Corrected diff should pass git apply --check
    check = eng.git.apply_patch(result.diff, check_only=True)
    assert check.success, check.error or check.output

    coder_calls = [c for c in router.calls if c["role"] == "coder"]
    assert len(coder_calls) == 2
    retry_texts = [m.get("content", "") for m in coder_calls[1]["messages"] if m.get("role") == "user"]
    joined = "\n".join(retry_texts)
    assert "Git error" in joined
    assert "around failed hunk" in joined
    # Exact current file lines from app.py must be present
    assert 'def greet(name: str) -> str:' in joined
    assert 'return f"Hello, {name}!"' in joined
    assert "patch failed" in joined.lower() or "patch does not apply" in joined.lower() or "apply_context_mismatch" in joined.lower()


def test_apply_retry_includes_literal_source_for_each_failed_file(tmp_path):
    engine = _make_engine(tmp_path, SeqRouter([]))
    second = tmp_path / "a" / "other:part.py"
    second.parent.mkdir()
    second.write_text("def f():\n    return 'current code'\n")
    diff = "+++ b/a.py\n+++ b/a/other:part.py\n"
    errors = "error: patch failed: a.py:1\nerror: patch failed: a/other:part.py:2"

    context = _build_apply_context(engine, diff, error_text=errors)

    assert "Current file lines around failed hunk (a.py, lines 1–1, Git reported 1):\nprint('hi')" in context
    assert "Current file lines around failed hunk (a/other:part.py, lines 1–2, Git reported 2):\ndef f():\n    return 'current code'" in context


def test_ruff_import_repair_updates_the_same_candidate_that_is_applied(tmp_path):
    pytest.importorskip("ruff")
    engine = _make_engine(tmp_path, SeqRouter([]))
    edits = [{
        "path": "a.py", "old_string": "print('hi')",
        "new_string": "import os\nprint('hi')",
    }]
    diff = "--- a/a.py\n+++ b/a.py\n@@ -1 +1,2 @@\n+import os\n print('hi')\n"
    repaired, pending = _fix_edit_imports(engine, engine.git, diff, edits)
    assert "+import os\n+\n" in repaired
    ok, _, _, _, _, contents, _ = _validate_and_simulate_edits(pending, engine)
    assert ok
    assert contents["a.py"] == "import os\n\nprint('hi')\n"
    assert (tmp_path / "a.py").read_text() == "print('hi')\n"


def test_ruff_format_updates_edit_without_writing_worktree(tmp_path):
    pytest.importorskip("ruff")
    engine = _make_engine(tmp_path, SeqRouter([]))
    edits = [{"path": "a.py", "old_string": "print('hi')", "new_string": "print( 'hi' )"}]
    diff = "--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-print('hi')\n+print( 'hi' )\n"
    repaired, pending = _fix_edit_imports(engine, engine.git, diff, edits, fix_imports=False, format_edits=True)
    assert '+print("hi")' in repaired
    ok, _, _, _, _, contents, _ = _validate_and_simulate_edits(pending, engine)
    assert ok
    assert contents["a.py"] == 'print("hi")\n'
