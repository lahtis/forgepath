from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .error_rules import evaluate_error_rules
from .provider_error_policy import parse_provider_error_template, resolve_error_template

ALLOWED_ROOT_FILES = {
    "checksums.json",
    "README.md",
    "LICENSE",
}
ALLOWED_SUFFIXES = {".toml", ".json", ".md", ".txt", ".license"}
ALLOWED_TOML_NAMES = {
    "parser.toml",
    "error-rules.toml",
    "test-cases.toml",
    "models.toml",
}
MAX_FILES = 32
MAX_FILE_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024
PACKAGE_FORMAT_VERSION = 1


class PackageError(ValueError):
    pass


@dataclass(frozen=True)
class PackageManifest:
    provider_id: str
    version: str
    name: str
    main_file: str
    files: tuple[str, ...]
    checksums: dict[str, str]
    metadata: dict[str, Any]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_safe_name(name: str) -> bool:
    if not name or name.endswith("/"):
        return False
    if "\\" in name or name.startswith("/") or name.startswith("../"):
        return False
    parts = Path(name).parts
    if len(parts) != 1:
        return False
    part = parts[0]
    if part in {".", ".."}:
        return False
    return all(ch.isprintable() and ch not in {"/", "\\"} for ch in part)


def _load_toml_bytes(data: bytes, label: str) -> dict[str, Any]:
    try:
        value = tomllib.loads(data.decode("utf-8"))
    except Exception as exc:
        raise PackageError(f"{label}: invalid TOML: {exc}") from exc
    if not isinstance(value, dict):
        raise PackageError(f"{label}: TOML root must be a table")
    return value


def _load_json_bytes(data: bytes, label: str) -> Any:
    try:
        return json.loads(data.decode("utf-8"))
    except Exception as exc:
        raise PackageError(f"{label}: invalid JSON: {exc}") from exc


def _validate_package_name_meta(meta: dict[str, Any], main_name: str) -> tuple[str, str]:
    pkg = meta.get("package")
    if not isinstance(pkg, dict):
        raise PackageError(f"{main_name}: [package] table is required")
    version = pkg.get("version")
    provider_id = pkg.get("id") or meta.get("provider", {}).get("name") or Path(main_name).stem
    if not isinstance(version, str) or not version.strip():
        raise PackageError(f"{main_name}: package.version is required")
    if not isinstance(provider_id, str) or not provider_id.strip():
        raise PackageError(f"{main_name}: package.id or provider.name is required")
    if not _is_safe_name(provider_id) and "/" not in provider_id and "\\" not in provider_id:
        # allow normal ids like cohere, openai-compatible
        pass
    if any(c in provider_id for c in "/\\\x00") or provider_id in {".", ".."}:
        raise PackageError(f"{main_name}: invalid package/provider id")
    return provider_id.strip(), version.strip()


def _read_zip_members(path: Path) -> dict[str, bytes]:
    try:
        zf = zipfile.ZipFile(path)
    except Exception as exc:
        raise PackageError(f"Cannot open package: {exc}") from exc
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise PackageError("Package contains too many files")
        members: dict[str, bytes] = {}
        total = 0
        for info in infos:
            name = info.filename
            if name in members:
                raise PackageError(f"Duplicate package file: {name!r}")
            if not _is_safe_name(name):
                raise PackageError(f"Unsafe package path: {name!r}")
            lower = name.lower()
            suffix = Path(name).suffix.lower()
            if name not in ALLOWED_ROOT_FILES and lower not in {n.lower() for n in ALLOWED_TOML_NAMES} and not lower.endswith(".layout.json"):
                # allow main provider toml and README/LICENSE; disallow unknown executable-like names
                if suffix not in ALLOWED_SUFFIXES:
                    raise PackageError(f"Unsupported package file type: {name}")
            if info.file_size > MAX_FILE_BYTES:
                raise PackageError(f"Package file too large: {name}")
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise PackageError("Package is too large")
            with zf.open(info, "r") as fh:
                data = fh.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise PackageError(f"Package file too large: {name}")
            members[name] = data
        return members


def _find_main_file(members: dict[str, bytes]) -> str:
    explicit = []
    for name, data in members.items():
        if not name.lower().endswith(".toml"):
            continue
        if name.lower() in {n.lower() for n in ALLOWED_TOML_NAMES}:
            continue
        meta = _load_toml_bytes(data, name)
        if isinstance(meta.get("package"), dict):
            explicit.append((name, meta))
    if len(explicit) == 1:
        return explicit[0][0]
    if len(explicit) > 1:
        raise PackageError("Package contains multiple main TOML files with [package]")
    # fallback: single non-special toml
    candidates = [n for n in members if n.lower().endswith(".toml") and n.lower() not in {x.lower() for x in ALLOWED_TOML_NAMES}]
    if len(candidates) == 1:
        return candidates[0]
    raise PackageError("Package must contain exactly one main provider TOML file")


def inspect_package(path: Path) -> PackageManifest:
    return _manifest_from_members(_read_zip_members(path))


def inspect_package_content(
    path: Path, model_path: Path, threshold: float
) -> tuple[PackageManifest, dict[str, Any]]:
    from .provider_package_guard import inspect_content

    members = _read_zip_members(path)
    manifest = _manifest_from_members(members)
    return manifest, inspect_content(members, model_path, threshold)


def _manifest_from_members(members: dict[str, bytes]) -> PackageManifest:
    main_file = _find_main_file(members)
    main_meta = _load_toml_bytes(members[main_file], main_file)
    provider_id, version = _validate_package_name_meta(main_meta, main_file)
    checksums: dict[str, str] = {}
    if "checksums.json" in members:
        raw = _load_json_bytes(members["checksums.json"], "checksums.json")
        if not isinstance(raw, dict) or not isinstance(raw.get("files"), dict):
            raise PackageError("checksums.json must contain a files object")
        for name, digest in raw["files"].items():
            if not isinstance(name, str) or not isinstance(digest, str):
                raise PackageError("checksums.json entries must be strings")
            checksums[name] = digest
    return PackageManifest(
        provider_id=provider_id,
        version=version,
        name=str(main_meta.get("package", {}).get("name") or provider_id),
        main_file=main_file,
        files=tuple(sorted(members)),
        checksums=checksums,
        metadata=main_meta,
    )


def validate_package(
    path: Path, *, verify_checksums: bool = True, include_parser: bool = False
) -> dict[str, Any]:
    members = _read_zip_members(path)
    manifest = inspect_package(path)
    errors: list[str] = []
    warnings: list[str] = []

    # checksums
    if verify_checksums:
        if not manifest.checksums:
            errors.append("checksums.json is missing")
        else:
            for name, expected in manifest.checksums.items():
                if name not in members:
                    errors.append(f"checksums.json references missing file: {name}")
                    continue
                actual = _sha256(members[name])
                if actual != expected:
                    errors.append(f"checksum mismatch: {name}")
            for name in members:
                if name == "checksums.json":
                    continue
                if name not in manifest.checksums:
                    warnings.append(f"file not listed in checksums.json: {name}")

    # parse/validate known files
    main = _load_toml_bytes(members[manifest.main_file], manifest.main_file)
    parser = {}
    # error template / parser profile / overrides references are local files
    selection = main.get("template_selection")
    if selection is not None and not isinstance(selection, dict):
        errors.append("template_selection must be a table")
    if isinstance(selection, dict):
        for key in ("error_template", "parser_profile", "error_overrides", "test_cases"):
            value = selection.get(key)
            if value is None:
                continue
            if not isinstance(value, str) or not value.strip():
                errors.append(f"template_selection.{key} must be a non-empty string")
                continue
            if value.startswith("file:"):
                ref = value.removeprefix("file:").strip()
                if not _is_safe_name(ref):
                    errors.append(f"template_selection.{key} must reference a local package file")
                elif ref not in members:
                    errors.append(f"template_selection.{key} references missing file: {ref}")
        # try resolving template if possible
        error_template = selection.get("error_template")
        if isinstance(error_template, str) and error_template.strip():
            try:
                base = Path(tempfile.mkdtemp(prefix="fpp-validate-"))
                try:
                    for name, data in members.items():
                        (base / name).write_bytes(data)
                    resolved = resolve_error_template(
                        error_template, base,
                        parser_profile=selection.get("parser_profile"),
                        error_overrides=selection.get("error_overrides"),
                        package_local=True,
                    )
                    if include_parser:
                        parser = resolved.data.get("parse", {})
                finally:
                    shutil.rmtree(base, ignore_errors=True)
            except Exception as exc:
                errors.append(f"error template resolution failed: {exc}")

    for name, data in members.items():
        lower = name.lower()
        if lower.endswith(".toml"):
            meta = _load_toml_bytes(data, name)
            if lower in {"error-rules.toml", "parser.toml"} or lower == manifest.main_file.lower():
                # parser/profile/rules files can be validated when resolvable; main may be provider config
                pass
            if lower == "test-cases.toml":
                _validate_test_cases(meta)
        elif lower.endswith(".json"):
            _load_json_bytes(data, name)

    # semantic check for error-rules/parser if present as standalone known files
    if "error-rules.toml" in members:
        try:
            parse_provider_error_template(members["error-rules.toml"])
        except Exception:
            # may be partial overrides; validate as rules table if possible
            try:
                rules = _load_toml_bytes(members["error-rules.toml"], "error-rules.toml")
                from .error_rules import validate_error_rules
                if "rule" in rules or "policy" in rules:
                    validate_error_rules(rules)
            except Exception as exc:
                errors.append(f"error-rules.toml invalid: {exc}")
    if "parser.toml" in members:
        try:
            _load_toml_bytes(members["parser.toml"], "parser.toml")
        except Exception as exc:
            errors.append(f"parser.toml invalid: {exc}")

    return {
        "ok": not errors,
        "provider_id": manifest.provider_id,
        "version": manifest.version,
        "main_file": manifest.main_file,
        "files": list(manifest.files),
        "errors": errors,
        "warnings": warnings,
        **({"parse": parser} if include_parser else {}),
    }

def _validate_test_cases(data: dict[str, Any]) -> list[dict[str, Any]]:
    cases = data.get("case")
    if cases is None:
        return []
    if not isinstance(cases, list):
        raise PackageError("test-cases.toml: case must be an array")
    out = []
    for i, case in enumerate(cases, start=1):
        if not isinstance(case, dict):
            raise PackageError(f"test-cases.toml: case {i} must be a table")
        if "input" not in case or not isinstance(case.get("input"), dict):
            raise PackageError(f"test-cases.toml: case {i} needs input table")
        out.append(case)
    return out


def run_package_tests(path: Path) -> dict[str, Any]:
    members = _read_zip_members(path)
    manifest = inspect_package(path)
    validation = validate_package(path, verify_checksums=True)
    if not validation["ok"]:
        return {"ok": False, "provider_id": manifest.provider_id, "version": manifest.version, "cases": [], "errors": validation["errors"]}

    main = _load_toml_bytes(members[manifest.main_file], manifest.main_file)
    selection = main.get("template_selection") if isinstance(main.get("template_selection"), dict) else {}
    cases_name = None
    tc = selection.get("test_cases") if isinstance(selection, dict) else None
    if isinstance(tc, str) and tc.startswith("file:"):
        cases_name = tc.removeprefix("file:").strip()
    elif "test-cases.toml" in members:
        cases_name = "test-cases.toml"
    if not cases_name:
        return {"ok": True, "provider_id": manifest.provider_id, "version": manifest.version, "cases": [], "errors": [], "warnings": ["no test cases found"]}
    if cases_name not in members:
        return {"ok": False, "provider_id": manifest.provider_id, "version": manifest.version, "cases": [], "errors": [f"test cases file missing: {cases_name}"]}

    cases_data = _load_toml_bytes(members[cases_name], cases_name)
    cases = _validate_test_cases(cases_data)

    # resolve rules for evaluation
    with tempfile.TemporaryDirectory(prefix="fpp-test-") as td:
        base = Path(td)
        for name, data in members.items():
            (base / name).write_bytes(data)
        error_template = selection.get("error_template") if isinstance(selection, dict) else None
        if not isinstance(error_template, str) or not error_template.strip():
            # try local error-rules.toml
            if "error-rules.toml" in members:
                rules = _load_toml_bytes(members["error-rules.toml"], "error-rules.toml")
            else:
                return {"ok": False, "provider_id": manifest.provider_id, "version": manifest.version, "cases": [], "errors": ["no error_template or error-rules.toml to test"]}
        else:
            resolved = resolve_error_template(
                error_template,
                base,
                parser_profile=selection.get("parser_profile") if isinstance(selection, dict) else None,
                error_overrides=selection.get("error_overrides") if isinstance(selection, dict) else None,
                package_local=True,
            )
            rules = resolved.data

    results = []
    errors = []
    for i, case in enumerate(cases, start=1):
        actual = evaluate_error_rules(rules, case["input"])
        expected = case.get("expect")
        ok = True
        if isinstance(expected, dict):
            for k, v in expected.items():
                if actual.get(k) != v:
                    ok = False
        results.append({"index": i, "id": case.get("id"), "ok": ok, "actual": actual, "expected": expected})
        if not ok:
            errors.append(f"case {i} ({case.get('id') or 'unnamed'}) failed")
    return {"ok": not errors, "provider_id": manifest.provider_id, "version": manifest.version, "cases": results, "errors": errors}


def _package_root(config_dir: Path | None = None) -> Path:
    base = config_dir or (Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "forgepath")
    return base / "provider-packages"


def _providers_root(config_dir: Path | None = None) -> Path:
    base = config_dir or (Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "forgepath")
    return base / "providers"


def _ensure_dirs(config_dir: Path | None = None) -> dict[str, Path]:
    root = _package_root(config_dir)
    paths = {
        "root": root,
        "installed": root / "installed",
        "staging": root / "staging",
        "backups": root / "backups",
        "providers": _providers_root(config_dir),
        "overrides": (config_dir or (Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "forgepath")) / "provider-overrides",
    }
    for p in paths.values():
        p.mkdir(parents=True, exist_ok=True)
    return paths


def pack_provider_package(source_dir: Path, output: Path) -> dict[str, Any]:
    source_dir = Path(source_dir)
    if not source_dir.is_dir():
        raise PackageError(f"Source directory not found: {source_dir}")
    members: dict[str, bytes] = {}
    for p in sorted(source_dir.iterdir()):
        if p.is_dir():
            continue
        if not _is_safe_name(p.name):
            continue
        if p.suffix.lower() not in ALLOWED_SUFFIXES and p.name not in ALLOWED_ROOT_FILES:
            continue
        members[p.name] = p.read_bytes()
    if not members:
        raise PackageError("No package files found")
    manifest = inspect_package_from_members(members)
    # build checksums
    checksums = {name: _sha256(data) for name, data in sorted(members.items()) if name != "checksums.json"}
    members["checksums.json"] = (json.dumps({"format_version": PACKAGE_FORMAT_VERSION, "files": checksums}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(members.items()):
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return {"ok": True, "output": str(output), "provider_id": manifest.provider_id, "version": manifest.version, "files": sorted(members)}


def inspect_package_from_members(members: dict[str, bytes]) -> PackageManifest:
    with tempfile.TemporaryDirectory(prefix="fpp-inspect-") as td:
        p = Path(td) / "pkg.fpp"
        with zipfile.ZipFile(p, "w") as zf:
            for name, data in members.items():
                zf.writestr(name, data)
        return inspect_package(p)


def install_provider_package(path: Path, *, config_dir: Path | None = None, force: bool = False) -> dict[str, Any]:
    members = _read_zip_members(path)
    manifest = inspect_package(path)
    validation = validate_package(path, verify_checksums=True)
    if not validation["ok"]:
        raise PackageError("Package validation failed: " + "; ".join(validation["errors"]))
    tests = run_package_tests(path)
    if not tests["ok"] and tests.get("cases"):
        raise PackageError("Package tests failed: " + "; ".join(tests.get("errors", [])))

    dirs = _ensure_dirs(config_dir)
    provider_dir = dirs["providers"] / manifest.provider_id
    backup_root = dirs["backups"] / manifest.provider_id
    staging = dirs["staging"] / f"{manifest.provider_id}-{manifest.version}-{os.getpid()}"
    installed_copy = dirs["installed"] / f"{manifest.provider_id}-{manifest.version}.fpp"
    rollback_meta = dirs["backups"] / manifest.provider_id / "current.json"

    if provider_dir.exists() and not force:
        # allow install as update/overwrite but keep backup; force not required, but keep flag for future
        pass

    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        for name, data in members.items():
            (staging / name).write_bytes(data)

        backup_root.mkdir(parents=True, exist_ok=True)
        if provider_dir.exists():
            ts_backup = backup_root / _next_backup_name(backup_root, f"backup-{manifest.version}")
            shutil.copytree(provider_dir, ts_backup)
            backup_target = ts_backup
        else:
            backup_target = None

        # atomic swap
        tmp_target = provider_dir.with_name(provider_dir.name + ".tmp")
        if tmp_target.exists():
            shutil.rmtree(tmp_target)
        shutil.copytree(staging, tmp_target)
        old_tmp = provider_dir.with_name(provider_dir.name + ".old")
        if old_tmp.exists():
            shutil.rmtree(old_tmp)
        replaced = provider_dir.exists()
        if replaced:
            provider_dir.replace(old_tmp)
        tmp_target.replace(provider_dir)
        if old_tmp.exists():
            shutil.rmtree(old_tmp)

        shutil.copy2(path, installed_copy)
        meta = {
            "provider_id": manifest.provider_id,
            "version": manifest.version,
            "main_file": manifest.main_file,
            "files": list(manifest.files),
            "backup": str(backup_target) if backup_target else None,
            "installed_fpp": str(installed_copy),
        }
        (provider_dir / ".forgepath-install.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        backup_root.mkdir(parents=True, exist_ok=True)
        (rollback_meta).write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return {"ok": True, **meta}
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _next_backup_name(root: Path, prefix: str) -> str:
    i = 1
    while True:
        name = f"{prefix}-{i}"
        if not (root / name).exists():
            return name
        i += 1


def list_installed_packages(config_dir: Path | None = None) -> list[dict[str, Any]]:
    dirs = _ensure_dirs(config_dir)
    out = []
    for p in sorted(dirs["providers"].iterdir()):
        if not p.is_dir():
            continue
        meta_path = p / ".forgepath-install.json"
        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        out.append({
            "provider_id": p.name,
            "version": meta.get("version"),
            "main_file": meta.get("main_file"),
            "path": str(p),
        })
    return out


def export_provider_package(provider_id: str, output: Path, *, config_dir: Path | None = None) -> dict[str, Any]:
    dirs = _ensure_dirs(config_dir)
    provider_dir = dirs["providers"] / provider_id
    if not provider_dir.is_dir():
        raise PackageError(f"Provider is not installed: {provider_id}")
    return pack_provider_package(provider_dir, output)


def remove_provider_package(provider_id: str, *, config_dir: Path | None = None, keep_backup: bool = True) -> dict[str, Any]:
    dirs = _ensure_dirs(config_dir)
    provider_dir = dirs["providers"] / provider_id
    if not provider_dir.exists():
        raise PackageError(f"Provider is not installed: {provider_id}")
    backup_root = dirs["backups"] / provider_id
    backup_root.mkdir(parents=True, exist_ok=True)
    backup_target = backup_root / _next_backup_name(backup_root, "removed")
    shutil.copytree(provider_dir, backup_target)
    shutil.rmtree(provider_dir)
    meta = {"ok": True, "provider_id": provider_id, "backup": str(backup_target)}
    (backup_root / "current.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return meta


def rollback_provider_package(provider_id: str, *, config_dir: Path | None = None) -> dict[str, Any]:
    dirs = _ensure_dirs(config_dir)
    provider_dir = dirs["providers"] / provider_id
    backup_root = dirs["backups"] / provider_id
    current = backup_root / "current.json"
    backup = None
    if current.exists():
        try:
            meta = json.loads(current.read_text(encoding="utf-8"))
            backup = meta.get("backup")
        except Exception:
            backup = None
    if not backup:
        # pick latest backup dir
        candidates = sorted([p for p in backup_root.iterdir() if p.is_dir() and p.name.startswith("backup-")]) if backup_root.exists() else []
        backup = str(candidates[-1]) if candidates else None
    if not backup or not Path(backup).exists():
        raise PackageError(f"No rollback backup found for {provider_id}")
    tmp_target = provider_dir.with_name(provider_dir.name + ".tmp")
    if tmp_target.exists():
        shutil.rmtree(tmp_target)
    shutil.copytree(backup, tmp_target)
    old_tmp = provider_dir.with_name(provider_dir.name + ".old")
    if provider_dir.exists():
        if old_tmp.exists():
            shutil.rmtree(old_tmp)
        provider_dir.replace(old_tmp)
    tmp_target.replace(provider_dir)
    if old_tmp.exists():
        shutil.rmtree(old_tmp)
    return {"ok": True, "provider_id": provider_id, "restored_from": backup}
