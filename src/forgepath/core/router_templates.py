"""Prepare explicitly selected provider templates for a separate test configuration."""

from __future__ import annotations

import hashlib
import re
import tempfile
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .config import AgentConfig, _dump_simple_toml, resolve_config_path
from .error_policy_config import local_reference
from .provider_error_policy import load_resolved_error_template


def _selected_quota(
    provider: dict[str, Any], tier_id: str | None,
) -> tuple[str, dict[str, Any]] | None:
    if tier_id in (None, ""):
        return None
    labels = provider.get("tiers")
    if not isinstance(tier_id, str) or not isinstance(labels, dict) or tier_id not in labels:
        raise ValueError("Select an account tier declared by the provider template")
    label = labels[tier_id]
    tier = provider.get(tier_id)
    if not isinstance(label, str) or not label.strip() or not isinstance(tier, dict):
        raise ValueError(f"Account tier {tier_id!r} needs a non-empty label and a tier table")
    limits = tier.get("limits", {})
    models = tier.get("model_limits", {})
    if not isinstance(limits, dict) or not isinstance(models, dict):
        raise ValueError(f"Account tier {tier_id!r} needs limits and model_limits tables")
    if limits.keys() & {"models", "model_overrides", "shared_limits", "description"}:
        raise ValueError(f"Account tier {tier_id!r} contains model or shared settings in its limits table")
    values = {**limits, "models": models}
    if "shared_limits" in tier:
        values["shared_limits"] = tier["shared_limits"]
    return label, {"default_tier": label, "tiers": {label: values}}


def _prepare_endpoints(
    request: dict[str, Any],
) -> tuple[str, dict[str, dict[str, Any]], dict[str, Any]]:
    profile = request.get("profile")
    if not isinstance(profile, dict) or type(profile.get("schema_version")) is not int or profile["schema_version"] != 1:
        raise ValueError("Expected a provider template with schema_version = 1")
    research = profile.get("research")
    status = research.get("status") if isinstance(research, dict) else None
    if status not in ("checked", "verified_with_account_limits"):
        raise ValueError("Expected research.status = 'checked' or 'verified_with_account_limits'")
    provider = profile.get("provider")
    if not isinstance(provider, dict):
        raise ValueError("Expected a provider table")
    provider_id = provider.get("id") or provider.get("name")
    if not isinstance(provider_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", provider_id):
        raise ValueError("Set provider.id to a lowercase identifier before preparing the template")
    if provider.get("protocol", "openai_chat_completions") not in ("openai_chat_completions", "openai_compatible"):
        raise ValueError("This provider protocol needs a different Forgepath adapter")
    if provider.get("chat_path", "/chat/completions") != "/chat/completions":
        raise ValueError("The chat path must be /chat/completions for this adapter")

    url = request.get("base_url") or provider.get("base_url")
    if not isinstance(url, str) or re.search(r"[\s{}]", url):
        raise ValueError("Enter a concrete provider base URL")
    address = urlsplit(url)
    if (
        address.scheme not in {"https", "http"}
        or not address.hostname
        or address.username is not None
        or "?" in url
        or "#" in url
    ):
        raise ValueError("Use an HTTP(S) base URL without credentials, a query or a fragment")
    if address.port == 0:
        raise ValueError("The provider URL port must be positive")

    auth = provider.get("auth", {})
    if not isinstance(auth, dict):
        raise ValueError("Expected a provider.auth table")
    if str(auth.get("header", "Authorization")).lower() != "authorization" or str(
        auth.get("scheme", "Bearer")
    ).lower() not in {"bearer", "none"}:
        raise ValueError("This adapter supports Authorization: Bearer or no authentication")
    api_key_env = request.get("api_key_env", provider.get("api_key_env", ""))
    if not isinstance(api_key_env, str) or (api_key_env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env)):
        raise ValueError("Enter the name of the API key environment variable")
    if auth and str(auth.get("scheme", "Bearer")).lower() == "bearer" and not api_key_env:
        raise ValueError("Enter an API key environment variable for this Bearer-authenticated provider")

    models = request.get("models")
    if not isinstance(models, list) or not models or not all(isinstance(model, str) and model.strip() for model in models):
        raise ValueError("Select at least one model")
    shared = {"base_url": url.rstrip("/"), "api_key_env": api_key_env}
    for key in ("timeout", "max_ctx", "num_ctx"):
        if key in provider:
            value = provider[key]
            if type(value) is not int or value < 1:
                raise ValueError(f"provider.{key} must be a positive integer")
            shared[key] = value
    selected = _selected_quota(provider, request.get("tier"))
    metadata = {}
    if selected is not None:
        shared["tier"], quota = selected
        metadata = {"quota_tier": request["tier"], "quota": quota}
    elif status == "verified_with_account_limits":
        raise ValueError("Select an account tier to import its verified limits")
    elif provider.get("tier") in (
        "local", "free", "trial", "paid", "pay_as_you_go", "free_and_pay_as_you_go"
    ):
        shared["tier"] = provider["tier"]

    endpoints = {}
    for model in dict.fromkeys(model.strip() for model in models):
        slug = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")[:48].rstrip("-")
        suffix = hashlib.sha256(model.encode()).hexdigest()[:8]
        endpoints[f"{provider_id}-{slug or 'model'}-{suffix}"] = {**shared, "model": model}
    return provider_id, endpoints, metadata


def _error_selection(reference: str, base_dir: Path, links: dict[str, str]) -> dict[str, str]:
    try:
        resolved = load_resolved_error_template(reference, base_dir, entry=links)
    except (OSError, ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid error template: {exc}") from exc
    return {
        "error_template": resolved.reference, "error_template_sha256": resolved.sha256, **links,
    }


def prepare_router_template(request: dict[str, Any]) -> dict[str, Any]:
    """Preview a validated merge, or write a new sibling file after preview confirmation."""
    provider_id, endpoints, metadata = _prepare_endpoints(request)
    roles = request.get("roles")
    if not isinstance(roles, list) or not roles or not all(isinstance(role, str) and role for role in roles):
        raise ValueError("Select at least one existing role")
    repo = Path(request.get("repo") or ".").resolve()
    source = resolve_config_path(request.get("config"), repo_path=repo, cwd=repo).path
    original = source.read_bytes()
    config = tomllib.loads(original.decode("utf-8"))
    if source.name == "pyproject.toml":
        config = config.get("tool", {}).get("forgepath")
        if not isinstance(config, dict):
            raise ValueError("No [tool.forgepath] section found in the selected file")
    AgentConfig.from_dict(config, config_dir=source.parent)

    providers = config["providers"]
    for name, endpoint in endpoints.items():
        existing = providers.get(name)
        if existing is not None and existing != endpoint:
            # Allow adding error_policy to an otherwise identical existing endpoint.
            merged = dict(existing)
            if "error_policy" not in merged and endpoint.get("error_policy"):
                merged["error_policy"] = endpoint["error_policy"]
            if merged != endpoint:
                raise ValueError(f"Provider entry already exists with different settings: {name}")
            providers[name] = merged
        else:
            providers[name] = endpoint

    preview_roles = {}
    for name in dict.fromkeys(roles):
        if name not in config.get("roles", {}):
            raise ValueError(f"Unknown role in the base configuration: {name}")
        role = config["roles"][name]
        if isinstance(role, list):
            role = config["roles"][name] = {"chain": role}
        if role.get("enabled") is False:
            raise ValueError(f"Role is disabled in the base configuration: {name}")
        chain = role.get("chain", [])
        role["chain"] = [*chain, *(endpoint for endpoint in endpoints if endpoint not in chain)]
        preview_roles[name] = {"before": chain, "after": role["chain"]}

    selection = config.setdefault("router_templates", {})
    if not isinstance(selection, dict):
        raise ValueError("Expected router_templates to be a table")
    profile_selection = request["profile"].get("template_selection", {})
    if not isinstance(profile_selection, dict):
        raise ValueError("Expected a template_selection table")
    profile_path = request.get("profile_path")
    profile_dir = local_reference(profile_path, repo).parent if profile_path is not None else repo
    error_reference = request.get("error_template", profile_selection.get("error_template"))
    if error_reference is not None and not isinstance(error_reference, str):
        raise ValueError("The error template selection must be a file path or a built-in identifier")
    metadata.update(provider=provider_id, endpoints=list(endpoints))
    if error_reference:
        links = {}
        for key in ("parser_profile", "error_overrides"):
            reference = request.get(key, profile_selection.get(key))
            if reference is not None:
                directory = Path.cwd() if key in request else profile_dir
                links[key] = str(local_reference(reference, directory))
        directory = Path.cwd() if "error_template" in request else profile_dir
        metadata.update(_error_selection(error_reference, directory, links))
    previous = selection.get(provider_id)
    if previous != metadata:
        if any(name not in endpoints and provider.get("error_policy") == provider_id for name, provider in providers.items()):
            raise ValueError(f"Router template {provider_id!r} is in use as an active error policy")
        if isinstance(previous, dict) and "quota" in previous:
            raise ValueError(f"Router template {provider_id!r} already supplies quotas; prepare from the base config")
    if error_reference:
        for endpoint in endpoints.values():
            endpoint.setdefault("error_policy", provider_id)
    selection[provider_id] = metadata
    content = _dump_simple_toml(config)
    AgentConfig.from_dict(tomllib.loads(content), config_dir=source.parent)
    fingerprint = hashlib.sha256(str(source).encode() + b"\x00" + original + b"\x00" + content.encode()).hexdigest()
    result = {
        "source": str(source), "fingerprint": fingerprint, "providers": endpoints,
        "roles": preview_roles, "template": metadata,
    }
    if "confirm" in request:
        if request["confirm"] != fingerprint:
            raise ValueError("The configuration or template changed. Preview the changes again")
        target = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix="config.router-test-", suffix=".toml", dir=source.parent, delete=False,
            ) as output:
                target = Path(output.name)
                output.write(content.encode())
        except OSError:
            if target is not None:
                target.unlink(missing_ok=True)
            raise
        result["path"] = str(target)
    return result
