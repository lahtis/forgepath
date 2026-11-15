from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    timeout: int = 120


@dataclass
class AgentConfig:
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    role_chains: dict[str, list[str]] = field(default_factory=dict)
    cooldown_seconds: int = 900

    @classmethod
    def load(cls, path: str | Path) -> "AgentConfig":
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"Konfiguraatiotiedostoa ei löydy: {p}")
        with p.open("rb") as f:
            data = tomllib.load(f)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentConfig":
        providers_raw = data.get("providers", {}) or {}
        providers: dict[str, ProviderConfig] = {}
        for name, cfg in providers_raw.items():
            if not isinstance(cfg, dict):
                raise ValueError(f"Provider '{name}' on virheellinen")
            base_url = cfg.get("base_url")
            model = cfg.get("model")
            if not base_url or not model:
                raise ValueError(f"Provider '{name}' vaatii base_url ja model")
            providers[name] = ProviderConfig(
                name=name,
                base_url=str(base_url),
                model=str(model),
                api_key_env=str(cfg.get("api_key_env", "") or ""),
                timeout=int(cfg.get("timeout", 120)),
            )

        roles_raw = data.get("roles", {}) or {}
        role_chains: dict[str, list[str]] = {}
        for role, rcfg in roles_raw.items():
            if not isinstance(rcfg, dict):
                raise ValueError(f"Rooli '{role}' on virheellinen")
            chain = rcfg.get("chain", [])
            if not isinstance(chain, list) or not all(isinstance(x, str) for x in chain):
                raise ValueError(f"Roolin '{role}' chain pitää olla merkkijonolista")
            role_chains[role] = list(chain)

        agent_raw = data.get("agent", {}) or {}
        cooldown_seconds = int(agent_raw.get("cooldown_seconds", 900))

        cfg = cls(providers=providers, role_chains=role_chains, cooldown_seconds=cooldown_seconds)
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if not self.providers:
            raise ValueError("Konfiguraatiossa ei ole yhtään provideria")
        for role, chain in self.role_chains.items():
            if not chain:
                raise ValueError(f"Roolilla '{role}' ei ole chain-ketjua")
            for prov in chain:
                if prov not in self.providers:
                    raise ValueError(f"Rooli '{role}' viittaa tuntemattomaan provideriin '{prov}'")
        for required in ("planner", "coder"):
            if required not in self.role_chains:
                raise ValueError(f"Pakollinen rooli puuttuu: '{required}'")
        if self.cooldown_seconds < 0:
            raise ValueError("agent.cooldown_seconds ei voi olla negatiivinen")
