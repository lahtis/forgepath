"""Prepare explicitly selected provider templates for a separate test configuration."""

from __future__ import annotations

import hashlib
import re
import tempfile
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .config import AgentConfig, _dump_simple_toml, resolve_config_path
from .error_rules import evaluate_error_rules

BUILTIN_ERROR_TEMPLATE = "builtin:openai-compatible"


def load_builtin_error_template() -> bytes:
    return resources.files("forgepath.data").joinpath("error-rules", "openai-compatible.toml").read_bytes()


def _prepare_endpoints(request: dict[str, Any]) -> tuple[str, dict[str, dict[str, Any]]]:
    profile = request.get("profile")
    if not isinstance(profile, dict) or type(profile.get("schema_version")) is not int or profile["schema_version"] != 1:
        raise ValueError("Expected a provider template with schema_version = 1")
    research = profile.get("research")
    if not isinstance(research, dict) or research.get("status") != "checked":
        raise ValueError("Only provider templates with research.status = 'checked' can be prepared")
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
    tier = provider.get("tier")
    if tier in ("local", "free", "paid"):
        shared["tier"] = tier

    endpoints = {}
    for model in dict.fromkeys(model.strip() for model in models):
        slug = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")[:48].rstrip("-")
        suffix = hashlib.sha256(model.encode()).hexdigest()[:8]
        endpoints[f"{provider_id}-{slug or 'model'}-{suffix}"] = {**shared, "model": model}
    return provider_id, endpoints


def _error_selection(reference: str) -> dict[str, str]:
    if reference == BUILTIN_ERROR_TEMPLATE:
        content = load_builtin_error_template()
    else:
        path = Path(reference).expanduser().resolve()
        content = path.read_bytes()
        reference = str(path)
    try:
        data = tomllib.loads(content.decode("utf-8"))
        if not isinstance(data.get("kind"), str) or not data["kind"].strip():
            raise ValueError("The error template needs a kind")
        evaluate_error_rules(data, {})
    except ValueError as exc:
        raise ValueError(f"Invalid error template: {exc}") from exc
    return {"error_template": reference, "error_template_sha256": hashlib.sha256(content).hexdigest()}


def prepare_router_template(request: dict[str, Any]) -> dict[str, Any]:
    """Preview a validated merge, or write a new sibling file after preview confirmation."""
    provider_id, endpoints = _prepare_endpoints(request)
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
    AgentConfig.from_dict(config)

    providers = config["providers"]
    for name, endpoint in endpoints.items():
        existing = providers.get(name)
        if existing is not None and existing != endpoint:
            raise ValueError(f"Provider entry already exists with different settings: {name}")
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
    error_reference = request.get("error_template")
    if error_reference is not None and not isinstance(error_reference, str):
        raise ValueError("The error template selection must be a file path or a built-in identifier")
    metadata = {"provider": provider_id, "endpoints": list(endpoints)}
    if error_reference:
        metadata.update(_error_selection(error_reference))
    selection[provider_id] = metadata
    content = _dump_simple_toml(config)
    AgentConfig.from_dict(tomllib.loads(content))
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
