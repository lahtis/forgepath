#!/usr/bin/env python3
"""Check Forgepath error-rule TOML files against the project standard.

Usage:
  python3 scripts/check_error_rules.py
  python3 scripts/check_error_rules.py src/forgepath/data/error-rules/vaaya-error-rules.toml
  python3 scripts/check_error_rules.py --fix

Checks structural conventions used by provider error-rule templates:
- TOML parses
- schema_version/kind/status/parse/rule/fallback/policy present
- parse contains body_code_fields, body_status_fields, retry_after_header
- rule entries have string id/when/code and unique ids
- fallback.code present
- every emitted code has a policy entry
- policy fields/cooldown values use known names
- optional: runs forgepath.core.error_rules.validate_error_rules when available

With --fix, applies only safe deterministic fixes (currently: missing top-level
status -> adds `status = "draft"` after kind).
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

ALLOWED_TOP_LEVEL = {"schema_version", "kind", "status", "parse", "rule", "fallback", "policy"}
ALLOWED_PARSE_KEYS = {
    "body_code_fields",
    "body_status_fields",
    "retry_after_header",
    "provider_code_fields",
    "provider_code_paths",
    "code_paths",
    "status_paths",
    "body_code_header",
}
ALLOWED_POLICY_KEYS = {
    "affects_quality",
    "backoff_growth",
    "base_clamp_seconds",
    "base_max_seconds",
    "cap_hours",
    "cooldown",
    "default_hours",
    "hint",
    "node_breaker",
    "quarantine_hours",
    "retry_after",
    "retryable",
    "scope",
    "temporary",
}
ALLOWED_COOLDOWNS = {"none", "transient", "max", "service_wait", "quarantine"}
ALLOWED_RETRY_AFTER = {"floor", "ignore", "use_capped"}


def _err(errors: list[str], path: Path, message: str) -> None:
    errors.append(f"{path}: {message}")


def check_file(path: Path, *, require_status: bool = True) -> list[str]:
    errors: list[str] = []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"{path}: TOML parse error: {exc}"]

    if not isinstance(data, dict):
        return [f"{path}: top-level TOML must be a table"]

    extra = set(data.keys()) - ALLOWED_TOP_LEVEL
    if extra:
        _err(errors, path, f"unknown top-level keys: {sorted(extra)}")

    if data.get("schema_version") != 1:
        _err(errors, path, "schema_version must be 1")
    if not isinstance(data.get("kind"), str) or not data.get("kind", "").strip():
        _err(errors, path, "kind must be a non-empty string")
    if require_status:
        if not isinstance(data.get("status"), str) or not data.get("status", "").strip():
            _err(errors, path, "status must be a non-empty string (e.g. draft)")
    elif "status" in data and (not isinstance(data.get("status"), str) or not data.get("status", "").strip()):
        _err(errors, path, "status must be a non-empty string when present")

    parse = data.get("parse")
    if not isinstance(parse, dict):
        _err(errors, path, "missing [parse] table")
    else:
        extra_parse = set(parse.keys()) - ALLOWED_PARSE_KEYS
        if extra_parse:
            _err(errors, path, f"unknown parse keys: {sorted(extra_parse)}")
        for key in ("body_code_fields", "body_status_fields"):
            value = parse.get(key)
            if not isinstance(value, list) or not value or not all(isinstance(item, str) and item for item in value):
                _err(errors, path, f"parse.{key} must be a non-empty string list")
        if not isinstance(parse.get("retry_after_header"), bool):
            _err(errors, path, "parse.retry_after_header must be a boolean")

    rules = data.get("rule")
    if not isinstance(rules, list) or not rules:
        _err(errors, path, "missing [[rule]] entries")
        rules = [] if not isinstance(rules, list) else rules

    seen_ids: set[str] = set()
    codes: list[str] = []
    for index, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            _err(errors, path, f"rule #{index} must be a table")
            continue
        rule_id = rule.get("id")
        code = rule.get("code")
        when = rule.get("when")
        if not isinstance(rule_id, str) or not rule_id.strip():
            _err(errors, path, f"rule #{index} missing non-empty string id")
        elif rule_id in seen_ids:
            _err(errors, path, f"duplicate rule id: {rule_id}")
        else:
            seen_ids.add(rule_id)
        if not isinstance(code, str) or not code.strip():
            _err(errors, path, f"rule {rule_id!r} missing non-empty string code")
        else:
            codes.append(code)
        if not isinstance(when, dict) or not when:
            _err(errors, path, f"rule {rule_id!r} missing non-empty when table")
        if "provider" in rule and (not isinstance(rule["provider"], str) or not rule["provider"].strip()):
            _err(errors, path, f"rule {rule_id!r} provider must be a non-empty string")

    fallback = data.get("fallback")
    if not isinstance(fallback, dict) or not isinstance(fallback.get("code"), str) or not fallback.get("code", "").strip():
        _err(errors, path, "fallback.code must be a non-empty string")
    else:
        codes.append(fallback["code"])
        extra_fb = set(fallback.keys()) - {"code"}
        if extra_fb:
            _err(errors, path, f"unknown fallback keys: {sorted(extra_fb)}")

    policies = data.get("policy")
    if not isinstance(policies, dict) or not policies:
        _err(errors, path, "missing [policy.*] table")
        policies = {} if not isinstance(policies, dict) else policies

    for code in sorted(set(codes)):
        if code not in policies:
            _err(errors, path, f"missing policy for emitted code: {code}")
        elif not isinstance(policies.get(code), dict):
            _err(errors, path, f"policy.{code} must be a table")

    for name, policy in policies.items():
        if not isinstance(name, str) or not name:
            _err(errors, path, "policy key must be a non-empty string")
            continue
        if not isinstance(policy, dict):
            _err(errors, path, f"policy.{name} must be a table")
            continue
        extra_policy = set(policy.keys()) - ALLOWED_POLICY_KEYS
        if extra_policy:
            _err(errors, path, f"policy.{name} has unknown keys: {sorted(extra_policy)}")
        cooldown = policy.get("cooldown")
        if cooldown is not None and cooldown not in ALLOWED_COOLDOWNS:
            _err(errors, path, f"policy.{name} has invalid cooldown: {cooldown!r}")
        retry_after = policy.get("retry_after")
        if retry_after is not None and retry_after not in ALLOWED_RETRY_AFTER:
            _err(errors, path, f"policy.{name} has invalid retry_after: {retry_after!r}")
        for bool_key in ("temporary", "retryable", "backoff_growth", "affects_quality", "node_breaker"):
            if bool_key in policy and not isinstance(policy[bool_key], bool):
                _err(errors, path, f"policy.{name}.{bool_key} must be boolean")
        for int_key in ("cap_hours", "default_hours", "base_max_seconds", "quarantine_hours"):
            if int_key in policy and not isinstance(policy[int_key], int):
                _err(errors, path, f"policy.{name}.{int_key} must be integer")
        if "base_clamp_seconds" in policy:
            value = policy["base_clamp_seconds"]
            if (
                not isinstance(value, list)
                or len(value) != 2
                or not all(isinstance(item, int) for item in value)
            ):
                _err(errors, path, f"policy.{name}.base_clamp_seconds must be [int, int]")

    # Optional: run the project's own validator for deeper rule-condition checks.
    try:
        repo_src = Path(__file__).resolve().parents[1] / "src"
        if str(repo_src) not in sys.path:
            sys.path.insert(0, str(repo_src))
        from forgepath.core.error_rules import validate_error_rules

        validate_error_rules(data)
    except Exception as exc:
        _err(errors, path, f"core validator: {exc}")

    return errors


def default_files(repo_root: Path) -> list[Path]:
    rules_dir = repo_root / "src/forgepath/data/error-rules"
    files = list(rules_dir.glob("*-error-rules.toml"))
    files.extend(rules_dir.glob("*-error-rules-template.toml"))
    return sorted(set(files))


def apply_fixes(path: Path, *, require_status: bool = True) -> list[str]:
    fixes: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
        data = tomllib.loads(text)
    except Exception:
        return fixes
    if not isinstance(data, dict):
        return fixes

    changed = text
    if require_status and (not isinstance(data.get("status"), str) or not data.get("status", "").strip()):
        kind_line = None
        for line in changed.splitlines():
            if line.startswith("kind = "):
                kind_line = line
                break
        if kind_line and "\nstatus = " not in changed:
            changed = changed.replace(kind_line + "\n", kind_line + '\nstatus = "draft"\n', 1)
            fixes.append('added status = "draft"')

    if changed != text:
        path.write_text(changed, encoding="utf-8")
    return fixes


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="TOML files to check (default: packaged *-error-rules*.toml templates)")
    parser.add_argument(
        "--no-require-status",
        action="store_true",
        help="Do not require top-level status (useful for base templates)",
    )
    parser.add_argument(
        "--fix",
        action="store_true",
        help="Apply safe deterministic fixes and re-check",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    if args.paths:
        files = [Path(p) for p in args.paths]
    else:
        files = default_files(repo_root)

    if not files:
        print("No files to check.", file=sys.stderr)
        return 2

    all_errors: list[str] = []
    for path in files:
        require_status = not args.no_require_status
        # Base template openai-compatible.toml intentionally has no status in some versions;
        # keep strict for provider *-error-rules.toml by default.
        if path.name == "openai-compatible.toml" and not args.paths:
            require_status = False
        fixes: list[str] = []
        if args.fix:
            fixes = apply_fixes(path, require_status=require_status)
        errors = check_file(path, require_status=require_status)
        all_errors.extend(errors)
        status = "OK" if not errors else f"FAIL ({len(errors)} errors)"
        print(f"{status}: {path}")
        for fix in fixes:
            print(f"  - fixed: {fix}")
        for error in errors:
            print(f"  - {error}")

    if all_errors:
        print(f"\n{len(all_errors)} error(s) in {len(files)} file(s).", file=sys.stderr)
        return 1

    print(f"\nAll {len(files)} file(s) passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
