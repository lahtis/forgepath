"""Provider quota catalogs used alongside live quota observations."""

from __future__ import annotations

import json
import math
import re
import tempfile
import time
import urllib.request
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any

from .utils.safe_http import safe_urlopen
from .utils.safe_http_common import SafeHTTPError

DEFAULT_REMOTE_BASE_URLS = (
    "https://codeberg.org/lahtis/forgepath/raw/branch/main/limits",
    "https://raw.githubusercontent.com/lahtis/forgepath/main/limits",
)

LimitValue = int | float | None


@dataclass(frozen=True)
class TierLimits:
    rpm: int | None = None
    rpd: int | None = None
    tpm: int | None = None
    audio_minutes_per_hour: float | None = None
    audio_minutes_per_day: float | None = None
    model_overrides: dict[str, dict[str, LimitValue]] = field(default_factory=dict)
    rps: float | None = None
    description: str | None = None
    models: dict[str, dict[str, LimitValue]] = field(default_factory=dict)
    ipm: int | None = None
    concurrent_sessions: int | None = None
    batch_enqueued_tokens: int | None = None
    spend_usd_per_10_minutes: float | None = None
    monthly_billing_cap_usd: float | None = None
    tpd: int | None = None
    audio_minutes_per_minute: float | None = None
    concurrent_requests: int | None = None
    max_queued_requests: int | None = None
    shared_limits: dict[str, LimitValue] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderConfig:
    default_tier: str
    tiers: dict[str, TierLimits]
    provider: str | None = None
    tier_thresholds: dict[str, float] = field(default_factory=dict)
    notes: dict[str, Any] = field(default_factory=dict)
    updated_at: str | None = None


@dataclass(frozen=True)
class EffectiveLimits:
    provider: str
    tier: str
    model: str | None
    description: str | None = None
    rps: float | None = None
    rpm: int | None = None
    rpd: int | None = None
    tpm: int | None = None
    audio_minutes_per_hour: float | None = None
    audio_minutes_per_day: float | None = None
    ipm: int | None = None
    concurrent_sessions: int | None = None
    batch_enqueued_tokens: int | None = None
    spend_usd_per_10_minutes: float | None = None
    monthly_billing_cap_usd: float | None = None
    tpd: int | None = None
    audio_minutes_per_minute: float | None = None
    concurrent_requests: int | None = None
    max_queued_requests: int | None = None
    shared_limits: dict[str, LimitValue] = field(default_factory=dict)


DEFAULT_PROVIDERS: dict[str, ProviderConfig] = {
    "groq": ProviderConfig(
        provider="groq",
        default_tier="free",
        tiers={
            "free": TierLimits(
                rpm=10,
                rpd=100,
                tpm=None,
                audio_minutes_per_hour=30.0,
                audio_minutes_per_day=120.0,
                model_overrides={},
            ),
            "developer": TierLimits(),
        },
    ),
    "xai": ProviderConfig(
        provider="xai",
        default_tier="tier_0",
        tiers={"tier_0": TierLimits()},
    ),
    "gemini": ProviderConfig(
        provider="gemini",
        default_tier="free",
        tiers={
            "free": TierLimits(
                description="Free tier",
                models={
                    "gemini-3.8-flash": {"rpm": None, "tpm": None, "rpd": None},
                },
            ),
            "tier_1": TierLimits(description="Tier 1 (linked active billing account)"),
            "tier_2": TierLimits(description="Tier 2 (billing history and payment age)"),
            "tier_3": TierLimits(description="Tier 3 (billing history and payment age)"),
        },
        notes={
            "quota_source": "https://aistudio.google.com/rate-limit",
            "quota_scope": "project",
            "rpd_reset": "Midnight in America/Los_Angeles",
        },
    ),
    "openai": ProviderConfig(
        provider="openai",
        default_tier="free",
        tiers={tier: TierLimits() for tier in ("free", "build", "launch", "grow")},
        notes={
            "quota_source": "https://platform.openai.com/settings/organization/limits",
            "quota_scope": "organization and project; some models share quotas",
        },
    ),
    "openrouter": ProviderConfig(
        provider="openrouter",
        default_tier="default",
        tiers={
            "default": TierLimits(description="Unspecified account or model class"),
            "free": TierLimits(
                description="Free model variants without the increased credit allowance",
                shared_limits={"rpm": 20, "rpd": 50},
            ),
            "credited_free": TierLimits(
                description="Free model variants with the increased credit allowance",
                shared_limits={"rpm": 20, "rpd": 1000},
            ),
            "standard": TierLimits(),
            "business": TierLimits(),
            "enterprise": TierLimits(),
        },
        notes={
            "quota_source": "https://openrouter.ai/pricing",
            "shared_limit_scope": "account; free variants and the free router",
        },
    ),
    "sambanova": ProviderConfig(
        provider="sambanova",
        default_tier="free",
        tiers={
            "free": TierLimits(
                models={
                    "gpt-oss-120b": {"rpm": 20, "rpd": 20, "tpd": 200_000},
                    "gemma-4-31B-it": {"rpm": 20, "rpd": 20, "tpd": 200_000},
                },
            ),
            "developer": TierLimits(
                models={
                    "gpt-oss-120b": {"rpm": 60, "rpd": 12_000},
                    "gemma-4-31B-it": {"rpm": 60, "rpd": 12_000},
                },
                shared_limits={"tpd": 20_000_000},
            ),
            "enterprise": TierLimits(),
        },
        notes={
            "quota_source": "https://docs.sambanova.ai/docs/en/models/rate-limits",
            "shared_limit_scope": "developer account across all models",
        },
    ),
    **{
        provider: ProviderConfig(
            provider=provider,
            default_tier="local",
            tiers={"local": TierLimits()},
            notes={"quota_source": "https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests"},
        )
        for provider in ("ollama", "ollama-2")
    },
}


def _optional_int(value: Any, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Invalid integer field '{field_name}': {value!r}")
    return value


def _optional_float(value: Any, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid number field '{field_name}': {value!r}")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"Invalid number field '{field_name}'") from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"Invalid number field '{field_name}': {value!r}")
    return number


_LIMIT_VALIDATORS = {
    "rps": _optional_float,
    "rpm": _optional_int,
    "rpd": _optional_int,
    "tpm": _optional_int,
    "audio_minutes_per_hour": _optional_float,
    "audio_minutes_per_day": _optional_float,
    "ipm": _optional_int,
    "concurrent_sessions": _optional_int,
    "batch_enqueued_tokens": _optional_int,
    "tpd": _optional_int,
    "audio_minutes_per_minute": _optional_float,
    "concurrent_requests": _optional_int,
    "max_queued_requests": _optional_int,
}

_TIER_SPEND_FIELDS = ("spend_usd_per_10_minutes", "monthly_billing_cap_usd")


def _parse_limits(values: dict[str, Any]) -> dict[str, LimitValue]:
    if unknown := values.keys() - _LIMIT_VALIDATORS.keys():
        raise ValueError(f"Unknown limit fields: {sorted(unknown, key=str)}")
    return {
        name: _LIMIT_VALIDATORS[name](value, name)
        for name, value in values.items()
    }


def _validate_schema(payload: Any) -> None:
    if not isinstance(payload, dict):
        raise ValueError("Root JSON must be an object")
    if type(payload.get("schema_version")) is not int or payload["schema_version"] != 1:
        raise ValueError(f"Unsupported schema_version: {payload.get('schema_version')!r}")


def _provider_id(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise ValueError(f"Invalid provider ID: {value!r}")
    return "xai" if value == "x-ai" else value


def _catalog_filenames(provider: str) -> tuple[str, ...]:
    if _provider_id(provider) == "xai":
        return "x-ai.json", "xai.json"
    return (f"{provider}.json",)


def _parse_models(value: Any, field_name: str) -> dict[str, dict[str, LimitValue]]:
    if not isinstance(value, dict):
        raise ValueError(f"Invalid {field_name} object")
    models = {}
    for model, limits in value.items():
        if not isinstance(model, str) or not model.strip() or not isinstance(limits, dict):
            raise ValueError(f"Invalid model entry in {field_name}: {model!r}")
        models[model] = _parse_limits(limits)
    return models


def _parse_provider(
    name: str, payload: Any, fallback_tiers: dict[str, TierLimits] | None = None
) -> ProviderConfig:
    if not isinstance(payload, dict):
        raise ValueError(f"Invalid provider entry: {name!r}")
    tiers = payload.get("tiers")
    if not isinstance(tiers, dict) or not tiers:
        raise ValueError(f"Missing or invalid tiers for {name!r}")

    parsed_tiers = {}
    for tier, value in tiers.items():
        if not isinstance(tier, str) or not tier.strip() or not isinstance(value, dict):
            raise ValueError(f"Invalid tier {tier!r} in {name!r}")
        description = value.get("description")
        if description is not None and not isinstance(description, str):
            raise ValueError(f"Invalid description in {name}.{tier}")
        models = _parse_models(value.get("models", {}), "models")
        overrides = _parse_models(value.get("model_overrides", {}), "model_overrides")
        shared_limits = value.get("shared_limits", {})
        if not isinstance(shared_limits, dict):
            raise ValueError(f"Invalid shared_limits in {name}.{tier}")
        fields = value.keys() - {
            "description", "models", "model_overrides", "shared_limits", *_TIER_SPEND_FIELDS
        }
        spend_limits = {key: _optional_float(value.get(key), key) for key in _TIER_SPEND_FIELDS}
        parsed_tiers[tier] = TierLimits(
            description=description,
            models=models,
            model_overrides=overrides,
            shared_limits=_parse_limits(shared_limits),
            **_parse_limits({key: value[key] for key in fields}),
            **spend_limits,
        )

    default_tier = payload.get("default_tier")
    available = parsed_tiers.keys() | (fallback_tiers or {}).keys()
    if not isinstance(default_tier, str) or default_tier not in available:
        raise ValueError(f"Unknown default tier {default_tier!r} in {name!r}")
    thresholds = payload.get("tier_thresholds", {})
    notes = payload.get("notes", {})
    if not isinstance(thresholds, dict) or not isinstance(notes, dict):
        raise ValueError(f"Invalid tier_thresholds or notes in {name!r}")
    parsed_thresholds = {}
    for tier, raw in thresholds.items():
        amount = _optional_float(raw, f"tier_thresholds.{tier}")
        if tier not in available or amount is None:
            raise ValueError(f"Invalid spending threshold for {tier!r}")
        parsed_thresholds[tier] = amount
    if len(set(parsed_thresholds.values())) != len(parsed_thresholds):
        raise ValueError(f"Duplicate spending thresholds in {name!r}")

    updated_at = payload.get("updated_at")
    if updated_at is not None:
        if not isinstance(updated_at, str):
            raise ValueError("updated_at must be a timestamp with a time zone")
        if datetime.fromisoformat(updated_at.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("updated_at must be a timestamp with a time zone")
    return ProviderConfig(
        default_tier=default_tier,
        tiers=parsed_tiers,
        provider=name,
        tier_thresholds=parsed_thresholds,
        notes=dict(notes),
        updated_at=updated_at,
    )


def template_limit_overrides(
    templates: dict[str, Any], provider_tiers: dict[str, str],
) -> dict[str, ProviderConfig]:
    """Bind the quota catalog from each selected template to its configured aliases."""
    overrides = {}
    for template, entry in templates.items():
        if not isinstance(entry, dict) or "quota" not in entry:
            continue
        endpoints = entry.get("endpoints")
        if not isinstance(endpoints, list) or not endpoints:
            raise ValueError(f"Router template {template!r} with quotas needs a list of endpoints")
        config = _parse_provider(_provider_id(entry.get("provider")), entry["quota"])
        for endpoint in endpoints:
            alias = _provider_id(endpoint)
            if provider_tiers.get(endpoint) != config.default_tier:
                raise ValueError(
                    f"Quota endpoint {endpoint!r} must use tier {config.default_tier!r} in the provider configuration"
                )
            if alias in overrides:
                raise ValueError(f"Multiple router template quotas for endpoint {endpoint!r}")
            overrides[alias] = config
    return overrides


def validate_provider_payload(
    payload: Any, expected_provider: str | None = None
) -> tuple[str, ProviderConfig]:
    _validate_schema(payload)
    name = _provider_id(payload.get("provider"))
    if expected_provider is not None and name != _provider_id(expected_provider):
        raise ValueError(f"Expected provider {expected_provider!r}, got {name!r}")
    return name, _parse_provider(name, payload)


def validate_and_parse(payload: Any) -> dict[str, ProviderConfig]:
    """Read the original combined catalog format."""
    _validate_schema(payload)
    providers = payload.get("providers")
    if not isinstance(providers, dict) or not providers:
        raise ValueError("Missing or invalid providers object")
    parsed = {}
    for raw_name, value in providers.items():
        name = _provider_id(raw_name)
        if name in parsed:
            raise ValueError(f"Duplicate provider {name!r}")
        defaults = DEFAULT_PROVIDERS.get(name)
        parsed[name] = _parse_provider(name, value, defaults.tiers if defaults else None)
    return parsed


def _cache_is_fresh(path: Path, max_age_seconds: int) -> bool:
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        return False
    return 0 <= age < max_age_seconds


def _download_json(url: str, timeout_seconds: float) -> tuple[str, Any]:
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "provider-rate-limit-store/1.0"}
    )
    with safe_urlopen(request, timeout=timeout_seconds) as response:
        if response.status != 200:
            raise ValueError(f"Unexpected HTTP status: {response.status}")
        max_bytes = 1024 * 1024
        body = response.read(max_bytes + 1)
        if len(body) > max_bytes:
            raise ValueError("Rate limit catalog is too large")
    text = body.decode("utf-8")
    return text, json.loads(text)


def _write_cache(path: Path, text: str) -> bool:
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(text)
        temporary.replace(path)
        return True
    except OSError:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        return False


class RateLimitStore:
    def __init__(
        self,
        cache_path: Path,
        remote_url: str | None = None,
        max_age_seconds: int = 86400,
        timeout_seconds: float = 5.0,
    ) -> None:
        self.cache_path = cache_path
        self.remote_url = remote_url
        self.max_age_seconds = max_age_seconds
        self.timeout_seconds = timeout_seconds
        self.providers = deepcopy(DEFAULT_PROVIDERS)
        self._unpersisted: dict[str, ProviderConfig] | None = None

    def _load_from_disk(self) -> dict[str, ProviderConfig] | None:
        try:
            raw = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return validate_and_parse(raw)
        except (OSError, ValueError, RecursionError):
            return None

    def _fetch_remote_json(self) -> tuple[str, dict[str, ProviderConfig]] | None:
        if not self.remote_url:
            return None
        try:
            raw_text, payload = _download_json(self.remote_url, self.timeout_seconds)
            return raw_text, validate_and_parse(payload)
        except (OSError, HTTPException, SafeHTTPError, ValueError, RecursionError):
            return None

    def load(self, force_refresh: bool = False) -> dict[str, ProviderConfig]:
        fresh = _cache_is_fresh(self.cache_path, self.max_age_seconds)
        cached = self._load_from_disk()
        selected = self._unpersisted or cached
        if force_refresh or not fresh or cached is None or self._unpersisted is not None:
            fetched = self._fetch_remote_json()
            if fetched is not None:
                raw_text, selected = fetched
                self._unpersisted = None if _write_cache(self.cache_path, raw_text) else selected

        if selected is None:
            return self.providers
        merged = deepcopy(DEFAULT_PROVIDERS)
        for name, config in selected.items():
            defaults = merged.get(name)
            tiers = defaults.tiers | config.tiers if defaults else dict(config.tiers)
            merged[name] = replace(config, tiers=tiers)
        self.providers = merged
        return self.providers

    def get_limits(
        self, provider: str, tier: str | None = None, *, model: str | None = None
    ) -> TierLimits:
        cfg = self.providers.get("xai" if provider == "x-ai" else provider)
        if cfg is None:
            return TierLimits()
        selected_tier = cfg.default_tier if tier is None else tier
        limits = cfg.tiers.get(selected_tier)
        if limits is None:
            return TierLimits()
        if model is not None:
            overrides = limits.models.get(model, {}) | limits.model_overrides.get(model, {})
            return replace(limits, **overrides)
        return limits


class ProviderRateLimitStore:
    """Load one independently cached catalog per provider."""

    def __init__(
        self,
        cache_dir: Path,
        remote_base_urls: list[str] | tuple[str, ...] | None = DEFAULT_REMOTE_BASE_URLS,
        max_age_seconds: int = 86400,
        timeout_seconds: float = 3.0,
        defaults: dict[str, ProviderConfig] | None = None,
        *,
        use_provider_files: bool = True,
        override_files: tuple[Path, ...] | list[Path] = (),
        template_overrides: dict[str, ProviderConfig] | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.remote_base_urls = tuple(
            url.strip().rstrip("/") for url in remote_base_urls or () if url.strip()
        )
        self.max_age_seconds = max_age_seconds
        self.timeout_seconds = timeout_seconds
        self.use_provider_files = use_provider_files
        self.defaults = deepcopy(DEFAULT_PROVIDERS if defaults is None else defaults)
        self.providers: dict[str, ProviderConfig] = {}
        self._unpersisted: set[str] = set()
        self._overrides = dict(template_overrides or {})
        file_overrides = set()
        for path in override_files:
            try:
                provider, config = validate_provider_payload(
                    json.loads(path.read_text(encoding="utf-8"))
                )
                if provider in file_overrides:
                    raise ValueError(f"Multiple override files for {provider!r}")
            except (OSError, ValueError, RecursionError) as error:
                raise ValueError(f"Invalid override file {path}: {error}") from error
            self._overrides[provider] = config
            file_overrides.add(provider)

    @classmethod
    def from_settings(
        cls,
        settings: dict[str, Any],
        *,
        config_dir: Path,
        override_files: tuple[Path, ...] | list[Path] = (),
        template_overrides: dict[str, ProviderConfig] | None = None,
    ) -> ProviderRateLimitStore:
        """Create a store using the ForgePath agent.rate_limits settings."""
        use_files = settings.get("use_provider_files", False)
        download_files = settings.get("download_provider_files", False)
        if type(use_files) is not bool or type(download_files) is not bool:
            raise ValueError("use_provider_files and download_provider_files must be booleans")
        directory = settings.get("limits_dir", "limits")
        if not isinstance(directory, str) or not directory.strip():
            raise ValueError("limits_dir must be a non-empty path")
        return cls(
            cache_dir=config_dir / Path(directory).expanduser(),
            remote_base_urls=DEFAULT_REMOTE_BASE_URLS if download_files else None,
            use_provider_files=use_files,
            override_files=override_files,
            template_overrides=template_overrides,
        )

    def provider_file_path(self, provider: str) -> Path:
        return self.cache_dir / _catalog_filenames(provider)[0]

    def _read_cache(self, provider: str) -> tuple[ProviderConfig | None, bool]:
        for filename in _catalog_filenames(provider):
            path = self.cache_dir / filename
            fresh = _cache_is_fresh(path, self.max_age_seconds)
            try:
                _, config = validate_provider_payload(
                    json.loads(path.read_text(encoding="utf-8")), expected_provider=provider
                )
            except (OSError, ValueError, RecursionError):
                continue
            return config, fresh
        return None, False

    def _fetch_remote(
        self, provider: str, current: ProviderConfig | None
    ) -> tuple[str, ProviderConfig] | None:
        for base_url in self.remote_base_urls:
            for filename in _catalog_filenames(provider):
                try:
                    text, payload = _download_json(f"{base_url}/{filename}", self.timeout_seconds)
                    _, config = validate_provider_payload(payload, expected_provider=provider)
                except (OSError, HTTPException, SafeHTTPError, ValueError, RecursionError):
                    continue
                if current and current.updated_at and config.updated_at:
                    current_time = datetime.fromisoformat(current.updated_at.replace("Z", "+00:00"))
                    new_time = datetime.fromisoformat(config.updated_at.replace("Z", "+00:00"))
                    if new_time < current_time:
                        continue
                return text, config
        return None

    def load_provider(self, provider: str, force_refresh: bool = False) -> ProviderConfig:
        provider = _provider_id(provider)
        if provider in self._overrides:
            return self._overrides[provider]
        if not self.use_provider_files:
            return self.defaults[provider]
        path = self.provider_file_path(provider)
        cached, fresh = self._read_cache(provider)

        current = self.providers.get(provider)
        selected = current if provider in self._unpersisted else cached or current
        if force_refresh or not fresh or cached is None or provider in self._unpersisted:
            fetched = self._fetch_remote(provider, selected)
            if fetched is not None:
                text, selected = fetched
                if _write_cache(path, text):
                    self._unpersisted.discard(provider)
                else:
                    self._unpersisted.add(provider)

        if selected is None:
            if provider not in self.defaults:
                raise KeyError(f"No rate limit catalog for {provider!r}")
            selected = self.defaults[provider]
        self.providers[provider] = selected
        return selected

    def load_all(
        self, providers: list[str] | None = None, force_refresh: bool = False
    ) -> dict[str, ProviderConfig]:
        if providers is not None:
            return {name: self.load_provider(name, force_refresh) for name in providers}
        names = self.defaults.keys() | self._overrides.keys()
        if self.use_provider_files:
            names.update(self.providers)
            names.update(
                _provider_id(path.stem)
                for path in self.cache_dir.glob("*.json")
                if re.fullmatch(r"[a-z0-9][a-z0-9_-]*", path.stem)
            )
        loaded = {}
        for name in sorted(names):
            try:
                loaded[name] = self.load_provider(name, force_refresh)
            except KeyError:
                continue
        return loaded

    def _config(self, provider: str) -> ProviderConfig:
        provider = _provider_id(provider)
        return self.providers.get(provider) or self.load_provider(provider)

    @staticmethod
    def _tier_for_spend(config: ProviderConfig, cumulative_spend: float) -> str:
        amount = _optional_float(cumulative_spend, "cumulative_spend")
        if amount is None:
            raise ValueError("cumulative_spend is required")
        eligible = (
            tier for tier, threshold in config.tier_thresholds.items()
            if amount >= threshold
        )
        return max(eligible, key=config.tier_thresholds.__getitem__, default=config.default_tier)

    def resolve_tier_for_spend(self, provider: str, cumulative_spend: float) -> str:
        """Resolve a tier using the catalog's thresholds in the supplied spend units."""
        return self._tier_for_spend(self._config(provider), cumulative_spend)

    def get_limits(
        self,
        provider: str,
        tier: str | None = None,
        model: str | None = None,
        cumulative_spend: float | None = None,
    ) -> EffectiveLimits:
        """Resolve tier defaults, then models, then model_overrides, including nulls."""
        provider = _provider_id(provider)
        config = self._config(provider)
        if tier is None:
            tier = config.default_tier
            if cumulative_spend is not None:
                tier = self._tier_for_spend(config, cumulative_spend)
        tier_limits = config.tiers[tier]
        fields = {name: getattr(tier_limits, name) for name in _LIMIT_VALIDATORS}
        if model is not None:
            fields.update(tier_limits.models.get(model, {}))
            fields.update(tier_limits.model_overrides.get(model, {}))
        fields.update({key: getattr(tier_limits, key) for key in _TIER_SPEND_FIELDS})
        return EffectiveLimits(
            provider, tier, model, tier_limits.description,
            shared_limits=dict(tier_limits.shared_limits),
            **fields,
        )

    def request_windows(
        self, provider: str, tier: str, model: str, key: tuple[str, str, str],
    ) -> list[tuple[tuple[str, str, str], int, int]]:
        """Resolve configured request windows without substituting a free plan for a paid one."""
        try:
            name = _provider_id(provider)
        except ValueError:
            return []
        if not self.use_provider_files and name not in self._overrides:
            return []
        try:
            config = self._config(name)
        except KeyError:
            return []
        if tier not in config.tiers:
            if name in self._overrides:
                tier = config.default_tier
            elif tier == "paid":
                tier = next((name for name in ("developer", "standard", "build") if name in config.tiers), "")
            elif tier == "free" and config.default_tier != "local":
                tier = config.default_tier
            if tier not in config.tiers:
                return []
        limits = self.get_limits(name, tier, model)
        shared_key = (key[0], "", key[2])
        return [
            (scope, period, int(count))
            for scope, values in ((key, {"rps": limits.rps, "rpm": limits.rpm, "rpd": limits.rpd}),
                                  (shared_key, limits.shared_limits))
            for metric, period in (("rps", 1), ("rpm", 60), ("rpd", 86_400))
            if (count := values.get(metric)) is not None and count == int(count)
        ]
