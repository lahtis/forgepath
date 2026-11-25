from __future__ import annotations

import os
import tomllib
from dataclasses import asdict, dataclass, field
from ipaddress import ip_address, ip_network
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
_LAN_NETWORKS = tuple(ip_network(network) for network in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
))


def _parse_lan_allowlist(value: Any) -> tuple[str, ...]:
    error = "agent.lan_allowlist must be an array of private IPv4 or IPv6 ULA address literals"
    if not isinstance(value, (list, tuple)):
        raise ValueError(error)
    addresses = []
    for entry in value:
        if not isinstance(entry, str) or "%" in entry:
            raise ValueError(error)
        try:
            address = ip_address(entry)
        except ValueError:
            raise ValueError(error) from None
        if not any(address in network for network in _LAN_NETWORKS):
            raise ValueError(error)
        addresses.append(str(address))
    return tuple(dict.fromkeys(addresses))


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
        "tools": {
            "exec": {"enabled": False},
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

    tools = data.get("tools", {}) or {}
    exec_cfg = tools.get("exec", {}) or {} if isinstance(tools, dict) else {}
    if isinstance(exec_cfg, dict) and exec_cfg:
        lines.append("[tools.exec]")
        if "enabled" in exec_cfg:
            lines.append(f"enabled = {'true' if bool(exec_cfg.get('enabled')) else 'false'}")
        if exec_cfg.get("mode"):
            lines.append(f"mode = {_toml_quote(str(exec_cfg.get('mode')))}")
        if "timeout_max" in exec_cfg:
            lines.append(f"timeout_max = {int(exec_cfg.get('timeout_max', 300))}")
        env_allow = exec_cfg.get("env_allowlist")
        if isinstance(env_allow, list):
            lines.append("env_allowlist = [" + ", ".join(_toml_quote(str(x)) for x in env_allow) + "]")
        if exec_cfg.get("runner"):
            lines.append(f"runner = {_toml_quote(str(exec_cfg.get('runner')))}")
        if exec_cfg.get("oci_executable"):
            lines.append(f"oci_executable = {_toml_quote(str(exec_cfg.get('oci_executable')))}")
        if exec_cfg.get("oci_image"):
            lines.append(f"oci_image = {_toml_quote(str(exec_cfg.get('oci_image')))}")
        if exec_cfg.get("oci_network"):
            lines.append(f"oci_network = {_toml_quote(str(exec_cfg.get('oci_network')))}")
        if "oci_read_only_root" in exec_cfg:
            lines.append(f"oci_read_only_root = {'true' if bool(exec_cfg.get('oci_read_only_root')) else 'false'}")
        oci_extra = exec_cfg.get("oci_extra_args")
        if isinstance(oci_extra, list):
            lines.append("oci_extra_args = [" + ", ".join(_toml_quote(str(x)) for x in oci_extra) + "]")
        if exec_cfg.get("oci_memory"):
            lines.append(f"oci_memory = {_toml_quote(str(exec_cfg.get('oci_memory')))}")
        if exec_cfg.get("oci_cpus"):
            lines.append(f"oci_cpus = {_toml_quote(str(exec_cfg.get('oci_cpus')))}")
        if exec_cfg.get("oci_pids_limit") is not None:
            lines.append(f"oci_pids_limit = {int(exec_cfg.get('oci_pids_limit'))}")
        commands = exec_cfg.get("commands")
        if isinstance(commands, list) and commands:
            cmd_items = []
            for cmd in commands:
                if isinstance(cmd, list):
                    cmd_items.append("[" + ", ".join(_toml_quote(str(x)) for x in cmd) + "]")
            if cmd_items:
                lines.append("commands = [")
                for i, ci in enumerate(cmd_items):
                    suffix = "," if i < len(cmd_items) - 1 else ""
                    lines.append(f"  {ci}{suffix}")
                lines.append("]")
        lines.append("")

    agent = data.get("agent", {}) or {}
    lines.append("[agent]")
    lines.append(f"cooldown_seconds = {int(agent.get('cooldown_seconds', 900))}")
    if "max_cooldown_seconds" in agent:
        lines.append(f"max_cooldown_seconds = {int(agent.get('max_cooldown_seconds', 3600))}")
    if "max_llm_calls_per_run" in agent:
        lines.append(f"max_llm_calls_per_run = {int(agent.get('max_llm_calls_per_run', 40))}")
    if "max_diff_attempts_per_provider" in agent:
        lines.append(f"max_diff_attempts_per_provider = {int(agent.get('max_diff_attempts_per_provider', 3))}")
    if "tool_loop" in agent:
        lines.append(f"tool_loop = {'true' if bool(agent.get('tool_loop', False)) else 'false'}")
    if "hot_reload" in agent:
        lines.append(f"hot_reload = {'true' if bool(agent.get('hot_reload', False)) else 'false'}")
    if agent.get("lan_allowlist"):
        ips = ", ".join(_toml_quote(ip) for ip in agent["lan_allowlist"])
        lines.append(f"lan_allowlist = [{ips}]")
    if agent.get("audit_log"):
        lines.append(f"audit_log = {_toml_quote(str(agent.get('audit_log')))}")
    if agent.get("state_db"):
        lines.append(f"state_db = {_toml_quote(str(agent.get('state_db')))}")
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


ENV_FILENAME = ".env"


def get_global_config_path() -> Path:
    """Return XDG/global config path: <user_config_dir>/coding-agent/config.toml."""
    return Path(user_config_dir(APP_NAME)) / CONFIG_FILENAME


def get_global_env_path() -> Path:
    """Return global env file path: <user_config_dir>/coding-agent/.env."""
    return Path(user_config_dir(APP_NAME)) / ENV_FILENAME


def get_global_data_dir() -> Path:
    """Return global data dir: <user_config_dir>/coding-agent/data."""
    return Path(user_config_dir(APP_NAME)) / "data"


def get_default_state_db_path() -> Path:
    """Return default SQLite state DB path under the global config/data dir."""
    return get_global_data_dir() / "state.sqlite3"


def _parse_dotenv_line(line: str) -> tuple[str, str] | None:
    s = line.strip()
    if not s or s.startswith("#"):
        return None
    if s.lower().startswith("export "):
        s = s[7:].strip()
    if "=" not in s:
        return None
    key, value = s.split("=", 1)
    key = key.strip()
    if not key:
        return None
    # Basic env var name validation; be permissive but avoid nonsense.
    if not (key[0].isalpha() or key[0] == "_") or not all(c.isalnum() or c == "_" for c in key):
        return None
    value = value.strip()
    if len(value) >= 2 and ((value[0] == value[-1] == '"') or (value[0] == value[-1] == "'")):
        value = value[1:-1]
    return key, value


def load_dotenv_file(path: str | Path, *, override: bool = False) -> dict[str, str]:
    """Load KEY=VALUE pairs from a .env file into os.environ.

    Returns loaded keys/values (values should be treated as secrets). Existing
    environment variables win by default (override=False).
    """
    p = Path(path)
    if not p.is_file():
        return {}
    loaded: dict[str, str] = {}
    try:
        text = p.read_text(encoding="utf-8")
    except Exception:
        return {}
    for line in text.splitlines():
        parsed = _parse_dotenv_line(line)
        if parsed is None:
            continue
        key, value = parsed
        if not override and key in os.environ:
            continue
        os.environ[key] = value
        loaded[key] = value
    return loaded


_DOTENV_STATE: dict[str, Any] = {"path": None, "mtime_ns": None}


def load_global_dotenv(*, override: bool = False) -> Path | None:
    """Load ~/.config/coding-agent/.env if present. Returns path when loaded."""
    path = get_global_env_path()
    if not path.is_file():
        _DOTENV_STATE["path"] = str(path)
        _DOTENV_STATE["mtime_ns"] = None
        return None
    load_dotenv_file(path, override=override)
    try:
        _DOTENV_STATE["path"] = str(path)
        _DOTENV_STATE["mtime_ns"] = path.stat().st_mtime_ns
    except Exception:
        pass
    return path


def reload_global_dotenv_if_changed(*, override: bool = True) -> bool:
    """Reload global .env when its mtime changes.

    Uses override=True by default so updated key values take effect. Only keys
    present in the .env file are updated. Returns True when a reload happened.
    """
    path = get_global_env_path()
    try:
        exists = path.is_file()
        mtime_ns = path.stat().st_mtime_ns if exists else None
    except Exception:
        return False

    prev_path = _DOTENV_STATE.get("path")
    prev_mtime = _DOTENV_STATE.get("mtime_ns")
    if str(path) == prev_path and mtime_ns == prev_mtime:
        return False

    _DOTENV_STATE["path"] = str(path)
    _DOTENV_STATE["mtime_ns"] = mtime_ns
    if not exists:
        return False
    load_dotenv_file(path, override=override)
    return True


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    timeout: int = 120
    max_ctx: int = 4096
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        if self.supports_json_mode is None:
            out.pop("supports_json_mode", None)
        return out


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
    max_ctx: int = 4096
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0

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
        if int(self.max_ctx) != 4096:
            out["max_ctx"] = int(self.max_ctx)
        if bool(self.supports_tools):
            out["supports_tools"] = True
        if self.supports_json_mode is not None:
            out["supports_json_mode"] = bool(self.supports_json_mode)
        if str(self.tier) != "paid":
            out["tier"] = str(self.tier)
        if float(self.cost_in) != 0.0:
            out["cost_in"] = float(self.cost_in)
        if float(self.cost_out) != 0.0:
            out["cost_out"] = float(self.cost_out)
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
    max_diff_attempts_per_provider: int = 3
    tool_loop_default: bool = False
    audit_log_path: str = ""
    hot_reload: bool = False
    state_db_path: str = ""
    config_path: str = ""
    run_shell_enabled: bool = False
    run_shell_mode: str = "allowlist"  # allowlist | restricted-shell
    run_shell_allowlist: list[list[str]] = field(default_factory=list)
    run_shell_env_allowlist: list[str] = field(default_factory=lambda: ["PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "USER", "TMPDIR", "VIRTUAL_ENV", "PYTHONPATH", "COLORTERM"])
    run_shell_timeout_max: int = 300
    run_shell_runner: str = "local"  # local | oci
    oci_executable: str = "docker"
    oci_image: str = "python:3.12-slim"
    oci_network: str = "none"
    oci_read_only_root: bool = True
    oci_extra_args: list[str] = field(default_factory=list)
    oci_memory: str = ""
    oci_cpus: str = ""
    oci_pids_limit: int | None = None
    lan_allowlist: tuple[str, ...] = ()

    @classmethod
    def load(cls, path: str | Path) -> "AgentConfig":
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"Configuration file not found: {p}")
        with p.open("rb") as f:
            data = tomllib.load(f)
        cfg = cls.from_dict(data)
        cfg.config_path = str(p.resolve())
        return cfg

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
                max_ctx=max(1, int(cfg.get("max_ctx", 4096))),
                supports_tools=bool(cfg.get("supports_tools", False)),
                supports_json_mode=(bool(cfg["supports_json_mode"]) if "supports_json_mode" in cfg else None),
                tier=str(cfg.get("tier", "paid") or "paid"),
                cost_in=max(0.0, float(cfg.get("cost_in", 0.0))),
                cost_out=max(0.0, float(cfg.get("cost_out", 0.0))),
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
            if role == "security":
                if not isinstance(rcfg.get("enabled", False), bool):
                    raise ValueError("roles.security.enabled must be a boolean")
                if rcfg.get("strict_mode", False) is not False:
                    raise ValueError("The security role only supports reporting (strict_mode = false)")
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
                enabled=bool(rcfg.get("enabled", role != "security")),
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
        max_diff_attempts_per_provider = max(1, int(agent_raw.get("max_diff_attempts_per_provider", 3)))
        tool_loop_default = bool(agent_raw.get("tool_loop", False))
        audit_log_path = str(agent_raw.get("audit_log", "") or agent_raw.get("audit_log_path", "") or "")
        raw_state_db = agent_raw.get("state_db", agent_raw.get("state_db_path", ""))
        if isinstance(raw_state_db, bool):
            state_db_path = str(get_default_state_db_path()) if raw_state_db else ""
        else:
            state_db_path = str(raw_state_db or "").strip()
            if state_db_path.lower() in {"1", "true", "auto", "default"}:
                state_db_path = str(get_default_state_db_path())
        hot_reload = bool(agent_raw.get("hot_reload", False))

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
                max_ctx=max(1, int(ncfg.get("max_ctx", 4096))),
                supports_tools=bool(ncfg.get("supports_tools", False)),
                supports_json_mode=(bool(ncfg["supports_json_mode"]) if "supports_json_mode" in ncfg else None),
                tier=str(ncfg.get("tier", "paid") or "paid"),
                cost_in=max(0.0, float(ncfg.get("cost_in", 0.0))),
                cost_out=max(0.0, float(ncfg.get("cost_out", 0.0))),
            )

        pool_raw = data.get("pool", {}) or {}
        pool_cfg = PoolConfigData(
            max_attempts_per_request=max(1, int(pool_raw.get("max_attempts_per_request", 3))),
            base_cooldown_seconds=float(pool_raw.get("base_cooldown_seconds", cooldown_seconds)),
            max_cooldown_seconds=float(pool_raw.get("max_cooldown_seconds", max_cooldown_seconds)),
            failure_threshold=max(1, int(pool_raw.get("failure_threshold", 2))),
        )

        tools_raw = data.get("tools", {}) or {}
        exec_raw = tools_raw.get("exec", {}) or {} if isinstance(tools_raw, dict) else {}
        if not isinstance(exec_raw, dict):
            exec_raw = {}
        run_shell_enabled = bool(exec_raw.get("enabled", False))
        # Backward-compat alias (explicit opt-in only)
        if not run_shell_enabled:
            run_shell_raw = tools_raw.get("run_shell", {}) or {} if isinstance(tools_raw, dict) else {}
            if isinstance(run_shell_raw, dict):
                run_shell_enabled = bool(run_shell_raw.get("enabled", False))

        run_shell_mode = str(exec_raw.get("mode", "allowlist") or "allowlist").strip().lower()
        if run_shell_mode not in {"allowlist", "restricted-shell"}:
            raise ValueError("tools.exec.mode must be 'allowlist' or 'restricted-shell'")

        raw_allow = exec_raw.get("commands")
        if raw_allow is None:
            allow_obj = exec_raw.get("allowlist", {}) or {}
            if isinstance(allow_obj, dict):
                raw_allow = allow_obj.get("commands", [])
            elif isinstance(allow_obj, list):
                raw_allow = allow_obj
            else:
                raw_allow = []
        run_shell_allowlist: list[list[str]] = []
        if isinstance(raw_allow, list):
            for item in raw_allow:
                if isinstance(item, list) and all(isinstance(x, str) for x in item) and item:
                    run_shell_allowlist.append([str(x) for x in item])
                elif isinstance(item, str) and item.strip():
                    # convenience: "git status" -> ["git","status"] (simple split; prefer explicit argv)
                    run_shell_allowlist.append(item.strip().split())
                else:
                    raise ValueError("tools.exec allowlist commands must be argv lists of strings")

        raw_env_allow = exec_raw.get("env_allowlist")
        if raw_env_allow is None:
            run_shell_env_allowlist = ["PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "USER", "TMPDIR", "VIRTUAL_ENV", "PYTHONPATH", "COLORTERM"]
        elif isinstance(raw_env_allow, list) and all(isinstance(x, str) for x in raw_env_allow):
            run_shell_env_allowlist = [str(x) for x in raw_env_allow]
        else:
            raise ValueError("tools.exec.env_allowlist must be a list of strings")

        run_shell_timeout_max = max(1, int(exec_raw.get("timeout_max", 300)))

        run_shell_runner = str(exec_raw.get("runner", "local") or "local").strip().lower()
        if run_shell_runner not in {"local", "oci"}:
            raise ValueError("tools.exec.runner must be 'local' or 'oci'")
        oci_executable = str(exec_raw.get("oci_executable", "docker") or "docker").strip()
        oci_image = str(exec_raw.get("oci_image", "python:3.12-slim") or "python:3.12-slim").strip()
        oci_network = str(exec_raw.get("oci_network", "none") or "none").strip()
        oci_read_only_root = bool(exec_raw.get("oci_read_only_root", True))
        raw_oci_extra = exec_raw.get("oci_extra_args", []) or []
        if isinstance(raw_oci_extra, list) and all(isinstance(x, str) for x in raw_oci_extra):
            oci_extra_args = [str(x) for x in raw_oci_extra]
        else:
            raise ValueError("tools.exec.oci_extra_args must be a list of strings")
        oci_memory = str(exec_raw.get("oci_memory", "") or "").strip()
        oci_cpus = str(exec_raw.get("oci_cpus", "") or "").strip()
        oci_pids_raw = exec_raw.get("oci_pids_limit", None)
        oci_pids_limit = int(oci_pids_raw) if oci_pids_raw is not None and str(oci_pids_raw) != "" else None

        cfg = cls(
            providers=providers,
            role_chains=role_chains,
            role_settings=role_settings,
            nodes=nodes,
            pool=pool_cfg,
            cooldown_seconds=cooldown_seconds,
            max_cooldown_seconds=max_cooldown_seconds,
            max_llm_calls_per_run=max_llm_calls_per_run,
            max_diff_attempts_per_provider=max_diff_attempts_per_provider,
            tool_loop_default=tool_loop_default,
            audit_log_path=audit_log_path,
            hot_reload=hot_reload,
            state_db_path=state_db_path,
            lan_allowlist=_parse_lan_allowlist(agent_raw.get("lan_allowlist", [])),
            run_shell_enabled=run_shell_enabled,
            run_shell_mode=run_shell_mode,
            run_shell_allowlist=run_shell_allowlist,
            run_shell_env_allowlist=run_shell_env_allowlist,
            run_shell_timeout_max=run_shell_timeout_max,
            run_shell_runner=run_shell_runner,
            oci_executable=oci_executable,
            oci_image=oci_image,
            oci_network=oci_network,
            oci_read_only_root=oci_read_only_root,
            oci_extra_args=oci_extra_args,
            oci_memory=oci_memory,
            oci_cpus=oci_cpus,
            oci_pids_limit=oci_pids_limit,
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        _parse_lan_allowlist(self.lan_allowlist)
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
        if self.max_diff_attempts_per_provider < 1:
            raise ValueError("agent.max_diff_attempts_per_provider must be >= 1")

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
        providers = {name: p.to_dict() for name, p in self.providers.items()}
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
            "max_diff_attempts_per_provider": self.max_diff_attempts_per_provider,
            "tool_loop": self.tool_loop_default,
            "hot_reload": self.hot_reload,
        }
        if self.lan_allowlist:
            agent["lan_allowlist"] = list(self.lan_allowlist)
        if self.audit_log_path:
            agent["audit_log"] = self.audit_log_path
        if self.state_db_path:
            agent["state_db"] = self.state_db_path
        out: dict[str, Any] = {"providers": providers, "roles": roles, "agent": agent}
        exec_out: dict[str, Any] = {
            "enabled": bool(self.run_shell_enabled),
            "mode": str(self.run_shell_mode),
            "timeout_max": int(self.run_shell_timeout_max),
            "env_allowlist": list(self.run_shell_env_allowlist),
            "runner": str(self.run_shell_runner),
            "oci_executable": str(self.oci_executable),
            "oci_image": str(self.oci_image),
            "oci_network": str(self.oci_network),
            "oci_read_only_root": bool(self.oci_read_only_root),
            "oci_extra_args": list(self.oci_extra_args),
            "oci_memory": str(self.oci_memory),
            "oci_cpus": str(self.oci_cpus),
        }
        if self.oci_pids_limit is not None:
            exec_out["oci_pids_limit"] = int(self.oci_pids_limit)
        if self.run_shell_allowlist:
            exec_out["commands"] = [list(x) for x in self.run_shell_allowlist]
        out["tools"] = {"exec": exec_out}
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
