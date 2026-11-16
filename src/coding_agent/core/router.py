from __future__ import annotations

import os
import time
import urllib.error
from dataclasses import dataclass
from urllib.parse import urlsplit

from .config import AgentConfig
from .errors import ErrorParser, OPENAI_COMPATIBLE, PROVIDER_CONFIGS
from .providers.openai_compat import ProviderEndpoint, post_chat_completion


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str


def _provider_config_for_endpoint(ep: ProviderEndpoint):
    name = (ep.name or "").lower()
    base = (ep.base_url or "").lower()
    host = ""
    try:
        host = (urlsplit(ep.base_url).hostname or "").lower()
    except Exception:
        host = ""
    for key, cfg in PROVIDER_CONFIGS.items():
        if key in name or key in base or (host and key in host):
            return cfg
    if "ollama" in name or "11434" in base or host in {"localhost", "127.0.0.1", "::1"}:
        return PROVIDER_CONFIGS.get("ollama", OPENAI_COMPATIBLE)
    if "openrouter" in name or "openrouter.ai" in base or "openrouter" in host:
        return PROVIDER_CONFIGS.get("openrouter", OPENAI_COMPATIBLE)
    return OPENAI_COMPATIBLE


class ModelRouter:
    def __init__(self, role_chains: dict[str, list[ProviderEndpoint]], cooldown_seconds: int = 900):
        self.role_chains = role_chains
        self.cooldown_seconds = cooldown_seconds
        self._cooldowns: dict[tuple[str, str], float] = {}

    @classmethod
    def from_config(cls, config: AgentConfig) -> "ModelRouter":
        providers = {
            name: ProviderEndpoint(
                name=p.name,
                base_url=p.base_url,
                model=p.model,
                api_key_env=p.api_key_env,
                timeout=p.timeout,
            )
            for name, p in config.providers.items()
        }
        role_chains: dict[str, list[ProviderEndpoint]] = {}
        for role, chain in config.role_chains.items():
            role_chains[role] = [providers[name] for name in chain]
        return cls(role_chains=role_chains, cooldown_seconds=config.cooldown_seconds)

    def _is_on_cooldown(self, ep: ProviderEndpoint) -> bool:
        key = (ep.name, ep.model)
        until = self._cooldowns.get(key, 0.0)
        if time.monotonic() < until:
            return True
        self._cooldowns.pop(key, None)
        return False

    def _set_cooldown(self, ep: ProviderEndpoint) -> None:
        self._cooldowns[(ep.name, ep.model)] = time.monotonic() + self.cooldown_seconds

    def _normalize_error(self, ep: ProviderEndpoint, exc: Exception):
        parser = ErrorParser(provider=ep.name, config=_provider_config_for_endpoint(ep))
        http_status = exc.code if isinstance(exc, urllib.error.HTTPError) else getattr(exc, "status_code", None)
        norm = parser.parse(exception=exc, http_status=http_status)
        if norm is not None:
            return norm
        # Fallback: should not happen, but keep safe behavior
        return parser._build_error(
            "UNKNOWN_ERROR",
            message=str(exc) or None,
            http_status=http_status if isinstance(http_status, int) else None,
            provider_code=None,
            details={"exception_type": type(exc).__name__},
        )

    @staticmethod
    def _should_cooldown(norm, exc: Exception) -> bool:
        if isinstance(exc, urllib.error.HTTPError) and (exc.code == 429 or exc.code >= 500):
            return True
        status = norm.http_status
        if status == 429 or (isinstance(status, int) and status >= 500):
            return True
        return norm.code in {"RATE_LIMIT_EXCEEDED", "SERVICE_UNAVAILABLE", "TIMEOUT"} or norm.temporary

    def _format_error(self, ep: ProviderEndpoint, norm) -> str:
        parts = [f"{ep.name}/{ep.model}", norm.code]
        if norm.http_status is not None:
            parts.append(f"HTTP {norm.http_status}")
        if norm.provider_code is not None:
            parts.append(f"provider_code={norm.provider_code}")
        if norm.message:
            msg = str(norm.message).replace("\n", " ")[:200]
            parts.append(msg)
        return ": ".join(parts[:2]) + (" " + " ".join(parts[2:]) if len(parts) > 2 else "")

    def complete(self, role: str, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ChatResponse:
        return self.complete_messages(
            role=role,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )

    def complete_messages(self, role: str, messages: list[dict], temperature: float = 0.1) -> ChatResponse:
        candidates = self.role_chains.get(role)
        if not candidates:
            raise ValueError(f"Tuntematon rooli: {role}")

        errors: list[str] = []

        for ep in candidates:
            if self._is_on_cooldown(ep):
                errors.append(f"{ep.name}/{ep.model}: jäähyllä (cooldown)")
                continue

            api_key = "ollama"
            if ep.api_key_env:
                api_key = os.environ.get(ep.api_key_env, "")
                if not api_key:
                    errors.append(f"{ep.name}: ympäristömuuttuja {ep.api_key_env} puuttuu")
                    continue

            try:
                try:
                    content = post_chat_completion(
                        ep=ep,
                        api_key=api_key,
                        messages=messages,
                        temperature=temperature,
                    )
                except TypeError as te:
                    # Backward compatibility for mocks/functions expecting (system_prompt, user_prompt)
                    if "messages" not in str(te):
                        raise
                    system_prompt = ""
                    user_prompt = ""
                    for msg in messages:
                        role = msg.get("role")
                        if role == "system" and not system_prompt:
                            system_prompt = str(msg.get("content", ""))
                        elif role == "user":
                            user_prompt = str(msg.get("content", ""))
                    content = post_chat_completion(
                        ep=ep,
                        api_key=api_key,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        temperature=temperature,
                    )
                return ChatResponse(content=content, provider_used=ep.name, model_used=ep.model)
            except Exception as e:
                norm = self._normalize_error(ep, e)
                errors.append(self._format_error(ep, norm))
                if self._should_cooldown(norm, e):
                    self._set_cooldown(ep)

        raise RuntimeError(
            f"Kaikki roolin '{role}' mallit epäonnistuivat:\n  - " + "\n  - ".join(errors)
        )
