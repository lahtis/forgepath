"""Load opt-in provider policies and interpret normalized HTTP error inputs."""

from __future__ import annotations

import json
import math
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .error_policy_config import (
    BUILTIN_ERROR_TEMPLATE as BUILTIN_ERROR_TEMPLATE,
)
from .error_policy_config import (
    BUILTIN_ERROR_TEMPLATES as BUILTIN_ERROR_TEMPLATES,
)
from .error_policy_config import (
    LEGACY_PATH_DEFAULTS,
    ResolvedErrorTemplate,
    resolve_error_template,
)
from .error_policy_config import (
    load_builtin_error_template as load_builtin_error_template,
)
from .error_policy_config import (
    read_error_template as read_error_template,
)
from .error_profile import MISSING, PathSegment, read_path, valid_path, value_state
from .error_rules import evaluate_error_rules, validate_error_rules
from .errors.models import NormalizedError
from .errors.parser import is_http_error_status, is_retryable_error, is_temporary_error
from .redaction import scrub_secret_text
from .utils.safe_http_common import ERROR_CODE_HEADER


def _positive_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 and math.isfinite(value)


def parse_provider_error_template(content: bytes) -> dict[str, Any]:
    data = tomllib.loads(content.decode("utf-8"))
    if data.keys() & {"extends", "parser_profile", "disable_rules"}:
        raise ValueError("Resolve the error template from its file to apply its layers")
    return _validate_provider_error_template(data)


def _validate_provider_error_template(data: dict[str, Any]) -> dict[str, Any]:
    validate_error_rules(data)
    if not isinstance(data.get("kind"), str) or not data["kind"].strip():
        raise ValueError("The error template needs a kind")
    parse = data.get("parse", {})
    if not isinstance(parse, dict):
        raise ValueError("Expected an error template parse table")
    for key in ("body_code_fields", "body_status_fields", "provider_code_fields"):
        if key in parse and (
            not isinstance(parse[key], list)
            or not all(isinstance(path, str) and all(path.split(".")) for path in parse[key])
        ):
            raise ValueError(f"parse.{key} must be a list of dotted field names")
    for key in ("code_paths", "status_paths", "provider_code_paths", "message_paths"):
        if key in parse and (
            not isinstance(parse[key], list) or not all(valid_path(path) for path in parse[key])
        ):
            raise ValueError(f"parse.{key} must be a list of non-empty typed paths")
    if "trace_paths" in parse and not isinstance(parse["trace_paths"], bool):
        raise ValueError("parse.trace_paths must be a boolean")
    if "body_code_header" in parse:
        header = parse["body_code_header"]
        if not isinstance(header, str) or header.lower() != ERROR_CODE_HEADER.lower():
            raise ValueError(f"parse.body_code_header must be {ERROR_CODE_HEADER}")
    if "retry_after_header" in parse and not isinstance(parse["retry_after_header"], bool):
        raise ValueError("parse.retry_after_header must be a boolean")
    for code, policy in data["policy"].items():
        if not isinstance(policy, dict):
            raise ValueError(f"Expected a policy table for {code}")
        cooldown = policy.get("cooldown")
        if cooldown not in (None, "none", "max", "service_wait", "quarantine", "transient"):
            raise ValueError(f"Unsupported cooldown for {code}: {cooldown}")
        if policy.get("retry_after") not in (None, "floor", "ignore", "use_capped"):
            raise ValueError(f"Unsupported Retry-After policy for {code}")
        for key in ("temporary", "retryable", "backoff_growth"):
            if key in policy and not isinstance(policy[key], bool):
                raise ValueError(f"policy.{code}.{key} must be a boolean")
        required = {
            "service_wait": ("cap_hours", "default_hours"),
            "quarantine": ("quarantine_hours",),
        }.get(cooldown, ())
        for key in required:
            if not _positive_number(policy.get(key)) or not math.isfinite(3600.0 * policy[key]):
                raise ValueError(f"policy.{code}.{key} must be a positive finite number of hours")
        if "base_max_seconds" in policy and not _positive_number(policy["base_max_seconds"]):
            raise ValueError(f"policy.{code}.base_max_seconds must be a positive finite number")
        clamp = policy.get("base_clamp_seconds")
        if clamp is not None and (
            not isinstance(clamp, list) or len(clamp) != 2
            or not all(_positive_number(value) for value in clamp) or clamp[0] > clamp[1]
        ):
            raise ValueError(f"policy.{code}.base_clamp_seconds must contain two ordered positive numbers")
    return data


def load_resolved_error_template(
    reference: str, base_dir: Path, *, entry: Mapping[str, Any],
) -> ResolvedErrorTemplate:
    links = {}
    for key in ("parser_profile", "error_overrides"):
        if key in entry:
            if not isinstance(entry[key], str) or not entry[key].strip():
                raise ValueError(f"{key} must be a non-empty local file reference")
            links[key] = entry[key]
    resolved = resolve_error_template(reference, base_dir, **links)
    digest = entry.get("error_template_sha256")
    if digest is not None and digest != resolved.sha256:
        raise ValueError("The error template has changed since it was selected")
    _validate_provider_error_template(resolved.data)
    return resolved


def _paths(
    parse: Mapping[str, Any], key: str, legacy: str, defaults: tuple[str, ...] = (),
) -> Sequence[Sequence[PathSegment]]:
    if key in parse:
        return parse[key]
    return [path.split(".") for path in parse.get(legacy, defaults)]


def _first_field(
    payload: Mapping[str, Any], paths: Sequence[Sequence[PathSegment]],
    accepts: Callable[[Any], bool], diagnostics: dict[str, Any] | None = None, *, label: str,
) -> Any:
    missed = []
    for path in paths:
        value = read_path(payload, path)
        accepted = accepts(value)
        if diagnostics is not None and (accepted or len(missed) < 3):
            display_path: list[PathSegment] = [
                scrub_secret_text(segment)[:64] if isinstance(segment, str) else segment
                for segment in path[:8]
            ]
            if accepted:
                diagnostics[label] = {"selected": display_path, "misses": missed}
            else:
                missed.append({"path": json.dumps(display_path, ensure_ascii=False), "state": value_state(value)})
        if accepted:
            return value
    if diagnostics is not None and missed:
        diagnostics[label] = {"misses": missed}
    return MISSING


def _is_code(value: Any) -> bool:
    return type(value) in (str, int) and value != ""


def _collect_attempt_statuses(payload: Mapping[str, Any], parse: Mapping[str, Any]) -> list[int]:
    raw_paths = parse.get("attempts_status_fields", ["attempts[].status"])
    if not isinstance(raw_paths, list):
        return []
    out: list[int] = []
    for raw in raw_paths:
        if not isinstance(raw, str) or not raw:
            continue
        if raw.count("[]") == 1:
            left, right = raw.split("[]", 1)
            arr_name = left.strip(".")
            field = right.lstrip(".")
            arr = payload.get(arr_name) if arr_name and "." not in arr_name else read_path(payload, [s for s in arr_name.split(".") if s])
            if not isinstance(arr, list):
                continue
            for item in arr:
                if not isinstance(item, Mapping):
                    continue
                value = read_path(item, [s for s in field.split(".") if s]) if field else MISSING
                if type(value) is int:
                    out.append(value)
            continue
        value = read_path(payload, [s for s in raw.split(".") if s])
        if type(value) is int:
            out.append(value)
        elif isinstance(value, list):
            out.extend(v for v in value if type(v) is int)
    seen: set[int] = set()
    uniq: list[int] = []
    for v in out:
        if v not in seen:
            seen.add(v)
            uniq.append(v)
    return uniq


@dataclass(frozen=True)
class ErrorPolicyMatch:
    rule_id: str | None
    options: Mapping[str, Any]
    use_retry_after: bool


@dataclass(frozen=True)
class ProviderErrorPolicy:
    template: str
    provider: str
    data: dict[str, Any]
    resolution: ResolvedErrorTemplate | None = None

    def embedded_profile_status(self, payload: Mapping[str, Any], wire_status: int | None) -> int | None:
        parse = self.data.get("parse", {})
        if "status_paths" not in parse or wire_status is None or not 200 <= wire_status < 300:
            return None
        value = _first_field(payload, parse["status_paths"], is_http_error_status, label="status")
        return int(value) if value is not MISSING else None

    @classmethod
    def load(cls, template: str, entry: object, endpoint: str, base_dir: Path) -> ProviderErrorPolicy:
        if not isinstance(entry, dict):
            raise ValueError(f"Provider {endpoint!r} references an unknown router template: {template}")
        endpoints = entry.get("endpoints")
        if not isinstance(endpoints, list) or endpoint not in endpoints:
            raise ValueError(f"Provider {endpoint!r} is not listed in router template {template!r}")
        reference = entry.get("error_template")
        provider = entry.get("provider")
        if not isinstance(reference, str) or not reference.strip() or not isinstance(provider, str) or not provider.strip():
            raise ValueError(f"Router template {template!r} needs provider and error_template")
        try:
            resolved = load_resolved_error_template(reference, base_dir, entry=entry)
        except (OSError, ValueError, OverflowError) as exc:
            raise ValueError(f"Provider {endpoint!r} cannot load error policy {template!r}: {exc}") from exc
        return cls(template, provider, resolved.data, resolved)

    def apply(
        self, norm: NormalizedError, *, http_exception: bool,
        error_code_header: str | None = None, text_misses: list[str] | None = None,
        trace_paths: dict[str, Any] | None = None, model: str | None = None,
        request_meta: Mapping[str, Any] | None = None, exception_type: str | None = None,
    ) -> tuple[NormalizedError, ErrorPolicyMatch | None]:
        parse = self.data.get("parse", {})
        payload = norm.details or {}
        if http_exception:
            payload = payload.get("response")
        if not isinstance(payload, Mapping):
            payload = {}
        diagnostics = trace_paths if parse.get("trace_paths") else None
        code = _first_field(
            payload, _paths(parse, "code_paths", "body_code_fields", LEGACY_PATH_DEFAULTS["body_code_fields"]),
            _is_code, diagnostics, label="code",
        )
        upstream = _first_field(
            payload, _paths(parse, "provider_code_paths", "provider_code_fields"),
            _is_code, diagnostics, label="provider_code",
        )
        message = _first_field(
            payload, parse.get("message_paths", ()), lambda value: isinstance(value, str) and bool(value),
            diagnostics, label="message",
        )
        header_code = error_code_header if parse.get("body_code_header") else None
        parsed_body_code = str(code) if code is not MISSING else None
        body_code = parsed_body_code or header_code or norm.provider_code
        if diagnostics is not None:
            if parsed_body_code is not None:
                diagnostics["code_source"] = "body"
            elif header_code is not None:
                diagnostics["code_source"] = "header"
            elif norm.provider_code is not None:
                diagnostics["code_source"] = "normalized"
        provider_code = str(upstream) if upstream is not MISSING else None
        text = scrub_secret_text(message) if message is not MISSING else norm.message
        wire_status = norm.response_http_status or norm.http_status
        status = wire_status
        if status is not None and 200 <= status < 300:
            body_status = _first_field(
                payload, _paths(parse, "status_paths", "body_status_fields", LEGACY_PATH_DEFAULTS["body_status_fields"]),
                is_http_error_status, diagnostics, label="status",
            )
            status = int(body_status) if body_status is not MISSING else norm.http_status
        attempts_statuses = _collect_attempt_statuses(payload, parse)
        case = {
            "status": status, "http_status": wire_status, "body_code": body_code,
            "provider_code": provider_code, "text": text, "provider": self.provider, "model": model,
            "body": payload, "headers": {"x-error-code": error_code_header} if error_code_header else {},
            "request": request_meta or {}, "exception": {"type": exception_type} if exception_type else {},
            "attempts_statuses": attempts_statuses,
        }
        match = evaluate_error_rules(
            self.data, {key: value for key, value in case.items() if value is not None},
            text_misses=text_misses,
        )
        code = match["code"]
        if code is None:
            return norm, None
        policy = self.data["policy"][code]
        use_retry_after = parse.get("retry_after_header", True) and policy.get("retry_after") != "ignore"
        return replace(
            norm,
            code=code,
            message=text,
            provider_code=parsed_body_code or norm.provider_code,
            http_status=status,
            response_http_status=wire_status if wire_status != status else None,
            temporary=policy.get("temporary", is_temporary_error(code)),
            retryable=policy.get("retryable", is_retryable_error(code)),
            retry_after=norm.retry_after if use_retry_after else None,
        ), ErrorPolicyMatch(match["rule_id"], policy, use_retry_after)
