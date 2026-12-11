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
