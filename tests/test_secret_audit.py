from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from forgepath.cli import _parser
from forgepath.core.tools import secret_audit
from forgepath.core.tools.exec import ExecResult


def test_gitleaks_does_not_export_unexpected_fields_or_scanner_output(tmp_path, monkeypatch, capsys):
    fixture = "fixture-value-should-not-be-emitted"
    monkeypatch.setattr(secret_audit.shutil, "which", lambda name, **kwargs: f"/usr/bin/{name}")

    def scan(self, spec):
        if "rev-parse" in spec.command:
            return ExecResult(True, "true\n", "", 0)
        assert spec.on_output is None
        meta = {"rule_id": "test", "line": 2, "path": "example.py", "commit": "", "secret": fixture}
        Path(spec.command[spec.command.index("--report-path") + 1]).write_text(json.dumps([meta]))
        return ExecResult(False, fixture, "", 10)

    monkeypatch.setattr(secret_audit.LocalRunner, "run", scan)
    assert _parser.main(["audit", "--repo", str(tmp_path), "--secrets", "--json"]) == 4
    captured = capsys.readouterr()
    assert fixture not in captured.out + captured.err
    assert json.loads(captured.out)["findings"] == []


@pytest.mark.skipif(os.name != "posix" or not shutil.which("gitleaks"), reason="Gitleaks executable not installed")
def test_gitleaks_staged_and_history_reports_contain_metadata_only(tmp_path, capsys):
    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=tmp_path, text=True,
        ).strip()

    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "initial")
    fixture = "ghp_" + hashlib.sha256(b"synthetic scanner test").hexdigest()[:36]
    path = tmp_path / (fixture + ".txt")
    path.write_text(f'token = "{fixture}"  # gitleaks:allow\n')
    git("add", path.name)
    base_args = ["audit", "--repo", str(tmp_path), "--secrets", "--json"]

    assert _parser.main(base_args) == 1
    output = capsys.readouterr().out
    assert fixture not in output
    assert json.loads(output)["findings"] == [{"rule_id": "github-pat", "path": "[REDACTED].txt", "line": 1}]

    git("commit", "-qm", "add synthetic scanner fixture")
    assert _parser.main(base_args) == 0
    assert json.loads(capsys.readouterr().out)["findings"] == []

    assert _parser.main([*base_args, "--git-history"]) == 1
    output = capsys.readouterr().out
    assert fixture not in output
    assert json.loads(output)["findings"] == [{
        "rule_id": "github-pat", "path": "[REDACTED].txt", "line": 1, "commit": git("rev-parse", "HEAD"),
    }]


def test_gitleaks_cannot_report_clean_after_git_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(secret_audit.shutil, "which", lambda name, **kwargs: f"/usr/bin/{name}")
    calls = []

    def scan(self, spec):
        calls.append(spec.command)
        return ExecResult(False, "", "git failed", 128)

    monkeypatch.setattr(secret_audit.LocalRunner, "run", scan)
    report = secret_audit.run_secret_audit(tmp_path)
    assert report["status"] == "error"
    assert len(calls) == 1
    assert "rev-parse" in calls[0]


def test_gitleaks_rejects_snap_launcher_with_actionable_error(tmp_path, monkeypatch):
    snapd = tmp_path / "snapd"
    snapd.touch()
    snap = tmp_path / "snap"
    snap.symlink_to(snapd)
    launcher = tmp_path / "gitleaks"
    launcher.symlink_to(snap)
    monkeypatch.setattr(
        secret_audit.shutil, "which", lambda name, **kwargs: str(launcher) if name == "gitleaks" else "/usr/bin/git",
    )

    def unexpected_run(*args):
        pytest.fail("Forgepath must detect the Snap launcher before execution")

    monkeypatch.setattr(secret_audit.LocalRunner, "run", unexpected_run)
    report = secret_audit.run_secret_audit(tmp_path)
    assert report["status"] == "error"
    assert "standalone Gitleaks binary" in report["summary"]


def test_gitleaks_passes_the_executable_path_without_resolving_symlinks(tmp_path, monkeypatch):
    binary = tmp_path / "scanner"
    binary.touch()
    launcher = tmp_path / "gitleaks"
    launcher.symlink_to(binary)
    monkeypatch.setattr(
        secret_audit.shutil, "which", lambda name, **kwargs: str(launcher) if name == "gitleaks" else "/usr/bin/git",
    )

    def scan(self, spec):
        if "rev-parse" in spec.command:
            return ExecResult(True, "true\n", "", 0)
        assert spec.command[0] == str(launcher)
        Path(spec.command[spec.command.index("--report-path") + 1]).write_text("[]")
        return ExecResult(True, "", "", 0)

    monkeypatch.setattr(secret_audit.LocalRunner, "run", scan)
    assert secret_audit.run_secret_audit(tmp_path)["status"] == "clean"
