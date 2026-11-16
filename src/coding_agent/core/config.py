from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

try:
    from platformdirs import user_config_dir
except Exception:  # pragma: no cover - fallback for minimal environments
    def user_config_dir(appname: str) -> str:
        import os

        base = os.environ.get("XDG_CONFIG_HOME")
        if base:
            return os.path.join(base, appname)
        return os.path.join(os.path.expanduser("~"), ".config", appname)

APP_NAME = "coding-agent"
CONFIG_FILENAME = "config.toml"


def default_config_dict() -> dict[str, Any]:
    """Return a minimal starter config template (safe, no secrets)."""
    return {
        "providers": {
            "ollama-local": {
                "base_url": "http://localhost:11434/v1",
                "model": "qwen2.5-coder:14b",
                "api_key_env": "",
                "timeout": 120,
            }
        },
        "roles": {
            "planner": {"chain": ["ollama-local"]},
            "coder": {"chain": ["ollama-local"]},
        },
        "agent": {
            "cooldown_seconds": 900,
            "max_cooldown_seconds": 3600,
            "max_llm_calls_per_run": 40,
            "tool_loop": False,
        },
    }


def _toml_quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _dump_simple_toml(data: dict[str, Any]) -> str:
    """Minimal TOML writer for coding-agent config structures (fallback)."""
    lines: list[str] = []
    providers = data.get("providers", {}) or {}
    for name, p in providers.items():
        lines.append(f"[providers.{name}]")
        lines.append(f"base_url = {_toml_quote(str(p.get('base_url', '')))}")
        lines.append(f"model = {_toml_quote(str(p.get('model', '')))}")
        lines.append(f"api_key_env = {_toml_quote(str(p.get('api_key_env', '') or ''))}")
        lines.append(f"timeout = {int(p.get('timeout', 120))}")
        lines.append("")
    roles = data.get("roles", {}) or {}
    for role, rcfg in roles.items():
        chain = rcfg.get("chain", []) or []
        chain_str = ", ".join(_toml_quote(str(x)) for x in chain)
        lines.append(f"[roles.{role}]")
        lines.append(f"chain = [{chain_str}]")
        lines.append("")
    agent = data.get("agent", {}) or {}
    lines.append("[agent]")
    lines.append(f"cooldown_seconds = {int(agent.get('cooldown_seconds', 900))}")
    if "max_cooldown_seconds" in agent:
        lines.append(f"max_cooldown_seconds = {int(agent.get('max_cooldown_seconds', 3600))}")
    if "max_llm_calls_per_run" in agent:
        lines.append(f"max_llm_calls_per_run = {int(agent.get('max_llm_calls_per_run', 40))}")
    if "tool_loop" in agent:
        lines.append(f"tool_loop = {'true' if bool(agent.get('tool_loop', False)) else 'false'}")
    lines.append("")
    return "\n".join(lines)


def write_config_file(path: str | Path, data: dict[str, Any]) -> Path:
    """Write config dict as TOML (uses tomli_w when available)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        import tomli_w  # type: ignore

        with p.open("wb") as f:
            tomli_w.dump(data, f)
        return p
    except Exception:
        p.write_text(_dump_simple_toml(data), encoding="utf-8")
        return p


def masked_config_dict(cfg: AgentConfig) -> dict[str, Any]:
    """Return effective config dict without leaking secret values.

    API keys are not stored in config (only env var names). Env var names are
    shown as references; we do not read or print their values.
    """
    data = cfg.to_dict()
    providers = data.get("providers", {})
    for p in providers.values():
        env = p.get("api_key_env", "")
        # keep env reference name, but normalize empty; never include secret values
        p["api_key_env"] = env or ""
    return data


def get_global_config_path() -> Path:
    """Return XDG/global config path: <user_config_dir>/coding-agent/config.toml."""
    return Path(user_config_dir(APP_NAME)) / CONFIG_FILENAME


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    timeout: int = 120

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentConfig:
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    role_chains: dict[str, list[str]] = field(default_factory=dict)
    cooldown_seconds: int = 900
    max_cooldown_seconds: int = 3600
    max_llm_calls_per_run: int = 40
    tool_loop_default: bool = False

    @classmethod
    def load(cls, path: str | Path) -> "AgentConfig":
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"Configuration file not found: {p}")
        with p.open("rb") as f:
            data = tomllib.load(f)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentConfig":
        providers_raw = data.get("providers", {}) or {}
        providers: dict[str, ProviderConfig] = {}
        for name, cfg in providers_raw.items():
            if not isinstance(cfg, dict):
                raise ValueError(f"Provider '{name}' is invalid")
            base_url = cfg.get("base_url")
            model = cfg.get("model")
            if not base_url or not model:
                raise ValueError(f"Provider '{name}' requires base_url and model")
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
                raise ValueError(f"Role '{role}' is invalid")
            chain = rcfg.get("chain", [])
            if not isinstance(chain, list) or not all(isinstance(x, str) for x in chain):
                raise ValueError(f"Role '{role}' chain must be a list of strings")
            role_chains[role] = list(chain)

        agent_raw = data.get("agent", {}) or {}
        cooldown_seconds = int(agent_raw.get("cooldown_seconds", 900))
        max_cooldown_seconds = int(agent_raw.get("max_cooldown_seconds", max(cooldown_seconds * 8, 3600)))
        max_llm_calls_per_run = int(agent_raw.get("max_llm_calls_per_run", 40))
        tool_loop_default = bool(agent_raw.get("tool_loop", False))

        cfg = cls(
            providers=providers,
            role_chains=role_chains,
            cooldown_seconds=cooldown_seconds,
            max_cooldown_seconds=max_cooldown_seconds,
            max_llm_calls_per_run=max_llm_calls_per_run,
            tool_loop_default=tool_loop_default,
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if not self.providers:
            raise ValueError("Configuration must define at least one provider")
        for role, chain in self.role_chains.items():
            if not chain:
                raise ValueError(f"Role '{role}' must have a non-empty chain")
            for prov in chain:
                if prov not in self.providers:
                    raise ValueError(f"Role '{role}' references unknown provider '{prov}'")
        for required in ("planner", "coder"):
            if required not in self.role_chains:
                raise ValueError(f"Required role is missing: '{required}'")
        if self.cooldown_seconds < 0:
            raise ValueError("agent.cooldown_seconds cannot be negative")
        if self.max_cooldown_seconds < 0:
            raise ValueError("agent.max_cooldown_seconds cannot be negative")
        if self.max_llm_calls_per_run < 1:
            raise ValueError("agent.max_llm_calls_per_run must be >= 1")

    def to_dict(self) -> dict[str, Any]:
        providers = {
            name: {
                "base_url": p.base_url,
                "model": p.model,
                "api_key_env": p.api_key_env,
                "timeout": p.timeout,
            }
            for name, p in self.providers.items()
        }
        roles = {role: {"chain": list(chain)} for role, chain in self.role_chains.items()}
        agent = {
            "cooldown_seconds": self.cooldown_seconds,
            "max_cooldown_seconds": self.max_cooldown_seconds,
            "max_llm_calls_per_run": self.max_llm_calls_per_run,
            "tool_loop": self.tool_loop_default,
        }
        return {"providers": providers, "roles": roles, "agent": agent}


@dataclass(frozen=True)
class ResolvedConfigPath:
    path: Path
    source: str  # explicit | local | global | default-missing


def resolve_config_path(
    config_arg: str | None,
    repo_path: str | Path | None = None,
    cwd: str | Path | None = None,
) -> ResolvedConfigPath:
    """Resolve config path with replace-priority: explicit > local > global.

    Local candidates (when not explicit), preserving existing behavior:
    - ./config.toml (cwd)
    - <repo>/config.toml
    If neither exists locally, fall back to global XDG config.toml if present.
    If nothing exists, return ./config.toml as default-missing for a clear load error.
    """
    cwd_path = Path.cwd() if cwd is None else Path(cwd)
    if config_arg:
        p = Path(config_arg)
        resolved = p if p.is_absolute() else (cwd_path / p)
        return ResolvedConfigPath(path=resolved.resolve(), source="explicit")

    cwd_config = cwd_path / CONFIG_FILENAME
    if cwd_config.is_file():
        return ResolvedConfigPath(path=cwd_config.resolve(), source="local")

    if repo_path is not None:
        repo_config = Path(repo_path) / CONFIG_FILENAME
        if repo_config.is_file():
            return ResolvedConfigPath(path=repo_config.resolve(), source="local")

    global_config = get_global_config_path()
    if global_config.is_file():
        return ResolvedConfigPath(path=global_config.resolve(), source="global")

    return ResolvedConfigPath(path=cwd_config.resolve(), source="default-missing")
