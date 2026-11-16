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
        if isinstance(rcfg, list):
            rcfg = {"chain": rcfg}
        if not isinstance(rcfg, dict):
            continue
        chain = rcfg.get("chain", []) or []
        chain_str = ", ".join(_toml_quote(str(x)) for x in chain)
        lines.append(f"[roles.{role}]")
        lines.append(f"chain = [{chain_str}]")
        if "enabled" in rcfg:
            lines.append(f"enabled = {'true' if bool(rcfg.get('enabled', True)) else 'false'}")
        if "retry_on_changes" in rcfg:
            lines.append(f"retry_on_changes = {'true' if bool(rcfg.get('retry_on_changes', True)) else 'false'}")
        if rcfg.get("model"):
            lines.append(f"model = {_toml_quote(str(rcfg.get('model')))}")
        if rcfg.get("provider"):
            lines.append(f"provider = {_toml_quote(str(rcfg.get('provider')))}")
        if rcfg.get("temperature") is not None:
            try:
                lines.append(f"temperature = {float(rcfg.get('temperature'))}")
            except Exception:
                pass
        if rcfg.get("prefer_tags"):
            tags = rcfg.get("prefer_tags") or []
            if isinstance(tags, list):
                lines.append("prefer_tags = [" + ", ".join(_toml_quote(str(x)) for x in tags) + "]")
        lines.append("")
    nodes = data.get("nodes", {}) or {}
    for name, n in nodes.items():
        if not isinstance(n, dict):
            continue
        lines.append(f"[nodes.{name}]")
        lines.append(f"endpoint = {_toml_quote(str(n.get('endpoint', '')))}")
        lines.append(f"provider_type = {_toml_quote(str(n.get('provider_type', 'openai_compat')))}")
        models = n.get("models") or []
        if isinstance(models, list):
            lines.append("models = [" + ", ".join(_toml_quote(str(x)) for x in models) + "]")
        if n.get("api_key_env"):
            lines.append(f"api_key_env = {_toml_quote(str(n.get('api_key_env')))}")
        lines.append(f"max_concurrent = {int(n.get('max_concurrent', 4))}")
        if n.get("rpm_limit") is not None:
            lines.append(f"rpm_limit = {int(n.get('rpm_limit'))}")
        lines.append(f"priority = {int(n.get('priority', 0))}")
        tags = n.get("tags") or []
        if isinstance(tags, list) and tags:
            lines.append("tags = [" + ", ".join(_toml_quote(str(x)) for x in tags) + "]")
        if "timeout" in n:
            lines.append(f"timeout = {int(n.get('timeout', 120))}")
        lines.append("")

    pool = data.get("pool", {}) or {}
    if pool:
        lines.append("[pool]")
        for k in ("max_attempts_per_request", "failure_threshold"):
            if k in pool:
                lines.append(f"{k} = {int(pool[k])}")
        for k in ("base_cooldown_seconds", "max_cooldown_seconds"):
            if k in pool:
                lines.append(f"{k} = {float(pool[k])}")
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
    if agent.get("audit_log"):
        lines.append(f"audit_log = {_toml_quote(str(agent.get('audit_log')))}")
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
class RoleConfig:
    name: str
    chain: list[str] = field(default_factory=list)
    enabled: bool = True
    retry_on_changes: bool = True
    model: str = ""
    provider: str = ""
    prefer_tags: list[str] = field(default_factory=list)
    temperature: float | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"chain": list(self.chain)}
        out["enabled"] = bool(self.enabled)
        out["retry_on_changes"] = bool(self.retry_on_changes)
        if self.model:
            out["model"] = self.model
        if self.provider:
            out["provider"] = self.provider
        if self.prefer_tags:
            out["prefer_tags"] = list(self.prefer_tags)
        if self.temperature is not None:
            out["temperature"] = float(self.temperature)
        return out


@dataclass
class NodeConfig:
    name: str
    endpoint: str
    provider_type: str = "openai_compat"
    models: list[str] = field(default_factory=list)
    api_key_env: str = ""
    max_concurrent: int = 4
    rpm_limit: int | None = None
    priority: int = 0
    tags: list[str] = field(default_factory=list)
    timeout: int = 120

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "endpoint": self.endpoint,
            "provider_type": self.provider_type,
            "models": list(self.models),
            "max_concurrent": int(self.max_concurrent),
            "priority": int(self.priority),
            "timeout": int(self.timeout),
        }
        if self.api_key_env:
            out["api_key_env"] = self.api_key_env
        if self.rpm_limit is not None:
            out["rpm_limit"] = int(self.rpm_limit)
        if self.tags:
            out["tags"] = list(self.tags)
        return out


@dataclass
class PoolConfigData:
    max_attempts_per_request: int = 3
    base_cooldown_seconds: float = 900.0
    max_cooldown_seconds: float = 3600.0
    failure_threshold: int = 2

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_attempts_per_request": int(self.max_attempts_per_request),
            "base_cooldown_seconds": float(self.base_cooldown_seconds),
            "max_cooldown_seconds": float(self.max_cooldown_seconds),
            "failure_threshold": int(self.failure_threshold),
        }


@dataclass
class AgentConfig:
    providers: dict[str, ProviderConfig] = field(default_factory=dict)
    role_chains: dict[str, list[str]] = field(default_factory=dict)
    role_settings: dict[str, RoleConfig] = field(default_factory=dict)
    nodes: dict[str, NodeConfig] = field(default_factory=dict)
    pool: PoolConfigData = field(default_factory=PoolConfigData)
    cooldown_seconds: int = 900
    max_cooldown_seconds: int = 3600
    max_llm_calls_per_run: int = 40
    tool_loop_default: bool = False
    audit_log_path: str = ""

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
        role_settings: dict[str, RoleConfig] = {}
        for role, rcfg in roles_raw.items():
            if isinstance(rcfg, list):
                # convenience: roles.name = ["provider"]
                rcfg = {"chain": rcfg}
            if not isinstance(rcfg, dict):
                raise ValueError(f"Role '{role}' is invalid")
            chain = rcfg.get("chain", [])
            if not isinstance(chain, list) or not all(isinstance(x, str) for x in chain):
                raise ValueError(f"Role '{role}' chain must be a list of strings")
            chain_list = list(chain)
            role_chains[role] = chain_list
            prefer_tags = rcfg.get("prefer_tags", []) or []
            if not isinstance(prefer_tags, list) or not all(isinstance(x, str) for x in prefer_tags):
                raise ValueError(f"Role '{role}' prefer_tags must be a list of strings")
            temp = rcfg.get("temperature", None)
            if temp is not None:
                temp = float(temp)
            role_settings[role] = RoleConfig(
                name=str(role),
                chain=chain_list,
                enabled=bool(rcfg.get("enabled", True)),
                retry_on_changes=bool(rcfg.get("retry_on_changes", True)),
                model=str(rcfg.get("model", "") or ""),
                provider=str(rcfg.get("provider", "") or ""),
                prefer_tags=[str(x) for x in prefer_tags],
                temperature=temp,
            )

        agent_raw = data.get("agent", {}) or {}
        cooldown_seconds = int(agent_raw.get("cooldown_seconds", 900))
        max_cooldown_seconds = int(agent_raw.get("max_cooldown_seconds", max(cooldown_seconds * 8, 3600)))
        max_llm_calls_per_run = int(agent_raw.get("max_llm_calls_per_run", 40))
        tool_loop_default = bool(agent_raw.get("tool_loop", False))
        audit_log_path = str(agent_raw.get("audit_log", "") or agent_raw.get("audit_log_path", "") or "")

        nodes_raw = data.get("nodes", {}) or {}
        nodes: dict[str, NodeConfig] = {}
        for name, ncfg in nodes_raw.items():
            if not isinstance(ncfg, dict):
                raise ValueError(f"Node '{name}' is invalid")
            endpoint = ncfg.get("endpoint") or ncfg.get("base_url")
            models = ncfg.get("models") or []
            if isinstance(models, str):
                models = [models]
            if not endpoint or not isinstance(models, list) or not models:
                raise ValueError(f"Node '{name}' requires endpoint and at least one model")
            tags = ncfg.get("tags") or []
            if isinstance(tags, str):
                tags = [tags]
            nodes[name] = NodeConfig(
                name=str(name),
                endpoint=str(endpoint),
                provider_type=str(ncfg.get("provider_type") or "openai_compat"),
                models=[str(m) for m in models],
                api_key_env=str(ncfg.get("api_key_env", "") or ""),
                max_concurrent=max(1, int(ncfg.get("max_concurrent", 4))),
                rpm_limit=(int(ncfg.get("rpm_limit")) if ncfg.get("rpm_limit") is not None else None),
                priority=int(ncfg.get("priority", 0)),
                tags=[str(t) for t in tags],
                timeout=int(ncfg.get("timeout", 120)),
            )

        pool_raw = data.get("pool", {}) or {}
        pool_cfg = PoolConfigData(
            max_attempts_per_request=max(1, int(pool_raw.get("max_attempts_per_request", 3))),
            base_cooldown_seconds=float(pool_raw.get("base_cooldown_seconds", cooldown_seconds)),
            max_cooldown_seconds=float(pool_raw.get("max_cooldown_seconds", max_cooldown_seconds)),
            failure_threshold=max(1, int(pool_raw.get("failure_threshold", 2))),
        )

        cfg = cls(
            providers=providers,
            role_chains=role_chains,
            role_settings=role_settings,
            nodes=nodes,
            pool=pool_cfg,
            cooldown_seconds=cooldown_seconds,
            max_cooldown_seconds=max_cooldown_seconds,
            max_llm_calls_per_run=max_llm_calls_per_run,
            tool_loop_default=tool_loop_default,
            audit_log_path=audit_log_path,
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        if not self.providers:
            raise ValueError("Configuration must define at least one provider")
        # Ensure role_settings/chains are consistent
        for role, chain in self.role_chains.items():
            rs = self.role_settings.get(role)
            if rs and not rs.chain:
                raise ValueError(f"Role '{role}' must have a non-empty chain")
            if not chain:
                raise ValueError(f"Role '{role}' must have a non-empty chain")
            for prov in chain:
                if prov not in self.providers:
                    raise ValueError(f"Role '{role}' references unknown provider '{prov}'")
        for role, rs in self.role_settings.items():
            if role not in self.role_chains:
                self.role_chains[role] = list(rs.chain)
        for required in ("planner", "coder"):
            if required not in self.role_chains:
                raise ValueError(f"Required role is missing: '{required}'")
            rs = self.role_settings.get(required)
            if rs is not None and not rs.enabled:
                raise ValueError(f"Required role '{required}' cannot be disabled")
        if self.cooldown_seconds < 0:
            raise ValueError("agent.cooldown_seconds cannot be negative")
        if self.max_cooldown_seconds < 0:
            raise ValueError("agent.max_cooldown_seconds cannot be negative")
        if self.max_llm_calls_per_run < 1:
            raise ValueError("agent.max_llm_calls_per_run must be >= 1")

    def role_config(self, role: str) -> RoleConfig | None:
        return self.role_settings.get(role)

    def is_role_enabled(self, role: str, default: bool = True) -> bool:
        rs = self.role_settings.get(role)
        if rs is None:
            return default and (role in self.role_chains)
        return bool(rs.enabled) and (role in self.role_chains)

    def reviewer_retry_enabled(self) -> bool:
        rs = self.role_settings.get("reviewer")
        if rs is None:
            return True
        return bool(rs.retry_on_changes)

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
        roles: dict[str, Any] = {}
        for role, chain in self.role_chains.items():
            rs = self.role_settings.get(role)
            if rs is not None:
                roles[role] = rs.to_dict()
            else:
                roles[role] = {"chain": list(chain)}
        agent = {
            "cooldown_seconds": self.cooldown_seconds,
            "max_cooldown_seconds": self.max_cooldown_seconds,
            "max_llm_calls_per_run": self.max_llm_calls_per_run,
            "tool_loop": self.tool_loop_default,
        }
        if self.audit_log_path:
            agent["audit_log"] = self.audit_log_path
        out: dict[str, Any] = {"providers": providers, "roles": roles, "agent": agent}
        if self.nodes:
            out["nodes"] = {name: n.to_dict() for name, n in self.nodes.items()}
            out["pool"] = self.pool.to_dict()
        elif self.pool != PoolConfigData():
            out["pool"] = self.pool.to_dict()
        return out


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
