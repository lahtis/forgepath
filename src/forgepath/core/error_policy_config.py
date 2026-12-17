"""Resolve provider error templates, parser profiles and local overrides."""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

BUILTIN_ERROR_TEMPLATE = "builtin:openai-compatible"
BUILTIN_ERROR_TEMPLATES = {
    "builtin:openai-compatible": "openai-compatible.toml",
    "builtin:cloudflare": "cloudflare-error-rules.toml",
    "builtin:mistral": "openai-compatible.toml",
}
LEGACY_PATH_DEFAULTS = {
    "body_code_fields": ("error.code", "error.type", "code", "type"),
    "body_status_fields": ("status", "code"),
    "provider_code_fields": (),
}
PATH_ALIASES = {
    "body_code_fields": "code_paths",
    "body_status_fields": "status_paths",
    "provider_code_fields": "provider_code_paths",
}
_CORE = "core:defaults"
_MAX_INHERITANCE_DEPTH = 16


def local_reference(reference: str, base_dir: Path) -> Path:
    if not isinstance(reference, str) or not reference.removeprefix("file:").strip():
        raise ValueError("Expected a non-empty local file reference")
    path = reference.removeprefix("file:")
    if path.startswith("builtin:") or "://" in path:
        raise ValueError("Expected a local file reference")
    return (base_dir / Path(path).expanduser()).resolve()


def read_error_template(reference: str, base_dir: Path) -> tuple[bytes, str]:
    name = BUILTIN_ERROR_TEMPLATES.get(reference)
    if name is not None:
        return resources.files("forgepath.data").joinpath("error-rules").joinpath(name).read_bytes(), reference
    if reference.startswith("builtin:"):
        raise ValueError(f"Unknown built-in error template: {reference}")
    path = local_reference(reference, base_dir)
    return path.read_bytes(), str(path)


def load_builtin_error_template() -> bytes:
    return read_error_template(BUILTIN_ERROR_TEMPLATE, Path.cwd())[0]


def _read_document(content: bytes, source: str) -> dict[str, Any]:
    try:
        data = tomllib.loads(content.decode("utf-8"))
    except ValueError as exc:
        raise ValueError(f"{source}: {exc}") from exc
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError(f"{source}: expected schema_version = 1")
    return data


@dataclass
class ResolvedErrorTemplate:
    reference: str
    data: dict[str, Any] = field(default_factory=dict)
    parse_sources: dict[str, str] = field(default_factory=dict)
    rule_sources: dict[str, str] = field(default_factory=dict)
    disabled_rules: dict[str, str] = field(default_factory=dict)
    policy_sources: dict[str, dict[str, str]] = field(default_factory=dict)
    fallback_sources: dict[str, str] = field(default_factory=dict)
    _inputs: list[tuple[str, bytes]] = field(default_factory=list, repr=False)

    @property
    def sources(self) -> list[str]:
        return [source for source, _ in self._inputs]

    @property
    def sha256(self) -> str:
        # Keep the byte-for-byte digest for existing single-file selections.
        if len(self._inputs) == 1:
            return self._inputs[0][1].hex()
        digest = hashlib.sha256(b"forgepath-error-template-v1\x00")
        for _, checksum in self._inputs:
            digest.update(checksum)
        return digest.hexdigest()

    def describe(self) -> dict[str, Any]:
        parse = self.data.get("parse", {})
        defaults = {
            legacy: list(paths)
            for legacy, paths in LEGACY_PATH_DEFAULTS.items()
            if legacy not in parse and PATH_ALIASES[legacy] not in parse
        }
        if "retry_after_header" not in parse:
            defaults["retry_after_header"] = True
        if "trace_paths" not in parse:
            defaults["trace_paths"] = False
        return {
            "reference": self.reference,
            "sha256": self.sha256,
            "sources": self.sources,
            "parse": {**defaults, **parse},
            "rules": self.data["rule"],
            "policies": self.data["policy"],
            "fallback": self.data.get("fallback", {}),
            "origins": {
                "parse": {**dict.fromkeys(defaults, _CORE), **self.parse_sources},
                "rules": self.rule_sources,
                "disabled_rules": self.disabled_rules,
                "policies": self.policy_sources,
                "fallback": self.fallback_sources,
            },
        }

    def apply_parse(self, parse: Any, source: str) -> None:
        if not isinstance(parse, dict):
            raise ValueError(f"{source}: expected a parse table")
        current = self.data.setdefault("parse", {})
        updates = dict(parse)
        for legacy, typed in PATH_ALIASES.items():
            superseded = None
            if typed in updates:
                superseded = legacy
            elif legacy in updates:
                superseded = typed
            if superseded is not None:
                updates.pop(superseded, None)
                current.pop(superseded, None)
                self.parse_sources.pop(superseded, None)
        current.update(updates)
        self.parse_sources.update(dict.fromkeys(updates, source))

    def apply_layer(self, layer: dict[str, Any], source: str) -> None:
        structured = {"parse", "rule", "policy", "fallback", "extends", "parser_profile", "disable_rules"}
        self.data.update({key: value for key, value in layer.items() if key not in structured})
        if "parse" in layer:
            self.apply_parse(layer["parse"], source)
        if "fallback" in layer:
            fallback = layer["fallback"]
            if not isinstance(fallback, dict):
                raise ValueError(f"{source}: expected a fallback table")
            self.data.setdefault("fallback", {}).update(fallback)
            self.fallback_sources.update(dict.fromkeys(fallback, source))
        if "policy" in layer:
            policy = layer["policy"]
            if not isinstance(policy, dict):
                raise ValueError(f"{source}: expected a policy table")
            current = self.data.setdefault("policy", {})
            for code, options in policy.items():
                if not isinstance(options, dict):
                    raise ValueError(f"{source}: expected a policy table for {code}")
                current.setdefault(code, {}).update(options)
                self.policy_sources.setdefault(code, {}).update(dict.fromkeys(options, source))
        if "rule" in layer or "disable_rules" in layer:
            self._apply_rules(layer, source)

    def _apply_rules(self, layer: dict[str, Any], source: str) -> None:
        rules = layer.get("rule", [])
        disabled = layer.get("disable_rules", [])
        if not isinstance(rules, list) or not isinstance(disabled, list):
            raise ValueError(f"{source}: expected rule and disable_rules arrays")
        if not all(isinstance(rule, dict) and isinstance(rule.get("id"), str) and rule["id"] for rule in rules):
            raise ValueError(f"{source}: expected rules with non-empty string IDs")
        if not all(isinstance(rule_id, str) and rule_id for rule_id in disabled):
            raise ValueError(f"{source}: disable_rules must contain non-empty rule IDs")
        overrides = {rule["id"]: rule for rule in rules}
        removed = set(disabled)
        if len(overrides) != len(rules) or len(removed) != len(disabled):
            raise ValueError(f"{source}: duplicate rule IDs in the same layer")
        if removed & overrides.keys():
            raise ValueError(f"{source}: a rule cannot be defined and disabled in the same layer")
        inherited = self.data.get("rule", [])
        inherited_ids = {rule["id"] for rule in inherited}
        if removed - inherited_ids:
            raise ValueError(f"{source}: cannot disable unknown rules: {', '.join(sorted(removed - inherited_ids))}")
        self.data["rule"] = [rule for rule in rules if rule["id"] not in inherited_ids] + [
            overrides.get(rule["id"], rule) for rule in inherited if rule["id"] not in removed
        ]
        for rule_id in removed:
            self.rule_sources.pop(rule_id)
            self.disabled_rules[rule_id] = source
        for rule_id in overrides:
            self.disabled_rules.pop(rule_id, None)
            self.rule_sources[rule_id] = source


def resolve_error_template(
    reference: str,
    base_dir: Path,
    *,
    parser_profile: str | None = None,
    error_overrides: str | None = None,
    package_local: bool = False,
) -> ResolvedErrorTemplate:
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError("Expected a non-empty error template reference")
    def resolve_local(ref: str, directory: Path) -> Path:
        path = local_reference(ref, directory)
        if package_local and path.parent != base_dir.resolve():
            raise ValueError(f"Package reference must stay inside the package: {ref}")
        return path

    def read_template(ref: str, directory: Path) -> tuple[bytes, str]:
        if not package_local or ref.startswith("builtin:"):
            return read_error_template(ref, directory)
        path = resolve_local(ref, directory)
        return path.read_bytes(), str(path)

    content, source = read_template(reference, base_dir)
    resolved = ResolvedErrorTemplate(source)

    def apply_profile(profile: str, directory: Path) -> None:
        path = resolve_local(profile, directory)
        raw = path.read_bytes()
        parsed = _read_document(raw, str(path))
        if set(parsed) != {"schema_version", "parse"}:
            raise ValueError(f"{path}: expected a parser profile containing only schema_version and parse")
        resolved._inputs.append((str(path), hashlib.sha256(raw).digest()))
        resolved.apply_parse(parsed["parse"], str(path))

    def apply_template(raw: bytes, origin: str, chain: tuple[str, ...], *, override: bool = False) -> None:
        if origin in chain:
            raise ValueError(f"Error template inheritance cycle at {origin}")
        if len(chain) >= _MAX_INHERITANCE_DEPTH:
            raise ValueError("Error template inheritance depth exceeded")
        layer = _read_document(raw, origin)
        directory = Path(origin).parent if not origin.startswith("builtin:") else base_dir
        if "extends" in layer:
            parent = layer["extends"]
            if override or not isinstance(parent, str) or not parent.strip():
                raise ValueError(f"{origin}: extends needs a template reference in an inherited template")
            parent_data, parent_source = read_template(parent, directory)
            apply_template(parent_data, parent_source, (*chain, origin))
        if "parser_profile" in layer:
            apply_profile(layer["parser_profile"], directory)
        resolved._inputs.append((origin, hashlib.sha256(raw).digest()))
        resolved.apply_layer(layer, origin)

    apply_template(content, source, ())
    if parser_profile is not None:
        apply_profile(parser_profile, base_dir)
    if error_overrides is not None:
        override_path = resolve_local(error_overrides, base_dir)
        apply_template(override_path.read_bytes(), str(override_path), (), override=True)
    return resolved
