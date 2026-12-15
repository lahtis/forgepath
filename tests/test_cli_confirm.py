import json
import subprocess
import sys
from pathlib import Path

from forgepath.cli._parser import main
from forgepath.core.engine import ForgepathEngine
from forgepath.core.router import ChatResponse


class MockRouter:
    def complete(self, role, system_prompt, user_prompt, temperature=0.1, role_hint=None, **kwargs):
        if role == "planner":
            return ChatResponse(
                content='{"files_to_read":["app.py"],"plan":"update greeting"}',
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
        return ChatResponse(content="APPROVED: ok", provider_used="mock", model_used="mock")

    def complete_messages(self, role, messages, temperature=0.1, role_hint=None, **kwargs):
        return self.complete(role, "", "", temperature=temperature, role_hint=role_hint, **kwargs)


def _init_repo(tmp_path: Path):
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=tmp_path, check=True)
    (tmp_path / "app.py").write_text('def greet():\n    return "hi"\n', encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)


def _write_config(tmp_path: Path, audit_path: Path | None = None):
    audit_line = f'\naudit_log = "{audit_path.as_posix()}"' if audit_path else ""
    (tmp_path / "config.toml").write_text(
        f"""
[providers.mock]
base_url = "http://localhost:11434/v1"
model = "mock"

[roles.planner]
chain = ["mock"]

[roles.coder]
chain = ["mock"]

[agent]
cooldown_seconds = 0
max_llm_calls_per_run = 20{audit_line}
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _audit_events(path: Path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_confirm_requires_tty(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    rc = main(["--repo", str(tmp_path), "--confirm", "task"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--confirm requires an interactive terminal" in err


def test_confirm_rejects_with_json(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    rc = main(["--repo", str(tmp_path), "--confirm", "--json", "task"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--confirm cannot be combined with --json" in err


def test_confirm_approved(monkeypatch, tmp_path):
    _init_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    _write_config(tmp_path, audit_path=audit_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda: "y")
    # Use engine directly with mock router for deterministic end-to-end behavior
    from forgepath.core.audit import AuditLog
    from forgepath.core.config import AgentConfig
    # Build engine manually to inject MockRouter while keeping config/audit behavior
    cfg = AgentConfig.load(tmp_path / "config.toml")
    engine = ForgepathEngine(tmp_path, MockRouter(), config=cfg, audit_log=AuditLog(audit_path), confirm=True)
    events = list(engine.run_task("update greeting", dry_run=False, no_branch=True, confirm=True))
    assert any(e.type == "success" for e in events)
    assert 'return "hello"' in (tmp_path / "app.py").read_text(encoding="utf-8")
    evs = _audit_events(audit_path)
    apply_evs = [e for e in evs if e.get("event_type") == "apply"]
    assert apply_evs, evs
    assert apply_evs[-1].get("outcome") == "success"


def test_confirm_rejected(monkeypatch, tmp_path):
    _init_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    _write_config(tmp_path, audit_path=audit_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda: "n")
    from forgepath.core.audit import AuditLog
    from forgepath.core.config import AgentConfig
    cfg = AgentConfig.load(tmp_path / "config.toml")
    engine = ForgepathEngine(tmp_path, MockRouter(), config=cfg, audit_log=AuditLog(audit_path), confirm=True)
    events = list(engine.run_task("update greeting", dry_run=False, no_branch=True, confirm=True))
    assert any(e.type == "error" and "rejected" in e.message.lower() for e in events)
    assert 'return "hi"' in (tmp_path / "app.py").read_text(encoding="utf-8")
    evs = _audit_events(audit_path)
    apply_evs = [e for e in evs if e.get("event_type") == "apply"]
    assert apply_evs, evs
    assert apply_evs[-1].get("outcome") == "skipped"


def test_confirm_dry_run_skips_prompt(monkeypatch, tmp_path):
    _init_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    _write_config(tmp_path, audit_path=audit_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    def _should_not_be_called():
        raise AssertionError("input() should not be called in dry-run")
    monkeypatch.setattr("builtins.input", _should_not_be_called)
    from forgepath.core.audit import AuditLog
    from forgepath.core.config import AgentConfig
    cfg = AgentConfig.load(tmp_path / "config.toml")
    engine = ForgepathEngine(tmp_path, MockRouter(), config=cfg, audit_log=AuditLog(audit_path), confirm=True)
    events = list(engine.run_task("update greeting", dry_run=True, no_branch=True, confirm=True))
    assert any(e.type == "success" and "dry run" in e.message.lower() for e in events)
    # no apply performed
    assert 'return "hi"' in (tmp_path / "app.py").read_text(encoding="utf-8")
    evs = _audit_events(audit_path)
    assert not [e for e in evs if e.get("event_type") == "apply"]


def test_confirm_rejected_records_optional_reason(monkeypatch, tmp_path):
    _init_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    _write_config(tmp_path, audit_path=audit_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(["n", "wrong function name"])
    monkeypatch.setattr("builtins.input", lambda: next(answers))
    from forgepath.core.audit import AuditLog
    from forgepath.core.config import AgentConfig
    cfg = AgentConfig.load(tmp_path / "config.toml")
    engine = ForgepathEngine(tmp_path, MockRouter(), config=cfg, audit_log=AuditLog(audit_path), confirm=True)
    events = list(engine.run_task("update greeting", dry_run=False, no_branch=True, confirm=True))
    assert any(e.type == "error" and "wrong function name" in e.message for e in events)
    evs = _audit_events(audit_path)
    apply_evs = [e for e in evs if e.get("event_type") == "apply"]
    assert apply_evs[-1].get("outcome") == "skipped"
    details = apply_evs[-1].get("details") or {}
    assert details.get("reason") == "user_rejected"
    assert details.get("user_reason") == "wrong function name"


def test_confirm_rejected_empty_reason_is_accepted(monkeypatch, tmp_path):
    _init_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    _write_config(tmp_path, audit_path=audit_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(["n", ""])
    monkeypatch.setattr("builtins.input", lambda: next(answers))
    from forgepath.core.audit import AuditLog
    from forgepath.core.config import AgentConfig
    cfg = AgentConfig.load(tmp_path / "config.toml")
    engine = ForgepathEngine(tmp_path, MockRouter(), config=cfg, audit_log=AuditLog(audit_path), confirm=True)
    events = list(engine.run_task("update greeting", dry_run=False, no_branch=True, confirm=True))
    assert any(e.type == "error" and e.message == "Diff rejected by user." for e in events)
    evs = _audit_events(audit_path)
    details = [e for e in evs if e.get("event_type") == "apply"][-1].get("details") or {}
    assert details.get("reason") == "user_rejected"
    assert "user_reason" not in details
