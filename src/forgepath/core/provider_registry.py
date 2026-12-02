"""Builtin provider registry loading and validation.

Data-driven: provider entries come from packaged JSON. New providers should be
added as data, not as provider-ID branches in code.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

VALID_STATUSES = {"supported", "compatible", "experimental", "planned", "deprecated"}
VALID_KINDS = {"openai_compatible", "catalog_list", "local_openai_compatible"}
VALID_AUTH_TYPES = {"none", "bearer_env", "header_env"}


class ProviderRegistryError(ValueError):
    pass


@dataclass(frozen=True)
class ProviderRegistry:
    schema_version: int
    providers: tuple[dict[str, Any], ...]
    source: str

    def by_id(self, provider_id: str) -> dict[str, Any] | None:
        pid = str(provider_id or "").strip().lower()
        for entry in self.providers:
            if str(entry.get("id", "")).strip().lower() == pid:
                return entry
        return None

    def ids(self) -> list[str]:
        return [str(p.get("id", "")) for p in self.providers]


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ProviderRegistryError(msg)


def _validate_auth(auth: Any, *, pid: str) -> None:
    _require(isinstance(auth, dict), f"{pid}: api.auth must be object")
    atype = str(auth.get("type", "")).strip()
    _require(atype in VALID_AUTH_TYPES, f"{pid}: invalid api.auth.type {atype!r}")
    if atype != "none":
        env = str(auth.get("env", "")).strip()
        _require(bool(env), f"{pid}: api.auth.env required for {atype}")
    if atype == "header_env":
        header = str(auth.get("header", "")).strip()
        _require(bool(header), f"{pid}: api.auth.header required for header_env")


def _validate_provider(entry: Any, index: int) -> dict[str, Any]:
    _require(isinstance(entry, dict), f"providers[{index}] must be object")
    pid = str(entry.get("id", "")).strip()
    _require(bool(pid), f"providers[{index}]: id required")
    _require(pid.replace("-", "_").replace("_", "").isalnum(), f"{pid}: invalid id")
    status = str(entry.get("forgepath_status", "")).strip()
    _require(status in VALID_STATUSES, f"{pid}: invalid forgepath_status {status!r}")
    _require(isinstance(entry.get("verified"), bool), f"{pid}: verified must be bool")
    kind = str(entry.get("kind", "")).strip()
    _require(kind in VALID_KINDS, f"{pid}: invalid kind {kind!r}")
    docs = entry.get("docs")
    _require(isinstance(docs, dict) and str(docs.get("official", "")).strip(), f"{pid}: docs.official required")
    api = entry.get("api")
    _require(isinstance(api, dict), f"{pid}: api must be object")
    _validate_auth(api.get("auth"), pid=pid)
    if kind in {"openai_compatible", "local_openai_compatible"}:
        _require(str(api.get("base_url", "")).strip(), f"{pid}: api.base_url required for {kind}")
        _require(str(api.get("models_path", "")).strip(), f"{pid}: api.models_path required for {kind}")
        _require(str(api.get("chat_path", "")).strip(), f"{pid}: api.chat_path required for {kind}")
    if kind == "catalog_list":
        _require(str(api.get("catalog_url", "")).strip(), f"{pid}: api.catalog_url required for catalog_list")
    caps = entry.get("capabilities")
    _require(isinstance(caps, dict), f"{pid}: capabilities must be object")
    for key in ("models_list", "chat_completions", "chat_probe"):
        _require(isinstance(caps.get(key), bool), f"{pid}: capabilities.{key} must be bool")
    limits = entry.get("limits")
    _require(isinstance(limits, dict), f"{pid}: limits must be object")
    _require(isinstance(limits.get("forgepath_limit_file"), bool), f"{pid}: limits.forgepath_limit_file must be bool")
    return entry


def validate_registry_data(data: Any, *, source: str = "<memory>") -> ProviderRegistry:
    _require(isinstance(data, dict), f"{source}: registry must be a JSON object")
    schema_version = data.get("schema_version")
    _require(schema_version == 1, f"{source}: unsupported schema_version {schema_version!r}")
    providers = data.get("providers")
    _require(isinstance(providers, list), f"{source}: providers must be a list")
    seen: set[str] = set()
    validated: list[dict[str, Any]] = []
    for i, entry in enumerate(providers):
        v = _validate_provider(entry, i)
        pid = str(v["id"]).strip().lower()
        _require(pid not in seen, f"{source}: duplicate provider id {pid!r}")
        seen.add(pid)
        validated.append(v)
    return ProviderRegistry(schema_version=1, providers=tuple(validated), source=source)


def load_registry_data(path: str | Path) -> ProviderRegistry:
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    return validate_registry_data(data, source=str(p))


def load_builtin_registry() -> ProviderRegistry:
    pkg = resources.files("forgepath.data").joinpath("provider_registry.json")
    with resources.as_file(pkg) as p:
        return load_registry_data(p)
