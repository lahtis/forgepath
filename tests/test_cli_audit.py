from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from forgepath.cli import _parser
from forgepath.core.tools.bandit_scan import LocalRunner, run_bandit
from forgepath.core.tools.exec import ExecResult


def test_audit_dispatch_skips_dotenv_and_reports_empty_directory(tmp_path, monkeypatch, capsys):
    def load_dotenv():
        pytest.fail("Audit must not load dotenv")

    monkeypatch.setattr(_parser, "load_global_dotenv", load_dotenv)
    assert _parser.main(["audit", "--repo", str(tmp_path), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "no_files"
    assert report["files"] == 0


@pytest.mark.parametrize(
    ("stderr", "payload", "timed_out", "message"),
    [
        ("No module named bandit", None, False, "unavailable"),
        ("", "{invalid json", False, "invalid report"),
        ("", None, True, "timed out"),
    ],
)
def test_audit_report_distinguishes_scan_errors(
    tmp_path, monkeypatch, capsys, stderr, payload, timed_out, message,
):
    (tmp_path / "module.py").write_text("value = 1\n")

    def scanner(self, spec):
        if payload is not None:
            Path(spec.command[-1]).write_text(payload)
        return ExecResult(False, "", stderr, 1, timed_out=timed_out)

    monkeypatch.setattr(LocalRunner, "run", scanner)
    assert _parser.main(["audit", "--repo", str(tmp_path), "--json"]) == 4
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "error"
    assert message in report["summary"]


@pytest.mark.skipif(importlib.util.find_spec("bandit") is None, reason="Bandit extra not installed")
def test_audit_with_bandit_checks_source_without_running_project(tmp_path, capsys, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    module = project / "app.py"
    source = "raise RuntimeError('source was executed')\nassert True  # nosec\n"
    module.write_text(source)
    (project / ".bandit").write_text("[bandit]\nskips = B101\n")
    (project / "bandit.py").write_text("raise RuntimeError('local Bandit was executed')\n")
    outside = tmp_path / "outside.py"
    outside.write_text("assert True\n")
    (project / "link.py").symlink_to(outside)
    (project / "linked-dir").symlink_to(tmp_path, target_is_directory=True)
    monkeypatch.chdir(project)
    monkeypatch.setenv("PYTHONPATH", str(project))

    assert _parser.main(["audit", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "findings"
    assert report["files"] == 2
    assert report["findings"] == [{
        "rule_id": "B101", "rule_name": "assert_used", "path": "app.py", "line": 2,
        "severity": "low", "confidence": "high",
    }]
    assert module.read_text() == source
    assert sorted(p.name for p in project.iterdir()) == [
        ".bandit", "app.py", "bandit.py", "link.py", "linked-dir",
    ]

    module.write_text("value = 1\n")
    assert run_bandit(project)["status"] == "clean"
    module.write_text("def broken(\n")
    assert _parser.main(["audit", "--json"]) == 4
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "error"
    assert "could not scan 1 file(s)" in report["summary"]


def test_audit_summary_and_minimum_severity(tmp_path, monkeypatch, capsys):
    findings = [
        {"path": "tests/test_file.py", "line": 1, "severity": "low",
         "rule_id": "B101", "rule_name": "assert_used", "confidence": "high"},
        {"path": "src/file.py", "line": 2, "severity": "medium",
         "rule_id": "B108", "rule_name": "hardcoded_tmp_directory", "confidence": "medium"},
    ]
    monkeypatch.setattr(
        "forgepath.core.tools.bandit_scan.run_bandit",
        lambda path: dict(status="findings", scanner="bandit", files=2, findings=findings, summary="done"),
    )
    args = ["audit", "--repo", str(tmp_path), "--min-severity", "medium"]
    assert _parser.main([*args, "--summary"]) == 1
    text = capsys.readouterr().out
    assert "B108" in text and "B101" not in text
    assert "Severity:" in text and "Directory:" in text
    assert "src/file.py" not in text
    assert _parser.main([*args, "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["findings"] == findings[1:]
