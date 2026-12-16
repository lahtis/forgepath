from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

from .providers.openai_compat import ProviderEndpoint


@dataclass(frozen=True)
class ModelIdentity:
    requested_model: str = ""
    response_model: str = ""
    model_digest: str = ""
    system_fingerprint: str = ""
    deployment_id: str = ""
    api_version: str = ""
    provider_type: str = ""
    source: str = ""

    @property
    def identity_key(self) -> str:
        # priority: digest > fingerprint > response_model+deployment/api_version > response_model
        if self.model_digest:
            return f"digest:{self.model_digest}"
        if self.system_fingerprint:
            return f"fingerprint:{self.system_fingerprint}"
        parts = [p for p in (self.response_model, self.deployment_id, self.api_version) if p]
        if parts:
            return "response:" + "|".join(parts)
        return ""


def _url_identity_meta(base_url: str) -> tuple[str, str]:
    try:
        parsed = urlparse(base_url)
        qs = parse_qs(parsed.query or "")
        api_version = str((qs.get("api-version") or qs.get("api_version") or [""])[0] or "")
        deployment_id = ""
        parts = [p for p in (parsed.path or "").split("/") if p]
        for i, part in enumerate(parts):
            if part == "deployments" and i + 1 < len(parts):
                deployment_id = parts[i + 1]
                break
        return deployment_id, api_version
    except Exception:
        return "", ""


def _endpoint_identity_meta(ep: ProviderEndpoint) -> tuple[str, str, list[str]]:
    """Prefer explicit config fields, fall back to URL parsing."""
    dep = str(getattr(ep, "deployment_id", "") or "").strip()
    api = str(getattr(ep, "api_version", "") or "").strip()
    sources: list[str] = []
    if dep:
        sources.append("config.deployment_id")
    if api:
        sources.append("config.api_version")
    url_dep, url_api = _url_identity_meta(getattr(ep, "base_url", "") or "")
    if not dep and url_dep:
        dep = url_dep
        sources.append("url.deployment_id")
    if not api and url_api:
        api = url_api
        sources.append("url.api_version")
    return dep, api, sources


def _normalize_provider_type(ep: ProviderEndpoint) -> str:
    ptype = str(getattr(ep, "provider_type", "") or "").strip().lower()
    if ptype:
        return ptype
    name = str(getattr(ep, "name", "") or "").strip().lower()
    base = str(getattr(ep, "base_url", "") or "").strip().lower()
    if "ollama" in name or "11434" in base or base.rstrip("/").endswith("/api"):
        return "ollama"
    if "azure" in name or ".openai.azure." in base or "/openai/deployments/" in base:
        return "azure-openai"
    if "bedrock" in name or "bedrock" in base:
        return "bedrock"
    return "openai-compatible"


class IdentityAdapter:
    provider_type: str = "openai-compatible"

    def resolve(
        self,
        ep: ProviderEndpoint,
        *,
        response_model: str | None = None,
        system_fingerprint: str | None = None,
        model_digest: str | None = None,
        raw: dict[str, Any] | None = None,
    ) -> ModelIdentity:
        deployment_id, api_version, meta_sources = _endpoint_identity_meta(ep)
        rm = str(response_model or "")
        fp = str(system_fingerprint or "")
        dg = str(model_digest or "")
        source_parts = []
        if dg:
            source_parts.append("digest")
        if rm:
            source_parts.append("response.model")
        if fp:
            source_parts.append("response.system_fingerprint")
        source_parts.extend(meta_sources)
        return ModelIdentity(
            requested_model=str(getattr(ep, "model", "") or ""),
            response_model=rm,
            model_digest=dg,
            system_fingerprint=fp,
            deployment_id=deployment_id,
            api_version=api_version,
            provider_type=_normalize_provider_type(ep),
            source=",".join(source_parts),
        )


class OpenAICompatibleIdentityAdapter(IdentityAdapter):
    provider_type = "openai-compatible"


class OllamaIdentityAdapter(IdentityAdapter):
    provider_type = "ollama"
    # Digest is resolved by router via /api/show (network/local API). Adapter only stores observed values.


class AzureOpenAIIdentityAdapter(IdentityAdapter):
    provider_type = "azure-openai"


class BedrockIdentityAdapter(IdentityAdapter):
    provider_type = "bedrock"

    def resolve(
        self,
        ep: ProviderEndpoint,
        *,
        response_model: str | None = None,
        system_fingerprint: str | None = None,
        model_digest: str | None = None,
        raw: dict[str, Any] | None = None,
    ) -> ModelIdentity:
        # Best-effort extraction from common Bedrock/OpenAI-compatible proxy shapes.
        raw = raw or {}
        rm = str(response_model or raw.get("model") or raw.get("modelId") or "")
        # Some proxies may expose inference profile / model ARN in metadata; only use explicit fields.
        deployment_id, api_version, meta_sources = _endpoint_identity_meta(ep)
        dep = deployment_id or str(raw.get("inferenceProfileId") or raw.get("inference_profile_id") or "")
        source_parts = []
        if rm:
            source_parts.append("response.model")
        if dep:
            source_parts.append("response.inference_profile_or_config_or_url")
        if api_version:
            source_parts.append("config_or_url.api_version")
        return ModelIdentity(
            requested_model=str(getattr(ep, "model", "") or ""),
            response_model=rm,
            model_digest=str(model_digest or ""),
            system_fingerprint=str(system_fingerprint or ""),
            deployment_id=dep,
            api_version=api_version,
            provider_type="bedrock",
            source=",".join(source_parts),
        )


_ADAPTERS: dict[str, IdentityAdapter] = {
    "openai-compatible": OpenAICompatibleIdentityAdapter(),
    "ollama": OllamaIdentityAdapter(),
    "azure-openai": AzureOpenAIIdentityAdapter(),
    "bedrock": BedrockIdentityAdapter(),
}


def adapter_for(ep: ProviderEndpoint) -> IdentityAdapter:
    ptype = _normalize_provider_type(ep)
    return _ADAPTERS.get(ptype, _ADAPTERS["openai-compatible"])


def resolve_model_identity(
    ep: ProviderEndpoint,
    *,
    response_model: str | None = None,
    system_fingerprint: str | None = None,
    model_digest: str | None = None,
    raw: dict[str, Any] | None = None,
) -> ModelIdentity:
    return adapter_for(ep).resolve(
        ep,
        response_model=response_model,
        system_fingerprint=system_fingerprint,
        model_digest=model_digest,
        raw=raw,
    )
