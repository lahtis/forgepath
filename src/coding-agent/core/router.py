import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


@dataclass
class ProviderEndpoint:
    name: str
    base_url: str          # Esim. "http://localhost:11434/v1" tai "https://api.deepseek.com/v1"
    model: str             # Esim. "qwen2.5-coder:32b" tai "deepseek-reasoner"
    api_key_env: str = ""  # Ympäristömuuttujan nimi, esim. "DEEPSEEK_API_KEY" (tyhjä paikalliselle)
    timeout: int = 120


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str


class ModelRouter:
    def __init__(self, role_chains: dict[str, list[ProviderEndpoint]], cooldown_seconds: int = 900):
        """
        role_chains: Sanakirja rooleittain prioriteettijärjestyksessä.
        Esim. {"planner": [deepseek, gemini, local_qwen], "coder": [local_qwen, deepseek_coder]}
        """
        self.role_chains = role_chains
        self.cooldown_seconds = cooldown_seconds
        # Tallentaa aikaleiman (monotonic), johon asti tietty (provider, model) on jäähyllä
        self._cooldowns: dict[tuple[str, str], float] = {}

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
        """
        Lähettää pyynnön roolin mukaiselle malliketjulle.
        Kokeilee ehdokkaita järjestyksessä, kunnes jokin vastaa onnistuneesti.
        """
        candidates = self.role_chains.get(role)
        if not candidates:
            raise ValueError(f"Tuntematon rooli: {role}")

        errors: list[str] = []

        for ep in candidates:
            if self._is_on_cooldown(ep):
                errors.append(f"{ep.name}/{ep.model}: jäähyllä (cooldown)")
                continue

            api_key = "ollama"  # Ollama hyväksyy minkä tahansa merkkijonon OpenAI-rajapinnassa
            if ep.api_key_env:
                api_key = os.environ.get(ep.api_key_env, "")
                if not api_key:
                    errors.append(f"{ep.name}: ympäristömuuttuja {ep.api_key_env} puuttuu")
                    continue

            try:
                content = self._post_chat_completion(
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
                # 429 = Rate limit / kiintiö täynnä, 5xx = palvelin tukossa -> laitetaan jäähylle
                if e.code == 429 or e.code >= 500:
                    self._set_cooldown(ep)
            except Exception as e:
                errors.append(f"{ep.name}/{ep.model} Virhe: {e}")

        raise RuntimeError(f"Kaikki roolin '{role}' mallit epäonnistuivat:\n  - " + "\n  - ".join(errors))

    def _post_chat_completion(
        self,
        ep: ProviderEndpoint,
        api_key: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
    ) -> str:
        url = f"{ep.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": ep.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "stream": False,
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "LocalGitCodingAgent/0.1",
            },
            method="POST",
        )

        with urllib.request.urlopen(req, timeout=ep.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
