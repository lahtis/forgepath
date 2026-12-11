from __future__ import annotations

from pathlib import Path

from forgepath.core.config import ScaffoldConfig
from forgepath.core.scaffold import apply_scaffold, plan_scaffold, profile_directories


def test_profile_directories_python_modular() -> None:
    dirs = profile_directories("python_modular", package_name="forgepath")
    assert "src/forgepath/core" in dirs
    assert "src/forgepath/ui" in dirs
    assert "tests" in dirs


def test_plan_scaffold_marks_missing_and_existing(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    cfg = ScaffoldConfig(profile="python_minimal")
    plan = plan_scaffold(tmp_path, cfg, package_name="myapp")
    assert "tests" in plan.existing
    assert "src/myapp" in plan.missing


def test_apply_scaffold_creates_missing_only(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    cfg = ScaffoldConfig(profile="python_minimal")
    plan = plan_scaffold(tmp_path, cfg, package_name="myapp")
    created = apply_scaffold(plan, create_missing_only=True)
    assert (tmp_path / "src" / "myapp").is_dir()
    assert (tmp_path / "tests").is_dir()
    assert created == ["src/myapp"]
