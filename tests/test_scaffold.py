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

from forgepath.core.scaffold import (
    apply_gitignore,
    apply_templates,
    gitignore_lines_for_profile,
    plan_gitignore,
    plan_templates,
)


def test_gitignore_plan_creates_when_missing(tmp_path: Path) -> None:
    cfg = ScaffoldConfig(profile="gtk4_rust")
    plan = plan_gitignore(tmp_path, cfg)
    assert plan.exists is False
    assert "/target/" in plan.missing_lines
    changed = apply_gitignore(plan)
    assert changed is True
    text = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert "/target/" in text


def test_gitignore_plan_appends_missing_only(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    cfg = ScaffoldConfig(profile="python_modular")
    plan = plan_gitignore(tmp_path, cfg)
    assert plan.exists is True
    assert "__pycache__/" not in plan.missing_lines
    assert ".venv/" in plan.missing_lines
    changed = apply_gitignore(plan)
    assert changed is True
    text = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert text.count("__pycache__/") == 1
    assert ".venv/" in text


def test_plan_templates_creates_missing_only(tmp_path: Path) -> None:
    cfg = ScaffoldConfig(profile="python_modular")
    plan = plan_templates(tmp_path, cfg)
    names = [t.relative_path for t in plan.missing]
    assert "AGENTS.md" in names
    assert "docs/CONTEXT.md" in names
    created = apply_templates(plan)
    assert (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / "docs" / "CONTEXT.md").exists()
    assert "AGENTS.md" in created
    # second run: do not overwrite or recreate
    plan2 = plan_templates(tmp_path, cfg)
    assert plan2.missing == []


def test_template_content_is_profile_aware(tmp_path: Path) -> None:
    cfg = ScaffoldConfig(profile="gtk4_rust")
    plan = plan_templates(tmp_path, cfg)
    agents = next(t for t in plan.missing if t.relative_path == "AGENTS.md")
    assert "cargo test" in agents.content
