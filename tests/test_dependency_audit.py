from __future__ import annotations

import json
from pathlib import Path

import pytest

from forgepath.cli import _parser
from forgepath.core.tools import dependency_audit
from forgepath.core.tools.exec import ExecResult

pytest.importorskip("packaging")


def test_audit_pinned_dependencies_uses_a_private_manifest(tmp_path, monkeypatch, capsys):
    digest = "a" * 64
    requirements = tmp_path / "requirements.txt"
    original = (
        "# This file is read-only for the auditor.\n"
        "Demo_Package==1.0; python_version >= '3' " + chr(92) + "\n"
        f"    --hash=sha256:{digest}\n"
        "not-selected==3; python_version < '3'\n"
    )
    requirements.write_text(original)
    advisory = {"id": "PYSEC-2026-1", "aliases": ["CVE-2026-1000"], "fix_versions": ["1.1"]}
    response = {"dependencies": [{"name": "demo-package", "version": "1.0", "vulns": [advisory]}], "fixes": []}

    def scan(self, spec):
        assert spec.cwd != tmp_path
        assert spec.shell is False
        assert "--no-deps" in spec.command and "--disable-pip" in spec.command
        request = Path(spec.command[spec.command.index("--requirement") + 1])
        assert request != requirements
        assert request.read_text() == "demo-package==1.0\n"
        Path(spec.command[spec.command.index("--output") + 1]).write_text(json.dumps(response))
        return ExecResult(False, "", "", 1)

    monkeypatch.setattr(dependency_audit.LocalRunner, "run", scan)
    args = ["audit", "--repo", str(tmp_path), "--requirements", "requirements.txt"]
    assert _parser.main([*args, "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "findings"
    assert report["findings"] == [{"package": "demo-package", "version": "1.0", **advisory}]
    assert requirements.read_text() == original


@pytest.mark.parametrize("text", [
    "demo>=1\n",
    "demo==1.*\n",
    "demo @ https://example.invalid/demo.whl\n",
    "-r other.txt\n",
    "--index-url https://example.invalid/simple\n",
    "demo==1\nDemo==2\n",
])
def test_dependency_audit_rejects_nonpinned_or_directive_input(tmp_path, monkeypatch, text):
    manifest = tmp_path / "requirements.txt"
    manifest.write_text(text)

    def unexpected_scan(*args):
        pytest.fail("Unsafe requirement should be rejected before starting pip-audit")

    monkeypatch.setattr(dependency_audit.LocalRunner, "run", unexpected_scan)
    assert dependency_audit.run_dependency_audit(tmp_path, Path("requirements.txt"))["status"] == "error"


@pytest.mark.parametrize(
    ("response", "stderr", "exit_code", "expected", "skipped"),
    [
        ({"dependencies": [{"name": "demo", "version": "1.0", "vulns": []}], "fixes": []}, "", 0, "clean", []),
        ({"dependencies": [{"name": "demo", "skip_reason": "not found"}], "fixes": []}, "", 0, "error",
         [{"package": "demo", "version": "1.0"}]),
        ({"dependencies": [], "fixes": []}, "", 0, "error", []),
        (None, "No module named pip_audit", 1, "error", []),
    ],
)
def test_dependency_audit_distinguishes_clean_and_incomplete(tmp_path, monkeypatch, response, stderr, exit_code, expected, skipped):
    (tmp_path / "requirements.txt").write_text("demo==1.0\n")

    def scan(self, spec):
        if response is not None:
            Path(spec.command[spec.command.index("--output") + 1]).write_text(json.dumps(response))
        return ExecResult(exit_code == 0, "", stderr, exit_code)

    monkeypatch.setattr(dependency_audit.LocalRunner, "run", scan)
    report = dependency_audit.run_dependency_audit(tmp_path, Path("requirements.txt"))
    assert report["status"] == expected
    assert report["skipped"] == skipped


def test_relative_requirements_cannot_read_through_an_external_symlink(tmp_path, monkeypatch):
    manifest = tmp_path / "outside.txt"
    manifest.write_text("demo==1.0\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "requirements.txt").symlink_to(manifest)

    def unexpected_scan(*args):
        pytest.fail("A relative requirements path must stay inside the project")

    monkeypatch.setattr(dependency_audit.LocalRunner, "run", unexpected_scan)
    report = dependency_audit.run_dependency_audit(repo, Path("requirements.txt"))
    assert report["status"] == "error"
    assert "inside the audit directory" in report["summary"]


def test_poetry_lock_audits_version_variants_without_exporting_custom_sources(tmp_path, monkeypatch, capsys):
    lock = tmp_path / "poetry.lock"
    lock.write_text("""
[[package]]
name = "demo"
version = "1.0"
markers = "sys_platform == 'example'"

[[package]]
name = "demo"
version = "2.0"
groups = ["dev"]

[[package]]
name = "internal-package"
version = "1.2"
[package.source]
type = "legacy"
url = "https://private.example.invalid/simple"

[metadata]
lock-version = "2.1"
""")
    scans = []

    def scan(self, spec):
        manifest = Path(spec.command[spec.command.index("--requirement") + 1])
        scans.append(manifest.read_text())
        version = "1.0" if len(scans) == 1 else "2.0"
        vulns = [{"id": "PYSEC-2026-1", "fix_versions": ["2.0"]}] if version == "1.0" else []
        response = {"dependencies": [{"name": "demo", "version": version, "vulns": vulns}], "fixes": []}
        Path(spec.command[spec.command.index("--output") + 1]).write_text(json.dumps(response))
        return ExecResult(not vulns, "", "", int(bool(vulns)))

    monkeypatch.setattr(dependency_audit.LocalRunner, "run", scan)
    assert _parser.main(["audit", "--repo", str(tmp_path), "--poetry-lock", "poetry.lock", "--json"]) == 4
    report_text = capsys.readouterr().out
    report = json.loads(report_text)
    assert scans == ["demo==1.0\n", "demo==2.0\n"]
    assert report["packages"] == 3
    assert report["findings"][0]["version"] == "1.0"
    assert report["skipped"] == [{"package": "internal-package", "version": "1.2", "reason": "non-default source"}]
    assert "private.example.invalid" not in report_text
