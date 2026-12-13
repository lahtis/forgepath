"""Project scaffold profiles (preview/create missing folders only)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import ScaffoldConfig

PROFILES: dict[str, list[str]] = {
    "python_minimal": [
        "src/{pkg}",
        "tests",
    ],
    "python_modular": [
        "src/{pkg}/core",
        "src/{pkg}/cli",
        "src/{pkg}/ui",
        "src/{pkg}/services",
        "src/{pkg}/i18n",
        "tests",
    ],
    "gtk4_rust": [
        "src/ui",
        "src/domain",
        "src/services",
        "src/i18n",
        "resources",
        "tests",
    ],
    "forgepath_monorepo": [
        "src/{pkg}/core",
        "src/{pkg}/cli",
        "src/{pkg}/ui",
        "docs",
        "tests",
    ],
    "custom": [],
}

GITIGNORE_TEMPLATES: dict[str, list[str]] = {
    "python_minimal": [
        "__pycache__/",
        "*.py[cod]",
        ".venv/",
        "venv/",
        ".pytest_cache/",
        ".ruff_cache/",
        "*.egg-info/",
        "dist/",
        "build/",
    ],
    "python_modular": [
        "__pycache__/",
        "*.py[cod]",
        ".venv/",
        "venv/",
        ".pytest_cache/",
        ".ruff_cache/",
        "*.egg-info/",
        "dist/",
        "build/",
    ],
    "gtk4_rust": [
        "/target/",
        "**/*.rs.bk",
    ],
    "forgepath_monorepo": [
        "__pycache__/",
        "*.py[cod]",
        ".venv/",
        "venv/",
        ".pytest_cache/",
        ".ruff_cache/",
        "/target/",
        "**/*.rs.bk",
    ],
    "custom": [],
}


@dataclass(frozen=True)
class ScaffoldPlan:
    profile: str
    root: str
    directories: list[str]
    existing: list[str]
    missing: list[str]

    def to_dict(self) -> dict[str, object]:
        return {
            "profile": self.profile,
            "root": self.root,
            "directories": list(self.directories),
            "existing": list(self.existing),
            "missing": list(self.missing),
        }


def profile_directories(profile: str, package_name: str = "app", custom_dirs: list[str] | None = None) -> list[str]:
    if profile == "custom":
        dirs = custom_dirs or []
    else:
        dirs = PROFILES.get(profile, [])
    out: list[str] = []
    for item in dirs:
        value = str(item).strip().replace("{pkg}", package_name)
        if not value:
            continue
        value = value.rstrip("/")
        if value not in out:
            out.append(value)
    return out


def plan_scaffold(root: str | Path, cfg: ScaffoldConfig, *, package_name: str = "app", custom_dirs: list[str] | None = None) -> ScaffoldPlan:
    root_path = Path(root)
    dirs = profile_directories(cfg.profile, package_name=package_name, custom_dirs=custom_dirs)
    existing: list[str] = []
    missing: list[str] = []
    for rel in dirs:
        p = root_path / rel
        if p.exists():
            existing.append(rel)
        else:
            missing.append(rel)
    return ScaffoldPlan(profile=cfg.profile, root=str(root_path), directories=dirs, existing=existing, missing=missing)


def apply_scaffold(plan: ScaffoldPlan, *, create_missing_only: bool = True) -> list[str]:
    # create_missing_only is kept for explicitness; this function never deletes/moves.
    if not create_missing_only:
        # Still safe: only creates directories, never removes/moves.
        pass
    created: list[str] = []
    root = Path(plan.root)
    for rel in plan.missing:
        p = root / rel
        p.mkdir(parents=True, exist_ok=True)
        created.append(rel)
    return created


@dataclass(frozen=True)
class GitignorePlan:
    path: str
    exists: bool
    missing_lines: list[str]

    def to_dict(self) -> dict[str, object]:
        return {"path": self.path, "exists": self.exists, "missing_lines": list(self.missing_lines)}

@dataclass(frozen=True)
class TemplateFile:
    relative_path: str
    content: str


@dataclass(frozen=True)
class TemplatePlan:
    root: str
    missing: list[TemplateFile]

    def to_dict(self) -> dict[str, object]:
        return {
            "root": self.root,
            "missing": [{"path": t.relative_path} for t in self.missing],
        }



def gitignore_lines_for_profile(profile: str) -> list[str]:
    return list(GITIGNORE_TEMPLATES.get(profile, []))


def plan_gitignore(root: str | Path, cfg: ScaffoldConfig) -> GitignorePlan:
    root_path = Path(root)
    path = root_path / ".gitignore"
    wanted = gitignore_lines_for_profile(cfg.profile)
    if not path.exists():
        return GitignorePlan(path=str(path), exists=False, missing_lines=wanted)
    try:
        existing = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        existing = []
    existing_set = {line.strip() for line in existing if line.strip()}
    missing = [line for line in wanted if line not in existing_set]
    return GitignorePlan(path=str(path), exists=True, missing_lines=missing)


def apply_gitignore(plan: GitignorePlan) -> bool:
    if not plan.missing_lines:
        return False
    path = Path(plan.path)
    if not path.exists():
        content = "# Generated/managed by Forgepath scaffold\n" + "\n".join(plan.missing_lines) + "\n"
        path.write_text(content, encoding="utf-8")
        return True
    try:
        existing = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        existing = ""
    prefix = "" if not existing or existing.endswith("\n") else "\n"
    block = prefix + "\n# Forgepath scaffold\n" + "\n".join(plan.missing_lines) + "\n"
    path.write_text(existing + block, encoding="utf-8")
    return True

def template_files(profile: str) -> list[TemplateFile]:
    if profile in {"python_minimal", "python_modular", "forgepath_monorepo"}:
        build_cmd = "python -m pip install -e ."
        test_cmd = "PYTHONPATH=src python3 -m pytest -q"
    elif profile == "gtk4_rust":
        build_cmd = "cargo build"
        test_cmd = "cargo test"
    else:
        build_cmd = "(add build command)"
        test_cmd = "(add test command)"
    return [
        TemplateFile(
            relative_path="AGENTS.md",
            content=(
                "# AGENTS.md\n\n"
                "Project instructions for coding agents.\n\n"
                "## Overview\n"
                f"- Profile: {profile}\n"
                "- Keep changes small and verifiable.\n\n"
                "## Build / test\n"
                "```bash\n"
                f"{build_cmd}\n"
                f"{test_cmd}\n"
                "```\n\n"
                "## Working rules\n"
                "- Read relevant files before editing.\n"
                "- Do not overwrite existing files unless requested.\n"
                "- Prefer deterministic scripts/templates over AI for repeatable scaffolding.\n"
            ),
        ),
        TemplateFile(
            relative_path="docs/CONTEXT.md",
            content=(
                "# CONTEXT.md\n\n"
                "## Purpose\n"
                "Describe what this project does and the current task context.\n\n"
                "## Inputs\n"
                "- Relevant source files\n"
                "- Tests / logs / error messages\n\n"
                "## Outputs\n"
                "- Code changes\n"
                "- Updated docs/tests when needed\n\n"
                "## Check\n"
                "- Build/test commands pass for the changed area.\n"
            ),
        ),
    ]


def plan_templates(root: str | Path, cfg: ScaffoldConfig) -> TemplatePlan:
    root_path = Path(root)
    missing: list[TemplateFile] = []
    for t in template_files(cfg.profile):
        if not (root_path / t.relative_path).exists():
            missing.append(t)
    return TemplatePlan(root=str(root_path), missing=missing)


def apply_templates(plan: TemplatePlan) -> list[str]:
    created: list[str] = []
    root = Path(plan.root)
    for t in plan.missing:
        path = root / t.relative_path
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(t.content, encoding="utf-8")
        created.append(t.relative_path)
    return created

