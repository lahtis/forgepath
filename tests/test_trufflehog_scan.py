from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from forgepath.cli import _parser
from forgepath.core.tools import trufflehog_scan
from forgepath.core.tools.exec import ExecResult


def _fixture(label):
    return "ghp_" + hashlib.sha256(label.encode()).hexdigest()[:36]


def test_trufflehog_exports_only_metadata_and_disables_verification(tmp_path, monkeypatch, capsys):
    fixture = "unmatched-credential-string"
    monkeypatch.setattr(trufflehog_scan.shutil, "which", lambda *args, **kwargs: "/usr/bin/trufflehog")
    calls = []

    def scan(self, spec):
        calls.append(spec.command)
        if spec.command[1:] == ["--version"]:
            return ExecResult(True, "trufflehog 3.100.1\n", "", 0)
        assert spec.on_output is None and spec.env == {}
        assert "--no-verification" in spec.command
        assert "--no-update" in spec.command
        assert "--max-symlink-depth=0" in spec.command
        record = {
            "DetectorName": "Synthetic", "Verified": False, "Raw": fixture,
            "RawV2": fixture, "Redacted": fixture, "ExtraData": {"should_never_appear": fixture},
            "SourceMetadata": {"Data": {"Filesystem": {"file": str(tmp_path / (fixture + ".txt")), "line": 2}}},
        }
        return ExecResult(False, json.dumps(record) + "\n", "", 183)

    monkeypatch.setattr(trufflehog_scan.LocalRunner, "run", scan)
    args = ["audit", "--repo", str(tmp_path), "--secrets", "--secret-scanner", "trufflehog", "--json"]
    assert _parser.main(args) == 1
    captured = capsys.readouterr()
    assert fixture not in captured.out + captured.err
    report = json.loads(captured.out)
    assert report["findings"] == [{"path": "[REDACTED].txt", "line": 2, "rule_id": "Synthetic"}]
    assert report["scanner_version"] == "3.100.1"
    assert report["verification"] == "disabled"
    assert len(calls) == 2


def test_trufflehog_decides_incomplete_if_scanner_reports_filesystem_error(tmp_path, monkeypatch):
    monkeypatch.setattr(trufflehog_scan.shutil, "which", lambda *args, **kwargs: "/usr/bin/trufflehog")

    def scan(self, spec):
        if spec.command[1:] == ["--version"]:
            return ExecResult(True, "trufflehog 3.100.1\n", "", 0)
        return ExecResult(True, "", '{"level":"error","msg":"unreadable"}\n', 0)

    monkeypatch.setattr(trufflehog_scan.LocalRunner, "run", scan)
    assert trufflehog_scan.run_trufflehog(tmp_path)["status"] == "error"


def test_trufflehog_requires_explicit_audit_selection(monkeypatch, tmp_path):
    def unexpected_scan(*args):
        pytest.fail("The TruffleHog scanner requires --secrets and --secret-scanner")

    monkeypatch.setattr(trufflehog_scan, "run_trufflehog", unexpected_scan)
    args = ["audit", "--repo", str(tmp_path), "--secret-scanner", "trufflehog"]
    assert _parser.main(args) == 2
    assert _parser.main([*args, "--secrets", "--git-history"]) == 2
    assert _parser.main(["audit", "--repo", str(tmp_path)]) == 0


@pytest.mark.skipif(not shutil.which("trufflehog"), reason="TruffleHog not installed")
def test_trufflehog_real_filesystem_scan_excludes_git_data_and_symlinks(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    raw = _fixture("synthetic used for local file scan")
    (project / (raw + ".txt")).write_text(f'token = "{raw}"\n')
    (project / ".git").mkdir()
    ignored = _fixture("synthetic ignored git directory token")
    (project / ".git" / "ignored.txt").write_text(f'token = "{ignored}"\n')
    linked = _fixture("synthetic symlink target token")
    (tmp_path / "outside.txt").write_text(f'token = "{linked}"\n')
    (project / "link.txt").symlink_to(tmp_path / "outside.txt")

    report = trufflehog_scan.run_trufflehog(Path(project))
    assert report["status"] == "findings"
    assert report["findings"] == [{"path": "[REDACTED].txt", "line": 1, "rule_id": "Github"}]
    assert all(value not in repr(report) for value in (raw, ignored, linked))
