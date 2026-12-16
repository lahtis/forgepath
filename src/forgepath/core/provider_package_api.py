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


def parser_profile_view(toml_data: dict[str, Any]) -> dict[str, Any]:
    """Return a UI-friendly summary of parser/error-policy configuration."""
    tpl = toml_data.get("template_selection") if isinstance(toml_data.get("template_selection"), dict) else {}
    parse = {}
    ep = toml_data.get("error_policy")
    if isinstance(ep, dict) and isinstance(ep.get("parse"), dict):
        parse = ep.get("parse") or {}
    return {
        "template_selection": {
            "error_template": tpl.get("error_template"),
            "parser_profile": tpl.get("parser_profile"),
            "error_overrides": tpl.get("error_overrides"),
            "test_cases": tpl.get("test_cases"),
        },
        "parse": parse,
        "has_error_rules": isinstance(toml_data.get("error_rules"), dict),
        "error_rule_count": len((toml_data.get("error_rules") or {}).get("rules") or []) if isinstance(toml_data.get("error_rules"), dict) else 0,
    }
