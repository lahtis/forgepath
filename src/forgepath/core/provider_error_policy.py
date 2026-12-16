"""Load opt-in provider policies and interpret normalized HTTP error inputs."""

from __future__ import annotations

import hashlib
import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from importlib import resources
from pathlib import Path
from typing import Any

from .error_rules import evaluate_error_rules, validate_error_rules
from .errors.models import NormalizedError
from .errors.parser import is_http_error_status, is_retryable_error, is_temporary_error
from .utils.safe_http_common import ERROR_CODE_HEADER

BUILTIN_ERROR_TEMPLATE = "builtin:openai-compatible"
BUILTIN_ERROR_TEMPLATES = {
    "builtin:openai-compatible": "openai-compatible.toml",
    "builtin:cloudflare": "cloudflare-error-rules.toml",
    "builtin:mistral": "openai-compatible.toml",
}


def _read_builtin_error_template(name: str) -> bytes:
    return resources.files("forgepath.data").joinpath("error-rules").joinpath(name).read_bytes()


def load_builtin_error_template() -> bytes:
    return _read_builtin_error_template(BUILTIN_ERROR_TEMPLATES[BUILTIN_ERROR_TEMPLATE])


def read_error_template(reference: str, base_dir: Path) -> tuple[bytes, str]:
    name = BUILTIN_ERROR_TEMPLATES.get(reference)
    if name is not None:
        return _read_builtin_error_template(name), reference
    if reference.startswith("builtin:"):
        raise ValueError(f"Unknown built-in error template: {reference}")
    path = (base_dir / Path(reference).expanduser()).resolve()
    return path.read_bytes(), str(path)


def _positive_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 and math.isfinite(value)


def parse_provider_error_template(content: bytes) -> dict[str, Any]:
    data = tomllib.loads(content.decode("utf-8"))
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


def _read_fields(payload: Mapping[str, Any], paths: list[str]):
    for path in paths:
        value = payload
        for key in path.split("."):
            if isinstance(value, Mapping):
                value = value.get(key)
            elif isinstance(value, list) and key.isascii() and key.isdecimal():
                try:
                    value = value[int(key)]
                except (IndexError, ValueError):
                    value = None
                    break
            else:
                value = None
                break
        yield value


def _read_code(payload: Mapping[str, Any], paths: list[str]) -> str | None:
    return next(
        (str(value) for value in _read_fields(payload, paths) if type(value) in (str, int) and value != ""),
        None,
    )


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
            content, _ = read_error_template(reference, base_dir)
            digest = entry.get("error_template_sha256")
            if digest is not None and digest != hashlib.sha256(content).hexdigest():
                raise ValueError("The error template has changed since it was selected")
            data = parse_provider_error_template(content)
        except (OSError, ValueError, OverflowError) as exc:
            raise ValueError(f"Provider {endpoint!r} cannot load error policy {template!r}: {exc}") from exc
        return cls(template, provider, data)

    def apply(
        self, norm: NormalizedError, *, http_exception: bool,
        error_code_header: str | None = None, text_misses: list[str] | None = None,
    ) -> tuple[NormalizedError, ErrorPolicyMatch | None]:
        parse = self.data.get("parse", {})
        payload = norm.details or {}
        if http_exception:
            payload = payload.get("response")
        if not isinstance(payload, Mapping):
            payload = {}
        code_fields = parse.get("body_code_fields", ["error.code", "error.type", "code", "type"])
        header_code = error_code_header if parse.get("body_code_header") else None
        parsed_body_code = _read_code(payload, code_fields)
        body_code = parsed_body_code or header_code or norm.provider_code
        provider_code = _read_code(payload, parse.get("provider_code_fields", []))
        wire_status = norm.response_http_status or norm.http_status
        status = wire_status
        if status is not None and 200 <= status < 300:
            status = next(
                (int(value) for value in _read_fields(payload, parse.get("body_status_fields", ["status", "code"]))
                 if is_http_error_status(value)),
                norm.http_status,
            )
        match = evaluate_error_rules(
            self.data,
            {
                "status": status, "body_code": body_code, "provider_code": provider_code,
                "text": norm.message, "provider": self.provider,
            },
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
            provider_code=parsed_body_code or norm.provider_code,
            http_status=status,
            response_http_status=wire_status if wire_status != status else None,
            temporary=policy.get("temporary", is_temporary_error(code)),
            retryable=policy.get("retryable", is_retryable_error(code)),
            retry_after=norm.retry_after if use_retry_after else None,
        ), ErrorPolicyMatch(match["rule_id"], policy, use_retry_after)
