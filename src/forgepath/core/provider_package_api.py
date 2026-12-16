from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from .provider_packages import inspect_package, run_package_tests, validate_package


def load_rule_templates() -> dict[str, Any]:
    path = resources.files("forgepath.data").joinpath("error-rule-templates.json")
    return json.loads(path.read_text(encoding="utf-8"))


def package_view(path: Path) -> dict[str, Any]:
    manifest = inspect_package(path)
    validation = validate_package(path)
    tests = run_package_tests(path)
    return {
        "provider_id": manifest.provider_id,
        "version": manifest.version,
        "name": manifest.name,
        "main_file": manifest.main_file,
        "files": list(manifest.files),
        "checksums": manifest.checksums,
        "validation": validation,
        "tests": tests,
    }
