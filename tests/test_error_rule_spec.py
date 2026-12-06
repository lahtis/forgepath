from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_error_rule_spec_lint_and_cases_pass() -> None:
    root = Path(__file__).resolve().parents[1]
    script = root / "docs/suunnitelmat/virhesäännöt/check_errors.py"
    rules = root / "docs/suunnitelmat/virhesäännöt/errors.default.toml"
    cases = root / "docs/suunnitelmat/virhesäännöt/errors.cases.toml"
    proc = subprocess.run(
        [sys.executable, "-I", str(script), str(rules), str(cases)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK:" in proc.stdout
