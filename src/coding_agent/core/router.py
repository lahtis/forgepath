from __future__ import annotations

import os
import time
import urllib.error
from dataclasses import dataclass

from .config import AgentConfig
from .providers.openai_compat import ProviderEndpoint, post_chat_completion


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str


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

    def complete(self, role: str, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ChatResponse:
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
                content = post_chat_completion(
                    ep=ep,
                    api_key=api_key,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                )
                return ChatResponse(content=content, provider_used=ep.name, model_used=ep.model)
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")[:200]
                errors.append(f"{ep.name}/{ep.model} HTTP {e.code}: {err_body}")
                if e.code == 429 or e.code >= 500:
                    self._set_cooldown(ep)
            except Exception as e:
                errors.append(f"{ep.name}/{ep.model} Virhe: {e}")

        raise RuntimeError(
            f"Kaikki roolin '{role}' mallit epäonnistuivat:\n  - " + "\n  - ".join(errors)
        )
