from __future__ import annotations

import json
import tempfile
import zipfile
from importlib import resources
from pathlib import Path
from typing import Any

from .config import _dump_simple_toml
from .error_rules import validate_error_rules
from .provider_error_policy import parse_provider_error_template, resolve_error_template
from .provider_packages import (
    PackageError,
    _find_main_file,
    _load_toml_bytes,
    _read_zip_members,
    _sha256,
    inspect_package,
    pack_provider_package,
    run_package_tests,
    validate_package,
)


def load_rule_templates() -> dict[str, Any]:
    path = resources.files("forgepath.data").joinpath("error-rule-templates.json")
    return json.loads(path.read_text(encoding="utf-8"))


def package_view(path: Path) -> dict[str, Any]:
    manifest = inspect_package(path)
    profile = parser_profile_view(manifest.metadata)
    try:
        validation = validate_package(path, include_parser=True)
    except PackageError as exc:
        validation = {"ok": False, "errors": [str(exc)]}
    resolved_parser = validation.pop("parse", {})
    if resolved_parser:
        profile["parse"] = resolved_parser
    if validation["ok"]:
        try:
            tests = run_package_tests(path)
        except PackageError as exc:
            tests = {"ok": False, "cases": [], "errors": [str(exc)]}
    else:
        tests = {"ok": False, "skipped": True, "cases": [], "errors": []}
    return {
        "provider_id": manifest.provider_id,
        "version": manifest.version,
        "name": manifest.name,
        "main_file": manifest.main_file,
        "files": list(manifest.files),
        "checksums": manifest.checksums,
        "validation": validation,
        "tests": tests,
        "parser_profile": profile,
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


def _editor_revision(members: dict[str, bytes]) -> str:
    checksums = {name: _sha256(data) for name, data in members.items()}
    return _sha256(json.dumps(checksums, sort_keys=True).encode())


def _stage_editor_files(directory: Path, members: dict[str, bytes]) -> None:
    for name, data in members.items():
        (directory / name).write_bytes(data)


def import_editor_package(path: Path) -> dict[str, Any]:
    """Open a validated package as an editable, resolved rules document."""
    members = _read_zip_members(path)
    with tempfile.TemporaryDirectory(prefix="fpp-editor-") as work:
        source = Path(work) / "source"
        source.mkdir()
        _stage_editor_files(source, members)
        snapshot = Path(work) / "snapshot.fpp"
        # Write the exact original members, including the original checksums.
        with zipfile.ZipFile(snapshot, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)

        report = package_view(snapshot)
        if not report["validation"]["ok"]:
            raise PackageError("Package validation failed: " + "; ".join(report["validation"]["errors"]))
        manifest = inspect_package(snapshot)
        selection = manifest.metadata.get("template_selection") or {}
        reference = selection.get("error_template")
        if reference:
            policy = resolve_error_template(
                reference, source,
                parser_profile=selection.get("parser_profile"),
                error_overrides=selection.get("error_overrides"),
                package_local=True,
            ).data
        elif "error-rules.toml" in members:
            policy = _load_toml_bytes(members["error-rules.toml"], "error-rules.toml")
        else:
            raise PackageError("Package does not contain an editable error template")
        policy.setdefault("kind", manifest.provider_id)
        validate_error_rules(policy)
        return {
            "policy_toml": _dump_simple_toml(policy),
            "revision": _editor_revision(members),
            "report": report,
        }


def export_editor_package(path: Path, output: Path, policy_toml: str, revision: str) -> dict[str, Any]:
    """Write a new package containing the edited policy and the original tests."""
    if output.suffix.lower() != ".fpp":
        raise PackageError("Package output must end in .fpp")
    members = _read_zip_members(path)
    if _editor_revision(members) != revision:
        raise PackageError("Source package changed. Import it again before exporting.")
    main_name = _find_main_file(members)
    main = _load_toml_bytes(members[main_name], main_name)
    policy = policy_toml.encode("utf-8")
    parse_provider_error_template(policy)

    selection = main.setdefault("template_selection", {})
    current = selection.get("error_template", "file:error-rules.toml")
    name = "error-rules.toml"
    if current != f"file:{name}" and name in members:
        index = 1
        name = f"editor-error-rules-{index}.toml"
        while name in members and current != f"file:{name}":
            index += 1
            name = f"editor-error-rules-{index}.toml"
    selection["error_template"] = f"file:{name}"
    # The editable document already contains the resolved parser and overrides.
    selection.pop("parser_profile", None)
    selection.pop("error_overrides", None)
    members[main_name] = _dump_simple_toml(main).encode("utf-8")
    members[name] = policy

    with tempfile.TemporaryDirectory(prefix=".fpp-export-", dir=output.parent) as work:
        source = Path(work) / "source"
        source.mkdir()
        _stage_editor_files(source, members)
        pending = Path(work) / "package.fpp"
        pack_provider_package(source, pending)
        report = package_view(pending)
        if not report["validation"]["ok"]:
            raise PackageError("Export validation failed: " + "; ".join(report["validation"]["errors"]))
        pending.chmod(0o600)
        # Publish a complete archive atomically and fail if the destination exists.
        output.hardlink_to(pending)
        return report
