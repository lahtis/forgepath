import json
from pathlib import Path

from forgepath.core.audit import AuditEvent, AuditLog, now_iso
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ModelRouter
from forgepath.core.tools import ToolRegistry


def _read_events(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_audit_disabled_writes_nothing(tmp_path):
    log = AuditLog(None)
    evt = AuditEvent(timestamp=now_iso(), request_id="r1", event_type="tool_call", tool="x", outcome="success")
    log.record(evt)
    # No audit file should be created anywhere under tmp_path
    assert list(tmp_path.rglob("*.jsonl")) == []


def test_audit_successful_tool_call(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    audit = AuditLog(audit_path)
    reg = ToolRegistry(repo_path=tmp_path, audit_log=audit)
    reg.register_func(lambda x: {"ok": x, "status": "ok"}, name="echo_tool", description="echo")
    out = reg.execute("echo_tool", {"x": 1})
    assert out["ok"] == 1
    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["event_type"] == "tool_call"
    assert e["tool"] == "echo_tool"
    assert e["outcome"] == "success"
    assert isinstance(e.get("duration_ms"), int)
    assert e["duration_ms"] >= 0
    assert e.get("error_type") is None


def test_audit_blocked_by_validation(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    audit = AuditLog(audit_path)
    reg = ToolRegistry(repo_path=tmp_path, audit_log=audit)
    reg.register_func(lambda path: path, name="read_file", description="read")
    # path escaping repo should be blocked by centralized validation
    try:
        reg.execute("read_file", {"path": "../outside.txt"})
        raise AssertionError("expected validation error")
    except Exception:
        pass
    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["tool"] == "read_file"
    assert e["outcome"] == "blocked"
    assert e.get("error_type") in {"validation", "ToolValidationError", "ValueError"}
    assert isinstance(e.get("duration_ms"), int)


def test_audit_error_in_tool(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    audit = AuditLog(audit_path)
    reg = ToolRegistry(repo_path=tmp_path, audit_log=audit)

    def boom():
        raise RuntimeError("boom")

    reg.register_func(boom, name="boom_tool", description="boom")
    try:
        reg.execute("boom_tool", {})
        raise AssertionError("expected exception")
    except RuntimeError:
        pass
    events = _read_events(audit_path)
    assert len(events) == 1
    e = events[0]
    assert e["tool"] == "boom_tool"
    assert e["outcome"] == "error"
    assert e.get("error_type") == "RuntimeError"
    assert isinstance(e.get("duration_ms"), int)


def test_audit_apply_and_branch(tmp_path):
    # Integration-style check via engine audit helper (records same event schema/fields used by engine/orchestrator paths)
    audit_path = tmp_path / "audit.jsonl"
    audit = AuditLog(audit_path)
    engine = ForgepathEngine(tmp_path, ModelRouter(role_chains={}), audit_log=audit)
    engine._audit("branch", "success", tool="git_checkout", args_summary="{branch='agent/test'}", details={"branch": "agent/test"}, duration_ms=12)
    engine._audit("apply", "error", tool="git_apply", args_summary="{diff_bytes=123}", details={"error": "patch failed"}, error_type="git_apply_failed", duration_ms=34)
    events = _read_events(audit_path)
    assert len(events) == 2
    assert events[0]["event_type"] == "branch"
    assert events[0]["outcome"] == "success"
    assert events[0].get("duration_ms") == 12
    assert events[1]["event_type"] == "apply"
    assert events[1]["outcome"] == "error"
    assert events[1].get("error_type") == "git_apply_failed"
    assert events[1].get("duration_ms") == 34


def test_audit_no_secrets_in_args_summary(tmp_path):
    audit_path = tmp_path / "audit.jsonl"
    audit = AuditLog(audit_path)
    reg = ToolRegistry(repo_path=tmp_path, audit_log=audit)

    # Sensitive key redaction (generic path)
    reg.register_func(lambda **kwargs: kwargs.get("q"), name="web_search", description="search")
    reg.execute("web_search", {"api_key": "SECRET123", "q": "hello"})

    # Tool-aware path for run_shell: command kept (bounded), other sensitive keys must not leak
    reg.register_func(lambda **kwargs: kwargs.get("command"), name="run_shell", description="shell")
    reg.execute("run_shell", {"command": "echo hello", "authorization": "Bearer SECRET123"})

    # write_file content must not be included
    reg.register_func(lambda **kwargs: None, name="write_file", description="write")
    reg.execute("write_file", {"path": "a.txt", "content": "SECRET123 should not appear"})

    raw = audit_path.read_text(encoding="utf-8")
    assert "SECRET123 should not appear" not in raw
    events = _read_events(audit_path)
    summaries = "\n".join(str(e.get("args_summary", "")) for e in events)
    details = "\n".join(json.dumps(e.get("details", {}), ensure_ascii=False) for e in events)
    # Sensitive values must never appear in redacted summaries/details
    assert "SECRET123" not in summaries
    assert "Bearer SECRET123" not in summaries
    assert "SECRET123 should not appear" not in summaries
    assert "SECRET123" not in details
    # And file content must be represented as metadata, not raw text
    write_evt = next(e for e in events if e.get("tool") == "write_file")
    assert "content_chars" in str(write_evt.get("args_summary", "")) or "content_lines" in str(write_evt.get("args_summary", ""))
