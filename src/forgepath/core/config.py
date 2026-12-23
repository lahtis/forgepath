from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import date, time
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .api_budgets import ApiBudgetConfig
from .errors.providers import is_ollama_endpoint
from .limit_catalog import ProviderConfig as ProviderLimitConfig
from .limit_catalog import template_limit_overrides
from .model_quality import ModelQualityConfig
from .provider_error_policy import ProviderErrorPolicy
from .rate_limits import RateLimitConfig
from .skills import SkillsConfig
from .utils.safe_http_common import MAX_RESPONSE_BYTES
from .utils.safe_local_http import LOOPBACK_HOSTS

try:
    from platformdirs import user_config_dir
except Exception:  # pragma: no cover - fallback for minimal environments
    def user_config_dir(appname: str) -> str:
        import os

        base = os.environ.get("XDG_CONFIG_HOME")
        if base:
            return os.path.join(base, appname)
        return os.path.join(os.path.expanduser("~"), ".config", appname)

APP_NAME = "forgepath"
CONFIG_FILENAME = "config.toml"
BANDIT_SEVERITIES = ("low", "medium", "high")
DEFAULT_BANDIT_MIN_SEVERITY = "high"
TESTER_CHECK_TOOLS = {
    "pytest": "run_tests",
    "ruff": "run_linter",
    "ruff-format": "run_linter",
    "mypy": "run_typecheck",
    "pyright": "run_typecheck",
    "eslint": "run_eslint",
    "bandit": "run_bandit",
}
_MAX_MODELS_RESPONSE_BYTES = 16 * 1024 * 1024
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


DEFAULT_MAX_PLANNER_RETRIES = 1
DEFAULT_CODER_REPO_MAP_CHARS = 6_000
DEFAULT_PLANNER_REPO_MAP_CHARS = 12_000
DEFAULT_MAX_CONTEXT_FILES = 12


def default_config_dict() -> dict[str, Any]:
    """Return a minimal starter config template (safe, no secrets)."""
    return {
        "providers": {
            "ollama-local": {
                "base_url": "http://localhost:11434/v1",
                "model": "qwen2.5-coder:14b",
                "api_key_env": "",
                "timeout": 300,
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
            "max_planner_retries": DEFAULT_MAX_PLANNER_RETRIES,
            "coder_repo_map_chars": DEFAULT_CODER_REPO_MAP_CHARS,
            "planner_repo_map_chars": DEFAULT_PLANNER_REPO_MAP_CHARS,
            "max_context_files": DEFAULT_MAX_CONTEXT_FILES,
            "verify_default": True,
            "tool_loop": False,
            "state_db": "auto",
        },
        "tools": {
            "exec": {"enabled": False},
            "optional": {"jedi": "auto", "pyright": "auto", "libcst": "auto"},
        },
    }


def _toml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("\x7f", r"\u007f")


def _toml_key(value: str) -> str:
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else _toml_quote(value)


def _is_ci_env(env: dict[str, str] | None = None) -> bool:
    e = os.environ if env is None else env
    for k in ("CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILDKITE", "JENKINS_URL", "TEAMCITY_VERSION", "TF_BUILD"):
        v = str(e.get(k, "")).strip().lower()
        if v and v not in {"0", "false", "no"}:
            return True
    return False


def resolve_exec_runner(config: Any, *, env: dict[str, str] | None = None) -> str:
    """Resolve effective exec runner. Opt-in sandbox_profile can promote local->sandbox in CI/always."""
    runner = str(getattr(config, "run_shell_runner", "local") or "local").lower()
    profile = str(getattr(config, "run_shell_sandbox_profile", "off") or "off").lower()
    sandbox_runner = str(getattr(config, "run_shell_sandbox_runner", "bwrap") or "bwrap").lower()
    if runner != "local" or profile == "off":
        return runner
    if profile == "always" or (profile == "ci" and _is_ci_env(env)):
        return sandbox_runner if sandbox_runner in {"bwrap", "oci", "firejail", "runsc"} else "bwrap"
    return runner


def _toml_value(value: Any) -> str:
    if isinstance(value, str):
        return _toml_quote(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_toml_key(key)} = {_toml_value(item)}" for key, item in value.items()) + " }"
    raise TypeError(f"Unsupported TOML value type: {type(value).__name__}")


def _dump_simple_toml(data: dict[str, Any]) -> str:
    """Serialize TOML values without dropping unknown configuration fields."""
    sections: list[str] = []

    def add_table(table: dict[str, Any], keys: tuple[str, ...] = ()) -> None:
        lines = [f"{_toml_key(key)} = {_toml_value(value)}" for key, value in table.items() if not isinstance(value, dict)]
        if keys and (lines or not table):
            lines.insert(0, "[" + ".".join(map(_toml_key, keys)) + "]")
        if lines:
            sections.append("\n".join(lines))
        for key, value in table.items():
            if isinstance(value, dict):
                add_table(value, (*keys, key))

    add_table(data)
    return "\n\n".join(sections) + "\n"


def write_config_file(path: str | Path, data: dict[str, Any]) -> Path:
    """Serialize completely and atomically replace the config file."""
    try:
        import tomli_w
    except ImportError:
        content = _dump_simple_toml(data)
    else:
        content = tomli_w.dumps(data)
    return write_config_text(path, content)


def write_config_text(path: str | Path, content: str) -> Path:
    """Atomically replace a configuration file with prevalidated text."""
    path = Path(path)
    target = path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        mode = stat.S_IMODE(target.stat().st_mode)
    except FileNotFoundError:
        mode = None
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content.encode("utf-8"))
        if mode is not None:
            temporary.chmod(mode)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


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

    # Defensive redaction for any unexpected sensitive fields in config dumps.
    from .redaction import redact_mapping

    redacted = redact_mapping(data, redact_secrets_in_strings=False)
    # Restore env var reference names (they are references, not secrets).
    for name, p in providers.items():
        rp = redacted.get("providers", {}).get(name, {})
        if isinstance(rp, dict):
            rp["api_key_env"] = p.get("api_key_env", "")
    return redacted


ENV_FILENAME = ".env"


def get_global_config_path() -> Path:
    """Return XDG/global config path: <user_config_dir>/forgepath/config.toml."""
    return Path(user_config_dir(APP_NAME)) / CONFIG_FILENAME


def get_global_env_path() -> Path:
    """Return global env file path: <user_config_dir>/forgepath/.env."""
    return Path(user_config_dir(APP_NAME)) / ENV_FILENAME


def get_global_data_dir() -> Path:
    """Return global data dir: <user_config_dir>/forgepath/data."""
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


def _dotenv_file_permission_warning(path: Path) -> str | None:
    """Return warning when .env permissions are too open (Unix)."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except Exception:
        return None
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        return (
            f"Secrets file has permissive permissions ({oct(mode)}): {path}. "
            "Recommended: chmod 600 on the file and 700 on its directory."
        )
    return None


def is_safe_dotenv_path(path: str | Path) -> bool:
    """Allow .env only from user-specific locations, not project/shared config dirs."""
    try:
        p = Path(path).expanduser().resolve()
    except Exception:
        return False
    home = Path.home().resolve()
    try:
        p.relative_to(home)
    except Exception:
        return False
    # Disallow loading .env from inside a git repo working tree by default safety rule.
    # Caller can still point to ~/.config/forgepath/.env (outside repos).
    cur = p.parent
    for parent in [cur, *cur.parents]:
        if (parent / ".git").exists():
            return False
        if parent == home:
            break
    return True


def load_dotenv_file(
    path: str | Path,
    *,
    override: bool = False,
    allowed_keys: set[str] | None = None,
) -> dict[str, str]:
    """Load KEY=VALUE pairs from a .env file into os.environ.

    Existing environment variables win by default (override=False). When
    allowed_keys is provided, override=True only applies to keys in that set
    (used for safe reload of previously dotenv-managed keys). Returns loaded
    key/value pairs; callers must not log values.
    """
    p = Path(path).expanduser()
    if not p.is_file():
        return {}
    from .redaction import scrub_secret_text

    perm_warning = _dotenv_file_permission_warning(p)
    if perm_warning:
        print(f"Warning: {scrub_secret_text(str(perm_warning))}", file=sys.stderr)
    loaded: dict[str, str] = {}
    try:
        text = p.read_text(encoding="utf-8")
    except Exception as exc:
        print(
            f"Warning: Could not read dotenv file {p}: {scrub_secret_text(exc.__class__.__name__)}",
            file=sys.stderr,
        )
        return {}
    for line in text.splitlines():
        parsed = _parse_dotenv_line(line)
        if parsed is None:
            continue
        key, value = parsed
        if key in os.environ:
            if not override:
                continue
            if allowed_keys is not None and key not in allowed_keys:
                continue
        os.environ[key] = value
        loaded[key] = value
    return loaded


_DOTENV_STATE: dict[str, Any] = {"path": None, "mtime_ns": None, "loaded_keys": set()}


def _resolve_dotenv_path(path: str | Path | None = None) -> Path:
    if path is None or str(path).strip() == "":
        return get_global_env_path()
    return Path(str(path)).expanduser()


def load_global_dotenv(
    *,
    override: bool = False,
    path: str | Path | None = None,
    enabled: bool = True,
) -> Path | None:
    """Load a user-specific dotenv file (default: ~/.config/forgepath/.env).

    Optional and safe by default: existing environment variables win. The file
    must be outside git repositories and under the user's home directory.
    """
    if not enabled:
        return None
    p = _resolve_dotenv_path(path)
    if not is_safe_dotenv_path(p):
        from .redaction import scrub_secret_text

        print(
            f"Warning: Ignoring dotenv path outside a user-specific safe location: {scrub_secret_text(str(p))}",
            file=sys.stderr,
        )
        return None
    if not p.is_file():
        _DOTENV_STATE["path"] = str(p)
        _DOTENV_STATE["mtime_ns"] = None
        _DOTENV_STATE["loaded_keys"] = set()
        return None
    loaded = load_dotenv_file(p, override=override)
    try:
        _DOTENV_STATE["path"] = str(p)
        _DOTENV_STATE["mtime_ns"] = p.stat().st_mtime_ns
        _DOTENV_STATE["loaded_keys"] = set(loaded.keys())
    except Exception:
        _DOTENV_STATE["loaded_keys"] = set(loaded.keys())
    return p


def reload_global_dotenv_if_changed(
    *,
    override: bool = True,
    path: str | Path | None = None,
    enabled: bool = True,
) -> bool:
    """Reload dotenv when its mtime changes.

    Uses override=True only for keys previously loaded from dotenv (or keys now
    present in the dotenv file when no prior managed-key set exists), so
    unrelated shell environment variables are not overwritten unexpectedly.
    """
    if not enabled:
        return False
    p = _resolve_dotenv_path(path)
    if not is_safe_dotenv_path(p):
        return False
    try:
        exists = p.is_file()
        mtime_ns = p.stat().st_mtime_ns if exists else None
    except Exception:
        return False

    prev_path = _DOTENV_STATE.get("path")
    prev_mtime = _DOTENV_STATE.get("mtime_ns")
    if str(p) == prev_path and mtime_ns == prev_mtime:
        return False

    _DOTENV_STATE["path"] = str(p)
    _DOTENV_STATE["mtime_ns"] = mtime_ns
    if not exists:
        _DOTENV_STATE["loaded_keys"] = set()
        return False
    allowed = set(_DOTENV_STATE.get("loaded_keys") or set())
    loaded = load_dotenv_file(p, override=override, allowed_keys=allowed if allowed else None)
    _DOTENV_STATE["loaded_keys"] = set(loaded.keys()) | allowed
    return True


def load_dotenv_for_config(cfg: AgentConfig) -> Path | None:
    """Load dotenv according to agent config (optional, user-specific path only)."""
    return load_global_dotenv(
        enabled=bool(getattr(cfg, "load_dotenv", True)),
        path=str(getattr(cfg, "dotenv_path", "") or "") or None,
        override=False,
    )


def _parse_provider_quota(raw: Any) -> dict[str, Any]:
    import math

    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("provider quota must be a table")
    for key in ("rpm", "rpd", "tpm", "tpd", "output_token_estimate"):
        if key in raw and (type(raw[key]) is not int or raw[key] < 0):
            raise ValueError(f"provider quota {key} must be a nonnegative integer")
    if "budget_pool" in raw and not isinstance(raw["budget_pool"], str):
        raise ValueError("provider quota budget_pool must be a string")
    multipliers = raw.get("multipliers", {})
    if not isinstance(multipliers, dict) or any(
        type(value) not in (int, float) or not math.isfinite(value) or value <= 0
        for value in multipliers.values()
    ):
        raise ValueError("provider quota multipliers must be positive finite numbers")
    if raw.get("retry_scope", "model") not in ("model", "pool"):
        raise ValueError("provider quota retry_scope must be model or pool")
    return dict(raw)


@dataclass
class ProviderConfig:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    api_key_optional: bool = False
    timeout: int = 120
    max_ctx: int = 8192
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0
    models_response_max_bytes: int = MAX_RESPONSE_BYTES
    extra_body: dict[str, Any] = field(default_factory=dict)
    num_ctx: int | None = None
    error_policy: str = ""
    model_switching: bool = False
    quota: dict[str, Any] = field(default_factory=dict)
    models: list[str] = field(default_factory=list)
    model_context_windows: dict[str, int] = field(default_factory=dict)
    gtk4_model_context_windows: dict[str, int] = field(default_factory=dict)
    model_response_tokens: dict[str, dict[str, int]] = field(default_factory=dict)
    api_version: str = ""
    deployment_id: str = ""
    model_switching_static: bool = False

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        if self.supports_json_mode is None:
            out.pop("supports_json_mode", None)
        if not self.extra_body:
            out.pop("extra_body", None)
        if self.num_ctx is None:
            out.pop("num_ctx")
        if not self.error_policy:
            out.pop("error_policy")
        if not self.model_switching:
            out.pop("model_switching")
        if not self.model_switching_static:
            out.pop("model_switching_static")
        if not self.api_key_optional:
            out.pop("api_key_optional", None)
        if not self.quota:
            out.pop("quota")
        if not self.model_context_windows:
            out.pop("model_context_windows", None)
        if not self.gtk4_model_context_windows:
            out.pop("gtk4_model_context_windows", None)
        if not self.model_response_tokens:
            out.pop("model_response_tokens", None)
        if not self.models:
            out.pop("models")
        if not self.api_version:
            out.pop("api_version", None)
        if not self.deployment_id:
            out.pop("deployment_id", None)
        return out


def _parse_context_windows(field: str, *, cfg: dict[str, Any], name: str) -> dict[str, int]:
    raw = cfg.get(field, {})
    if not isinstance(raw, dict) or any(
        not isinstance(model_id, str) or not model_id.strip() or type(size) is not int or size < 1
        for model_id, size in raw.items()
    ):
        raise ValueError(f"Provider '{name}' {field} must map model IDs to positive integers")
    return dict(raw)

def _parse_model_response_tokens(raw: Any, label: str) -> dict[str, dict[str, int]]:
    if not isinstance(raw, dict):
        raise ValueError(f"{label}.model_response_tokens must be a table of roles")
    for role, models in raw.items():
        if not isinstance(role, str) or not role.strip() or not isinstance(models, dict) or any(
            not isinstance(model, str) or not model.strip() or type(value) is not int or value < 1
            for model, value in models.items()
        ):
            raise ValueError(f"{label}.model_response_tokens must map roles and model IDs to positive integers")
    return {role: dict(models) for role, models in raw.items()}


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
    required_checks: list[str] = field(default_factory=list)
    bandit_min_severity: str = DEFAULT_BANDIT_MIN_SEVERITY
    ruff_fix_imports: bool = False
    ruff_format_edits: bool = False
    security_triage: bool | None = None
    response_tokens: int | None = None

    @property
    def uses_security_model(self) -> bool:
        return bool(self.chain) if self.security_triage is None else self.security_triage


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
        if self.response_tokens is not None:
            out["response_tokens"] = self.response_tokens
        if self.temperature is not None:
            out["temperature"] = float(self.temperature)
        if self.required_checks:
            out["required_checks"] = list(self.required_checks)
        if self.ruff_format_edits:
            out["ruff_format_edits"] = True
        if self.ruff_fix_imports:
            out["ruff_fix_imports"] = True
        if self.bandit_min_severity != DEFAULT_BANDIT_MIN_SEVERITY:
            out["bandit_min_severity"] = self.bandit_min_severity
        if self.security_triage is not None:
            out["triage"] = self.security_triage
        return out


@dataclass
class NodeConfig:
    name: str
    endpoint: str
    provider_type: str = "openai_compat"
    models: list[str] = field(default_factory=list)
    api_key_env: str = ""
    api_key_optional: bool = False
    max_concurrent: int = 4
    rpm_limit: int | None = None
    priority: int = 0
    tags: list[str] = field(default_factory=list)
    role: str = ""
    fallback: bool = False
    timeout: int = 120
    max_ctx: int = 8192
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0
    gtk4_model_context_windows: dict[str, int] = field(default_factory=dict)
    model_response_tokens: dict[str, dict[str, int]] = field(default_factory=dict)
    model_switching_static: bool = False

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "endpoint": self.endpoint,
            "provider_type": self.provider_type,
            "models": list(self.models),
            "max_concurrent": int(self.max_concurrent),
            "priority": int(self.priority),
            "timeout": int(self.timeout),
        }
        if self.model_switching_static:
            out["model_switching_static"] = True
        if self.fallback:
            out["fallback"] = True
        if self.role:
            out["role"] = self.role
        if self.api_key_env:
            out["api_key_env"] = self.api_key_env
        if self.api_key_optional:
            out["api_key_optional"] = True
        if self.rpm_limit is not None:
            out["rpm_limit"] = int(self.rpm_limit)
        if self.tags:
            out["tags"] = list(self.tags)
        if int(self.max_ctx) != 8192:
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
        if self.gtk4_model_context_windows:
            out["gtk4_model_context_windows"] = self.gtk4_model_context_windows
        if self.model_response_tokens:
            out["model_response_tokens"] = self.model_response_tokens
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
class McpDiscoveryConfig:
    enabled: bool = True
    cache_enabled: bool = True
    refresh_on_startup: bool = False

    @classmethod
    def from_dict(cls, data: Any) -> McpDiscoveryConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("mcp.discovery must be a table")
        return cls(
            enabled=bool(data.get("enabled", True)),
            cache_enabled=bool(data.get("cache_enabled", True)),
            refresh_on_startup=bool(data.get("refresh_on_startup", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "cache_enabled": bool(self.cache_enabled),
            "refresh_on_startup": bool(self.refresh_on_startup),
        }


@dataclass
class McpSelectionConfig:
    strategy: str = "hybrid"  # rules | hybrid
    allow_dynamic_loading: bool = True
    max_dynamic_loads: int = 3

    @classmethod
    def from_dict(cls, data: Any) -> McpSelectionConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("mcp.selection must be a table")
        strategy = str(data.get("strategy", "hybrid") or "hybrid").strip().lower()
        if strategy not in {"rules", "hybrid"}:
            raise ValueError("mcp.selection.strategy must be 'rules' or 'hybrid'")
        return cls(
            strategy=strategy,
            allow_dynamic_loading=bool(data.get("allow_dynamic_loading", True)),
            max_dynamic_loads=max(0, int(data.get("max_dynamic_loads", 3))),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy": str(self.strategy),
            "allow_dynamic_loading": bool(self.allow_dynamic_loading),
            "max_dynamic_loads": int(self.max_dynamic_loads),
        }


@dataclass
class McpServerConfig:
    name: str
    enabled: bool = True
    autoload: bool = False
    transport: str = "stdio"  # stdio | streamable-http
    command: str = ""
    args: list[str] = field(default_factory=list)
    url: str = ""
    categories: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    bearer_token_env: str = ""
    oauth: bool = False
    oauth_client_id: str = ""
    oauth_scopes: list[str] = field(default_factory=list)
    allow_model_calls: bool = False

    @classmethod
    def from_dict(cls, name: str, data: Any) -> McpServerConfig:
        if not isinstance(data, dict):
            raise ValueError(f"mcp.servers.{name} must be a table")
        transport = str(data.get("transport", "stdio") or "stdio").strip().lower()
        if transport not in {"stdio", "streamable-http"}:
            raise ValueError(f"mcp.servers.{name}.transport must be 'stdio' or 'streamable-http'")
        args = data.get("args", []) or []
        if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
            raise ValueError(f"mcp.servers.{name}.args must be a list of strings")
        categories = data.get("categories", []) or []
        if not isinstance(categories, list) or not all(isinstance(x, str) for x in categories):
            raise ValueError(f"mcp.servers.{name}.categories must be a list of strings")
        allowed_tools = data.get("allowed_tools", []) or []
        if not isinstance(allowed_tools, list) or not all(isinstance(x, str) for x in allowed_tools):
            raise ValueError(f"mcp.servers.{name}.allowed_tools must be a list of strings")
        oauth = data.get("oauth", False)
        if not isinstance(oauth, bool):
            raise ValueError(f"mcp.servers.{name}.oauth must be a boolean")
        allow_model_calls = data.get("allow_model_calls", False)
        if not isinstance(allow_model_calls, bool):
            raise ValueError(f"mcp.servers.{name}.allow_model_calls must be a boolean")
        scopes = data.get("oauth_scopes", [])
        if not isinstance(scopes, list) or not all(isinstance(s, str) and s.strip() for s in scopes):
            raise ValueError(f"mcp.servers.{name}.oauth_scopes must be a list of non-empty strings")
        return cls(
            name=str(name),
            enabled=bool(data.get("enabled", True)),
            autoload=bool(data.get("autoload", False)),
            transport=transport,
            command=str(data.get("command", "") or ""),
            args=[str(x) for x in args],
            url=str(data.get("url", "") or "").strip(),
            categories=[str(x) for x in categories],
            allowed_tools=[str(x) for x in allowed_tools],
            bearer_token_env=str(data.get("bearer_token_env", "") or "").strip(),
            oauth=oauth,
            oauth_client_id=str(data.get("oauth_client_id", "") or "").strip(),
            oauth_scopes=scopes,
            allow_model_calls=allow_model_calls,
        )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "enabled": bool(self.enabled),
            "autoload": bool(self.autoload),
            "transport": str(self.transport),
        }
        if self.command:
            out["command"] = str(self.command)
        if self.args:
            out["args"] = list(self.args)
        if self.url:
            out["url"] = str(self.url)
        if self.categories:
            out["categories"] = list(self.categories)
        if self.allowed_tools:
            out["allowed_tools"] = list(self.allowed_tools)
        if self.bearer_token_env:
            out["bearer_token_env"] = self.bearer_token_env
        if self.oauth:
            out["oauth"] = True
        if self.oauth_client_id:
            out["oauth_client_id"] = self.oauth_client_id
        if self.oauth_scopes:
            out["oauth_scopes"] = list(self.oauth_scopes)
        if self.allow_model_calls:
            out["allow_model_calls"] = True
        return out


@dataclass
class McpConfig:
    enabled: bool = False
    loading_strategy: str = "lazy"  # eager | lazy | manual | hybrid | disabled
    max_active_servers: int = 3
    max_active_tools: int = 8
    max_tool_schema_tokens: int = 2400
    discovery_cache_ttl: int = 3600
    idle_timeout: int = 300
    discovery: McpDiscoveryConfig = field(default_factory=McpDiscoveryConfig)
    selection: McpSelectionConfig = field(default_factory=McpSelectionConfig)
    servers: dict[str, McpServerConfig] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Any) -> McpConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("mcp must be a table")
        loading_strategy = str(data.get("loading_strategy", "lazy") or "lazy").strip().lower()
        if loading_strategy not in {"eager", "lazy", "manual", "hybrid", "disabled"}:
            raise ValueError("mcp.loading_strategy must be 'eager', 'lazy', 'manual', 'hybrid', or 'disabled'")
        discovery = McpDiscoveryConfig.from_dict(data.get("discovery"))
        selection = McpSelectionConfig.from_dict(data.get("selection"))
        servers_raw = data.get("servers", {}) or {}
        if not isinstance(servers_raw, dict):
            raise ValueError("mcp.servers must be a table")
        servers: dict[str, McpServerConfig] = {}
        for name, scfg in servers_raw.items():
            servers[str(name)] = McpServerConfig.from_dict(str(name), scfg)
        return cls(
            enabled=bool(data.get("enabled", False)),
            loading_strategy=loading_strategy,
            max_active_servers=max(0, int(data.get("max_active_servers", 3))),
            max_active_tools=max(0, int(data.get("max_active_tools", 8))),
            max_tool_schema_tokens=max(0, int(data.get("max_tool_schema_tokens", 2400))),
            discovery_cache_ttl=max(0, int(data.get("discovery_cache_ttl", 3600))),
            idle_timeout=max(0, int(data.get("idle_timeout", 300))),
            discovery=discovery,
            selection=selection,
            servers=servers,
        )

    def validate(self) -> None:
        if self.loading_strategy not in {"eager", "lazy", "manual", "hybrid", "disabled"}:
            raise ValueError("mcp.loading_strategy must be 'eager', 'lazy', 'manual', 'hybrid', or 'disabled'")
        for name, val in (
            ("max_active_servers", self.max_active_servers),
            ("max_active_tools", self.max_active_tools),
            ("max_tool_schema_tokens", self.max_tool_schema_tokens),
            ("discovery_cache_ttl", self.discovery_cache_ttl),
            ("idle_timeout", self.idle_timeout),
        ):
            if type(val) is not int or val < 0:
                raise ValueError(f"mcp.{name} must be a non-negative integer")
        if self.selection.strategy not in {"rules", "hybrid"}:
            raise ValueError("mcp.selection.strategy must be 'rules' or 'hybrid'")
        if type(self.selection.max_dynamic_loads) is not int or self.selection.max_dynamic_loads < 0:
            raise ValueError("mcp.selection.max_dynamic_loads must be a non-negative integer")
        for sname, srv in self.servers.items():
            if srv.transport not in {"stdio", "streamable-http"}:
                raise ValueError(f"mcp.servers.{sname}.transport must be 'stdio' or 'streamable-http'")
            if srv.transport == "stdio" and not srv.command.strip():
                raise ValueError(f"mcp.servers.{sname}.command is required for stdio transport")
            if srv.transport == "streamable-http" and not srv.url.strip():
                raise ValueError(f"mcp.servers.{sname}.url is required for streamable-http transport")
            if srv.transport == "streamable-http":
                try:
                    url = urlsplit(srv.url)
                    is_loopback = url.hostname in LOOPBACK_HOSTS
                    valid = (
                        (url.scheme == "https" or (url.scheme == "http" and is_loopback))
                        and url.hostname and url.port != 0 and url.username is None
                        and not url.fragment and "\\" not in srv.url
                        and all(ord(ch) > 32 for ch in srv.url)
                    )
                except ValueError:
                    valid = False
                if not valid:
                    raise ValueError(f"mcp.servers.{sname}.url must be HTTPS or loopback HTTP without credentials or fragments")
                if srv.oauth and is_loopback:
                    raise ValueError(f"mcp.servers.{sname}: OAuth requires a public HTTPS MCP server")
            if srv.oauth and srv.bearer_token_env:
                raise ValueError(f"mcp.servers.{sname}: choose either oauth or bearer_token_env")
            if srv.transport != "streamable-http" and (srv.oauth or srv.bearer_token_env):
                raise ValueError(f"mcp.servers.{sname}: HTTP authentication requires streamable-http")
            if not srv.oauth and (srv.oauth_client_id or srv.oauth_scopes):
                raise ValueError(f"mcp.servers.{sname}: OAuth client ID and scopes require oauth = true")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "enabled": bool(self.enabled),
            "loading_strategy": str(self.loading_strategy),
            "max_active_servers": int(self.max_active_servers),
            "max_active_tools": int(self.max_active_tools),
            "max_tool_schema_tokens": int(self.max_tool_schema_tokens),
            "discovery_cache_ttl": int(self.discovery_cache_ttl),
            "idle_timeout": int(self.idle_timeout),
            "discovery": self.discovery.to_dict(),
            "selection": self.selection.to_dict(),
        }
        if self.servers:
            out["servers"] = {name: s.to_dict() for name, s in self.servers.items()}
        return out


@dataclass
class MemorySqliteConfig:
    path: str = "~/.local/share/forgepath/memory.db"

    @classmethod
    def from_dict(cls, data: Any) -> MemorySqliteConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("memory.providers.sqlite must be a table")
        return cls(path=str(data.get("path", cls.path) or cls.path))

    def to_dict(self) -> dict[str, Any]:
        return {"path": str(self.path)}


@dataclass
class MemoryGBrainConfig:
    server: str = ""

    @classmethod
    def from_dict(cls, data: Any) -> MemoryGBrainConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("memory.providers.gbrain must be a table")
        return cls(server=str(data.get("server", "") or ""))

    def to_dict(self) -> dict[str, Any]:
        return {"server": str(self.server)} if self.server else {}


@dataclass
class MemoryMcpConfig:
    server: str = ""
    tool: str = ""

    @classmethod
    def from_dict(cls, data: Any) -> MemoryMcpConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("memory.providers.mcp must be a table")
        return cls(server=str(data.get("server", "") or ""), tool=str(data.get("tool", "") or ""))

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.server:
            out["server"] = str(self.server)
        if self.tool:
            out["tool"] = str(self.tool)
        return out


@dataclass
class MemoryProvidersConfig:
    sqlite: MemorySqliteConfig = field(default_factory=MemorySqliteConfig)
    gbrain: MemoryGBrainConfig = field(default_factory=MemoryGBrainConfig)
    mcp: MemoryMcpConfig = field(default_factory=MemoryMcpConfig)

    @classmethod
    def from_dict(cls, data: Any) -> MemoryProvidersConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("memory.providers must be a table")
        sqlite = MemorySqliteConfig.from_dict(data.get("sqlite"))
        gbrain = MemoryGBrainConfig.from_dict(data.get("gbrain"))
        mcp = MemoryMcpConfig.from_dict(data.get("mcp"))
        return cls(sqlite=sqlite, gbrain=gbrain, mcp=mcp)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"sqlite": self.sqlite.to_dict()}
        if self.gbrain != MemoryGBrainConfig():
            out["gbrain"] = self.gbrain.to_dict()
        if self.mcp != MemoryMcpConfig():
            out["mcp"] = self.mcp.to_dict()
        return out


@dataclass
class MemoryConfig:
    enabled: bool = False
    provider: str = "none"  # none | sqlite | gbrain | mcp
    max_context_tokens: int = 4096
    max_results: int = 10
    project_isolation: bool = True
    allow_cloud_context: bool = False
    allow_write: bool = False
    fail_open: bool = True
    providers: MemoryProvidersConfig = field(default_factory=MemoryProvidersConfig)

    @classmethod
    def from_dict(cls, data: Any) -> MemoryConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("memory must be a table")
        provider = str(data.get("provider", "none") or "none").strip().lower()
        if provider not in {"none", "sqlite", "gbrain", "mcp"}:
            raise ValueError("memory.provider must be 'none', 'sqlite', 'gbrain', or 'mcp'")
        return cls(
            enabled=bool(data.get("enabled", False)),
            provider=provider,
            max_context_tokens=max(0, int(data.get("max_context_tokens", 4096))),
            max_results=max(0, int(data.get("max_results", 10))),
            project_isolation=bool(data.get("project_isolation", True)),
            allow_cloud_context=bool(data.get("allow_cloud_context", False)),
            allow_write=bool(data.get("allow_write", False)),
            fail_open=bool(data.get("fail_open", True)),
            providers=MemoryProvidersConfig.from_dict(data.get("providers")),
        )

    def validate(self) -> None:
        if self.provider not in {"none", "sqlite", "gbrain", "mcp"}:
            raise ValueError("memory.provider must be 'none', 'sqlite', 'gbrain', or 'mcp'")
        for name, val in (("max_context_tokens", self.max_context_tokens), ("max_results", self.max_results)):
            if type(val) is not int or val < 0:
                raise ValueError(f"memory.{name} must be a non-negative integer")
        if self.provider == "sqlite":
            path = str(self.providers.sqlite.path or "").strip()
            if not path:
                raise ValueError("memory.providers.sqlite.path must be non-empty")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "enabled": bool(self.enabled),
            "provider": str(self.provider),
            "max_context_tokens": int(self.max_context_tokens),
            "max_results": int(self.max_results),
            "project_isolation": bool(self.project_isolation),
            "allow_cloud_context": bool(self.allow_cloud_context),
            "allow_write": bool(self.allow_write),
            "fail_open": bool(self.fail_open),
        }
        if self.providers != MemoryProvidersConfig():
            out["providers"] = self.providers.to_dict()
        return out


@dataclass
class NotesRecallConfig:
    enabled: bool = False
    show_panel: bool = True
    inject_into_planner: bool = True
    max_files: int = 3
    max_snippets: int = 3
    sources: list[str] = field(default_factory=lambda: ["AGENTS.md", "BACKLOG.md", "CHANGELOG.md", "docs", "README.md"])
    extra_paths: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=lambda: [".git", "node_modules", "__pycache__", "target", ".venv"])

    @classmethod
    def from_dict(cls, data: Any) -> NotesRecallConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("notes_recall must be a table")
        def _str_list(key: str, default: list[str]) -> list[str]:
            raw = data.get(key, default)
            if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
                raise ValueError(f"notes_recall.{key} must be a list of strings")
            out: list[str] = []
            for item in raw:
                val = str(item).strip()
                if val and val not in out:
                    out.append(val)
            return out
        return cls(
            enabled=bool(data.get("enabled", False)),
            show_panel=bool(data.get("show_panel", True)),
            inject_into_planner=bool(data.get("inject_into_planner", True)),
            max_files=max(0, int(data.get("max_files", 3))),
            max_snippets=max(0, int(data.get("max_snippets", 3))),
            sources=_str_list("sources", ["AGENTS.md", "BACKLOG.md", "CHANGELOG.md", "docs", "README.md"]),
            extra_paths=_str_list("extra_paths", []),
            exclude=_str_list("exclude", [".git", "node_modules", "__pycache__", "target", ".venv"]),
        )

    def validate(self) -> None:
        for name, val in (("max_files", self.max_files), ("max_snippets", self.max_snippets)):
            if type(val) is not int or val < 0:
                raise ValueError(f"notes_recall.{name} must be a non-negative integer")
        for name in ("sources", "extra_paths", "exclude"):
            val = getattr(self, name)
            if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
                raise ValueError(f"notes_recall.{name} must be a list of non-empty strings")

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "show_panel": bool(self.show_panel),
            "inject_into_planner": bool(self.inject_into_planner),
            "max_files": int(self.max_files),
            "max_snippets": int(self.max_snippets),
            "sources": list(self.sources),
            "extra_paths": list(self.extra_paths),
            "exclude": list(self.exclude),
        }


@dataclass
class ScaffoldConfig:
    profile: str = "python_modular"
    preview: bool = True
    create_missing_only: bool = True

    @classmethod
    def from_dict(cls, data: Any) -> ScaffoldConfig:
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ValueError("scaffold must be a table")
        profile = str(data.get("profile", "python_modular") or "python_modular").strip()
        allowed = {"python_minimal", "python_modular", "gtk4_rust", "forgepath_monorepo", "custom"}
        if profile not in allowed:
            raise ValueError("scaffold.profile must be one of: " + ", ".join(sorted(allowed)))
        return cls(
            profile=profile,
            preview=bool(data.get("preview", True)),
            create_missing_only=bool(data.get("create_missing_only", True)),
        )

    def validate(self) -> None:
        allowed = {"python_minimal", "python_modular", "gtk4_rust", "forgepath_monorepo", "custom"}
        if self.profile not in allowed:
            raise ValueError("scaffold.profile must be one of: " + ", ".join(sorted(allowed)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": str(self.profile),
            "preview": bool(self.preview),
            "create_missing_only": bool(self.create_missing_only),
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
    max_quota_attempts_per_account: int = 1
    max_planner_retries: int = DEFAULT_MAX_PLANNER_RETRIES
    coder_repo_map_chars: int = DEFAULT_CODER_REPO_MAP_CHARS
    coder_response_tokens: int | None = None
    planner_repo_map_chars: int = DEFAULT_PLANNER_REPO_MAP_CHARS
    planner_response_tokens: int | None = None
    max_context_files: int = DEFAULT_MAX_CONTEXT_FILES
    verify_default: bool = True
    max_retries: int = 3
    run_deadline_seconds: int = 0
    stream_responses: bool = False
    max_diff_attempts_per_provider: int = 3
    tool_loop_default: bool = False
    prompt_guard_model_path: str = ""
    prompt_guard_threshold: float = 0.5
    prompt_guard_web_mode: str = "warn"
    audit_log_path: str = ""
    hot_reload: bool = False
    model_policy: str = "dynamic-first"  # dynamic-first | static-only | off
    auto_sync_models: str = "suggest"  # off | suggest | apply
    state_db_path: str = ""
    model_help_db: str = ""
    model_help_routing: bool = False
    load_dotenv: bool = True
    dotenv_path: str = ""
    config_path: str = ""
    run_shell_enabled: bool = False
    run_shell_mode: str = "allowlist"
    run_shell_allowlist: list[list[str]] = field(default_factory=list)
    run_shell_denylist: list[list[str]] = field(default_factory=list)
    run_shell_env_allowlist: list[str] = field(default_factory=lambda: ["PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "USER", "TMPDIR", "VIRTUAL_ENV", "PYTHONPATH", "COLORTERM"])
    run_shell_timeout_max: int = 300
    run_shell_runner: str = "local"  # local | oci | bwrap | firejail | runsc
    run_shell_sandbox_profile: str = "off"  # off | ci | always
    run_shell_sandbox_runner: str = "bwrap"  # bwrap | oci | firejail | runsc
    git_write_enabled: bool = False
    git_write_require_confirm: bool = True
    git_write_protected_branches: list[str] = field(default_factory=lambda: ["main", "master"])
    git_write_require_clean_checkout: bool = True
    oci_executable: str = "docker"
    oci_image: str = "python:3.12-slim"
    oci_network: str = "none"
    oci_read_only_root: bool = True
    oci_extra_args: list[str] = field(default_factory=list)
    oci_memory: str = ""
    oci_cpus: str = ""
    oci_pids_limit: int | None = None
    firejail_executable: str = "firejail"
    firejail_profile: str = ""
    bwrap_executable: str = "bwrap"
    bwrap_network: str = "none"
    bwrap_read_only_root: bool = True
    bwrap_extra_args: list[str] = field(default_factory=list)
    optional_tools_jedi: str = "auto"  # auto | enabled | disabled
    optional_tools_pyright: str = "auto"  # auto | enabled | disabled
    optional_tools_libcst: str = "auto"  # auto | enabled | disabled
    lan_allowlist: tuple[str, ...] = ()
    rate_limits: RateLimitConfig = field(default_factory=RateLimitConfig)
    api_budgets: ApiBudgetConfig = field(default_factory=ApiBudgetConfig)
    model_quality: ModelQualityConfig = field(default_factory=ModelQualityConfig)
    mcp: McpConfig = field(default_factory=McpConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    notes_recall: NotesRecallConfig = field(default_factory=NotesRecallConfig)
    scaffold: ScaffoldConfig = field(default_factory=ScaffoldConfig)
    skills: SkillsConfig = field(default_factory=SkillsConfig)
    router_templates: dict[str, Any] = field(default_factory=dict)
    provider_error_policies: dict[str, ProviderErrorPolicy] = field(default_factory=dict)
    template_limits: dict[str, ProviderLimitConfig] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path, *, read_dotenv: bool = True) -> AgentConfig:
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"Configuration file not found: {p}")
        with p.open("rb") as f:
            data = tomllib.load(f)
        if p.name == "pyproject.toml":
            tool = data.get("tool")
            fp = tool.get("forgepath") if isinstance(tool, dict) else None
            if not isinstance(fp, dict):
                raise ValueError(f"No [tool.forgepath] section found in {p}")
            data = fp
        cfg = cls.from_dict(data, config_dir=p.resolve().parent)
        cfg.config_path = str(p.resolve())
        if read_dotenv:
            try:
                load_dotenv_for_config(cfg)
            except Exception:
                pass
        return cfg

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, config_dir: Path | None = None) -> AgentConfig:
        providers_raw = data.get("providers", {}) or {}
        providers: dict[str, ProviderConfig] = {}
        templates_raw = data.get("router_templates")
        router_templates = templates_raw if isinstance(templates_raw, dict) else {}
        error_policies: dict[str, ProviderErrorPolicy] = {}
        for name, cfg in providers_raw.items():
            if not isinstance(cfg, dict):
                raise ValueError(f"Provider '{name}' is invalid")
            base_url = cfg.get("base_url")
            model = cfg.get("model")
            if not base_url or not model:
                raise ValueError(f"Provider '{name}' requires base_url and model")
            extra_body_raw = cfg.get("extra_body", {}) or {}
            if not isinstance(extra_body_raw, dict):
                raise ValueError(f"Provider '{name}' extra_body must be a table/dict")
            forbidden_extra = {"model", "messages", "stream"} & set(extra_body_raw.keys())
            if forbidden_extra:
                raise ValueError(
                    f"Provider '{name}' extra_body cannot override reserved keys: {', '.join(sorted(forbidden_extra))}"
                )
            num_ctx = cfg.get("num_ctx")
            default_max_ctx = num_ctx if type(num_ctx) is int else 8192
            error_policy = cfg.get("error_policy", "")
            if not isinstance(error_policy, str):
                raise ValueError(f"providers.{name}.error_policy must be a router template name")
            if error_policy:
                error_policies[name] = ProviderErrorPolicy.load(
                    error_policy, router_templates.get(error_policy), name, config_dir or Path.cwd(),
                )
            models_raw = cfg.get("models", []) or []
            if isinstance(models_raw, str):
                models_raw = [models_raw]
            if not isinstance(models_raw, list) or not all(isinstance(m, str) for m in models_raw):
                raise ValueError(f"Provider '{name}' models must be a list of strings")
            context_windows = _parse_context_windows("model_context_windows", cfg=cfg, name=name)
            gtk4_context_windows = _parse_context_windows("gtk4_model_context_windows", cfg=cfg, name=name)
            model_response_tokens = _parse_model_response_tokens(cfg.get("model_response_tokens", {}), f"Provider '{name}'")
            api_key_optional = cfg.get("api_key_optional", False)
            if not isinstance(api_key_optional, bool):
                raise ValueError(f"providers.{name}.api_key_optional must be a boolean")
            providers[name] = ProviderConfig(
                name=name,
                base_url=str(base_url),
                model=str(model),
                api_key_env=str(cfg.get("api_key_env", "") or ""),
                api_key_optional=api_key_optional,
                timeout=int(cfg.get("timeout", 120)),
                max_ctx=max(1, int(cfg.get("max_ctx", default_max_ctx))),
                supports_tools=bool(cfg.get("supports_tools", False)),
                supports_json_mode=(bool(cfg["supports_json_mode"]) if "supports_json_mode" in cfg else None),
                tier=str(cfg.get("tier", "paid") or "paid"),
                cost_in=max(0.0, float(cfg.get("cost_in", 0.0))),
                cost_out=max(0.0, float(cfg.get("cost_out", 0.0))),
                models_response_max_bytes=cfg.get("models_response_max_bytes", MAX_RESPONSE_BYTES),
                extra_body=dict(extra_body_raw),
                num_ctx=num_ctx,
                error_policy=error_policy,
                model_switching=bool(cfg.get("model_switching", False)),
                model_switching_static=bool(cfg.get("model_switching_static", False)),
                models=[str(m) for m in models_raw],
                model_context_windows=context_windows,
                gtk4_model_context_windows=gtk4_context_windows,
                model_response_tokens=model_response_tokens,
                quota=_parse_provider_quota(cfg.get("quota")),
                api_version=str(cfg.get("api_version", "") or ""),
                deployment_id=str(cfg.get("deployment_id", "") or ""),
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
            security_triage = rcfg.get("triage") if role == "security" else None
            if role == "security" and "triage" in rcfg and not isinstance(security_triage, bool):
                raise ValueError("roles.security.triage must be a boolean")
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
            required_checks = []
            if "required_checks" in rcfg:
                required_checks = rcfg["required_checks"]
                if (
                    role != "tester"
                    or not isinstance(required_checks, list)
                    or not required_checks
                    or any(not isinstance(check, str) or check not in TESTER_CHECK_TOOLS for check in required_checks)
                    or len(set(required_checks)) != len(required_checks)
                ):
                    supported_checks = ", ".join(TESTER_CHECK_TOOLS)
                    raise ValueError(
                        f"roles.tester.required_checks must be a non-empty list of unique check names ({supported_checks})"
                    )
            ruff_fix_imports = rcfg.get("ruff_fix_imports", False)
            if "ruff_fix_imports" in rcfg and (role != "tester" or type(ruff_fix_imports) is not bool):
                raise ValueError("roles.tester.ruff_fix_imports must be a boolean")
            ruff_format_edits = rcfg.get("ruff_format_edits", False)
            if "ruff_format_edits" in rcfg and (role != "tester" or type(ruff_format_edits) is not bool):
                raise ValueError("roles.tester.ruff_format_edits must be a boolean")
            bandit_min_severity = rcfg.get("bandit_min_severity", DEFAULT_BANDIT_MIN_SEVERITY)
            if "bandit_min_severity" in rcfg and (
                role != "tester" or bandit_min_severity not in BANDIT_SEVERITIES
            ):
                raise ValueError("roles.tester.bandit_min_severity must be 'low', 'medium', or 'high'")
            response_tokens = rcfg.get("response_tokens")
            if response_tokens is not None and (type(response_tokens) is not int or response_tokens < 1):
                raise ValueError(f"roles.{role}.response_tokens must be a positive integer")
            role_settings[role] = RoleConfig(
                name=str(role),
                chain=chain_list,
                enabled=bool(rcfg.get("enabled", role != "security")),
                retry_on_changes=bool(rcfg.get("retry_on_changes", True)),
                model=str(rcfg.get("model", "") or ""),
                provider=str(rcfg.get("provider", "") or ""),
                prefer_tags=[str(x) for x in prefer_tags],
                temperature=temp,
                required_checks=list(required_checks),
                bandit_min_severity=bandit_min_severity,
                ruff_fix_imports=ruff_fix_imports,
                ruff_format_edits=ruff_format_edits,
                security_triage=security_triage,
                response_tokens=response_tokens,
            )

        agent_raw = data.get("agent", {}) or {}
        cooldown_seconds = int(agent_raw.get("cooldown_seconds", 900))
        max_cooldown_seconds = int(agent_raw.get("max_cooldown_seconds", max(cooldown_seconds * 8, 3600)))
        max_llm_calls_per_run = int(agent_raw.get("max_llm_calls_per_run", 40))
        max_quota_attempts_per_account = max(1, int(agent_raw.get("max_quota_attempts_per_account", 1)))
        max_planner_retries = agent_raw.get("max_planner_retries", DEFAULT_MAX_PLANNER_RETRIES)
        max_retries = max(1, int(agent_raw.get("max_retries", 3)))
        run_deadline_seconds = max(0, int(agent_raw.get("run_deadline_seconds", 0)))
        stream_responses = bool(agent_raw.get("stream_responses", False))
        max_diff_attempts_per_provider = max(1, int(agent_raw.get("max_diff_attempts_per_provider", 3)))
        tool_loop_default = bool(agent_raw.get("tool_loop", False))
        audit_log_path = str(agent_raw.get("audit_log", "") or agent_raw.get("audit_log_path", "") or "")
        state_key_present = "state_db" in agent_raw or "state_db_path" in agent_raw
        raw_state_db = agent_raw.get("state_db", agent_raw.get("state_db_path"))
        if not state_key_present:
            # Default on: routing/quality/quota state needs persistent SQLite.
            state_db_path = str(get_default_state_db_path())
        elif isinstance(raw_state_db, bool):
            state_db_path = str(get_default_state_db_path()) if raw_state_db else ""
        else:
            state_db_path = str(raw_state_db or "").strip()
            if state_db_path.lower() in {"1", "true", "auto", "default"}:
                state_db_path = str(get_default_state_db_path())
            elif state_db_path.lower() in {"0", "false", "off", "no", "none", "disabled"}:
                state_db_path = ""
        raw_model_help_db = agent_raw.get("model_help_db", "")
        if raw_model_help_db is None:
            raw_model_help_db = ""
        if not isinstance(raw_model_help_db, str):
            raise ValueError("agent.model_help_db must be a string")
        model_help_db = raw_model_help_db.strip()
        model_help_routing = bool(agent_raw.get("model_help_routing", False))
        hot_reload = bool(agent_raw.get("hot_reload", False))
        model_policy = str(agent_raw.get("model_policy", "dynamic-first") or "dynamic-first").strip().lower()
        if model_policy not in {"dynamic-first", "static-only", "off"}:
            raise ValueError("agent.model_policy must be 'dynamic-first', 'static-only', or 'off'")
        auto_sync_default = "off" if model_policy == "off" else "suggest"
        auto_sync_models = str(agent_raw.get("auto_sync_models", auto_sync_default) or auto_sync_default).strip().lower()
        if auto_sync_models not in {"off", "suggest", "apply"}:
            raise ValueError("agent.auto_sync_models must be 'off', 'suggest', or 'apply'")
        load_dotenv = bool(agent_raw.get("load_dotenv", True))
        raw_dotenv_path = agent_raw.get("dotenv_path", "")
        if raw_dotenv_path is None:
            raw_dotenv_path = ""
        if not isinstance(raw_dotenv_path, str):
            raise ValueError("agent.dotenv_path must be a string")
        dotenv_path = raw_dotenv_path.strip()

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
            node_role = ncfg.get("role", "")
            if node_role not in ("", "planner", "coder", "reviewer", "tester", "security"):
                raise ValueError(f"Node '{name}' has an invalid role")
            api_key_optional = ncfg.get("api_key_optional", False)
            if not isinstance(api_key_optional, bool):
                raise ValueError(f"Node '{name}' api_key_optional must be a boolean")
            nodes[name] = NodeConfig(
                name=str(name),
                role=node_role,
                fallback=bool(ncfg.get("fallback", False)),
                endpoint=str(endpoint),
                provider_type=str(ncfg.get("provider_type") or "openai_compat"),
                models=[str(m) for m in models],
                model_switching_static=bool(ncfg.get("model_switching_static", False)),
                api_key_env=str(ncfg.get("api_key_env", "") or ""),
                api_key_optional=api_key_optional,
                max_concurrent=max(1, int(ncfg.get("max_concurrent", 4))),
                rpm_limit=(int(ncfg.get("rpm_limit")) if ncfg.get("rpm_limit") is not None else None),
                priority=int(ncfg.get("priority", 0)),
                tags=[str(t) for t in tags],
                timeout=int(ncfg.get("timeout", 120)),
                max_ctx=max(1, int(ncfg.get("max_ctx", 8192))),
                supports_tools=bool(ncfg.get("supports_tools", False)),
                supports_json_mode=(bool(ncfg["supports_json_mode"]) if "supports_json_mode" in ncfg else None),
                tier=str(ncfg.get("tier", "paid") or "paid"),
                cost_in=max(0.0, float(ncfg.get("cost_in", 0.0))),
                cost_out=max(0.0, float(ncfg.get("cost_out", 0.0))),
                gtk4_model_context_windows=_parse_context_windows("gtk4_model_context_windows", cfg=ncfg, name=name),
                model_response_tokens=_parse_model_response_tokens(ncfg.get("model_response_tokens", {}), f"Node '{name}'"),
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
        opt_raw = tools_raw.get("optional", {}) or {} if isinstance(tools_raw, dict) else {}
        if not isinstance(opt_raw, dict):
            opt_raw = {}

        def _opt_mode(key: str) -> str:
            val = str(opt_raw.get(key, "auto") or "auto").strip().lower()
            if val not in {"auto", "enabled", "disabled"}:
                raise ValueError(f"tools.optional.{key} must be 'auto', 'enabled', or 'disabled'")
            return val

        optional_tools_jedi = _opt_mode("jedi")
        optional_tools_pyright = _opt_mode("pyright")
        optional_tools_libcst = _opt_mode("libcst")
        run_shell_enabled = bool(exec_raw.get("enabled", False))
        # Backward-compat alias (explicit opt-in only)
        if not run_shell_enabled:
            run_shell_raw = tools_raw.get("run_shell", {}) or {} if isinstance(tools_raw, dict) else {}
            if isinstance(run_shell_raw, dict):
                run_shell_enabled = bool(run_shell_raw.get("enabled", False))

        run_shell_mode = str(exec_raw.get("mode", "allowlist") or "allowlist").strip().lower()
        if run_shell_mode != "allowlist":
            raise ValueError("tools.exec.mode must be 'allowlist'; migrate shell commands to explicit argv entries")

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

        raw_deny = exec_raw.get("denylist") or exec_raw.get("deny_commands") or []
        run_shell_denylist: list[list[str]] = []
        if isinstance(raw_deny, list):
            for item in raw_deny:
                if isinstance(item, list) and all(isinstance(x, str) for x in item) and item:
                    run_shell_denylist.append([str(x) for x in item])
                elif isinstance(item, str) and item.strip():
                    run_shell_denylist.append(item.strip().split())
                else:
                    raise ValueError("tools.exec denylist commands must be argv lists of strings")
        else:
            raise ValueError("tools.exec.denylist must be a list of argv command entries")

        raw_env_allow = exec_raw.get("env_allowlist")
        if raw_env_allow is None:
            run_shell_env_allowlist = ["PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "USER", "TMPDIR", "VIRTUAL_ENV", "PYTHONPATH", "COLORTERM"]
        elif isinstance(raw_env_allow, list) and all(isinstance(x, str) for x in raw_env_allow):
            run_shell_env_allowlist = [str(x) for x in raw_env_allow]
        else:
            raise ValueError("tools.exec.env_allowlist must be a list of strings")

        run_shell_timeout_max = max(1, int(exec_raw.get("timeout_max", 300)))

        run_shell_runner = str(exec_raw.get("runner", "local") or "local").strip().lower()
        if run_shell_runner not in {"local", "oci", "bwrap", "firejail", "runsc"}:
            raise ValueError("tools.exec.runner must be 'local', 'oci', 'bwrap', 'firejail', or 'runsc'")
        run_shell_sandbox_profile = str(exec_raw.get("sandbox_profile", "off") or "off").strip().lower()
        if run_shell_sandbox_profile not in {"off", "ci", "always"}:
            raise ValueError("tools.exec.sandbox_profile must be 'off', 'ci', or 'always'")
        run_shell_sandbox_runner = str(exec_raw.get("sandbox_runner", "bwrap") or "bwrap").strip().lower()
        if run_shell_sandbox_runner not in {"bwrap", "oci", "firejail", "runsc"}:
            raise ValueError("tools.exec.sandbox_runner must be 'bwrap', 'oci', 'firejail', or 'runsc'")
        git_write_raw = tools_raw.get("git_write", {}) or {} if isinstance(tools_raw, dict) else {}
        git_raw = tools_raw.get("git", {}) or {} if isinstance(tools_raw, dict) else {}
        if not isinstance(git_write_raw, dict):
            git_write_raw = {}
        if not isinstance(git_raw, dict):
            git_raw = {}
        # allow [tools.git].allow_mutations as alias
        git_write_enabled = bool(git_write_raw.get("enabled", git_raw.get("allow_mutations", False)))
        git_write_require_confirm = bool(git_write_raw.get("require_confirm", git_raw.get("require_confirm", True)))
        pb = git_write_raw.get("protected_branches", git_raw.get("protected_branches", ["main", "master"]))
        if isinstance(pb, list) and all(isinstance(x, str) for x in pb):
            git_write_protected_branches = [str(x) for x in pb]
        else:
            raise ValueError("tools.git_write.protected_branches must be a list of strings")
        git_write_require_clean_checkout = bool(git_write_raw.get("require_clean_checkout", git_raw.get("require_clean_checkout", True)))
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

        bwrap_executable = str(exec_raw.get("bwrap_executable", "bwrap") or "bwrap").strip()
        bwrap_network = str(exec_raw.get("bwrap_network", "none") or "none").strip().lower()
        if bwrap_network not in {"none", "host"}:
            raise ValueError("tools.exec.bwrap_network must be 'none' or 'host'")
        bwrap_read_only_root = bool(exec_raw.get("bwrap_read_only_root", True))
        raw_bwrap_extra = exec_raw.get("bwrap_extra_args", []) or []
        if isinstance(raw_bwrap_extra, list) and all(isinstance(x, str) for x in raw_bwrap_extra):
            bwrap_extra_args = [str(x) for x in raw_bwrap_extra]
        else:
            raise ValueError("tools.exec.bwrap_extra_args must be a list of strings")

        mcp = McpConfig.from_dict(data.get("mcp"))
        memory = MemoryConfig.from_dict(data.get("memory"))
        notes_recall = NotesRecallConfig.from_dict(data.get("notes_recall"))
        scaffold = ScaffoldConfig.from_dict(data.get("scaffold"))

        guard = data.get("prompt_guard", {})
        if not isinstance(guard, dict):
            raise ValueError("prompt_guard must be a table")
        model_path = guard.get("model_path", "")
        if not isinstance(model_path, str):
            raise ValueError("prompt_guard.model_path must be a string")
        model_path = model_path.strip()
        if model_path:
            path = Path(model_path).expanduser()
            model_path = str((config_dir / path) if config_dir is not None else path)
        threshold = guard.get("threshold", 0.5)
        if type(threshold) not in (int, float) or not 0 <= threshold <= 1:
            raise ValueError("prompt_guard.threshold must be between 0 and 1")

        web_mode = guard.get("web_mode", "warn")
        if web_mode not in ("warn", "filter"):
            raise ValueError("prompt_guard.web_mode must be 'warn' or 'filter'")

        cfg = cls(
            providers=providers,
            role_chains=role_chains,
            role_settings=role_settings,
            nodes=nodes,
            pool=pool_cfg,
            cooldown_seconds=cooldown_seconds,
            max_cooldown_seconds=max_cooldown_seconds,
            max_llm_calls_per_run=max_llm_calls_per_run,
            max_quota_attempts_per_account=max_quota_attempts_per_account,
            max_planner_retries=max_planner_retries,
            coder_repo_map_chars=agent_raw.get("coder_repo_map_chars", DEFAULT_CODER_REPO_MAP_CHARS),
            coder_response_tokens=agent_raw.get("coder_response_tokens"),
            planner_repo_map_chars=agent_raw.get("planner_repo_map_chars", DEFAULT_PLANNER_REPO_MAP_CHARS),
            planner_response_tokens=agent_raw.get("planner_response_tokens"),
            max_context_files=agent_raw.get("max_context_files", DEFAULT_MAX_CONTEXT_FILES),
            verify_default=bool(agent_raw.get("verify_default", True)),
            max_retries=max_retries,
            run_deadline_seconds=run_deadline_seconds,
            stream_responses=stream_responses,
            max_diff_attempts_per_provider=max_diff_attempts_per_provider,
            tool_loop_default=tool_loop_default,
            prompt_guard_model_path=model_path,
            prompt_guard_threshold=float(threshold),
            prompt_guard_web_mode=web_mode,
            audit_log_path=audit_log_path,
            hot_reload=hot_reload,
            model_policy=model_policy,
            auto_sync_models=auto_sync_models,
            state_db_path=state_db_path,
            model_help_db=model_help_db,
            model_help_routing=model_help_routing,
            load_dotenv=load_dotenv,
            dotenv_path=dotenv_path,
            lan_allowlist=_parse_lan_allowlist(agent_raw.get("lan_allowlist", [])),
            rate_limits=RateLimitConfig.from_dict(agent_raw.get("rate_limits", {})),
            api_budgets=ApiBudgetConfig.from_dict(data.get("api_budgets", {})),
            model_quality=ModelQualityConfig.from_dict(agent_raw.get("model_quality", {})),
            mcp=mcp,
            memory=memory,
            notes_recall=notes_recall,
            scaffold=scaffold,
            skills=SkillsConfig.from_dict(data.get("skills")),
            router_templates=router_templates,
            provider_error_policies=error_policies,
            template_limits=template_limit_overrides(
                router_templates, {name: provider.tier for name, provider in providers.items()},
            ),
            run_shell_enabled=run_shell_enabled,
            run_shell_mode=run_shell_mode,
            run_shell_allowlist=run_shell_allowlist,
            run_shell_denylist=run_shell_denylist,
            run_shell_env_allowlist=run_shell_env_allowlist,
            run_shell_timeout_max=run_shell_timeout_max,
            run_shell_runner=run_shell_runner,
            run_shell_sandbox_profile=run_shell_sandbox_profile,
            run_shell_sandbox_runner=run_shell_sandbox_runner,
            git_write_enabled=git_write_enabled,
            git_write_require_confirm=git_write_require_confirm,
            git_write_protected_branches=git_write_protected_branches,
            git_write_require_clean_checkout=git_write_require_clean_checkout,
            oci_executable=oci_executable,
            oci_image=oci_image,
            oci_network=oci_network,
            oci_read_only_root=oci_read_only_root,
            oci_extra_args=oci_extra_args,
            oci_memory=oci_memory,
            oci_cpus=oci_cpus,
            oci_pids_limit=oci_pids_limit,
            firejail_executable=str(exec_raw.get("firejail_executable", "firejail") or "firejail").strip(),
            firejail_profile=str(exec_raw.get("firejail_profile", "") or "").strip(),
            bwrap_executable=bwrap_executable,
            bwrap_network=bwrap_network,
            bwrap_read_only_root=bwrap_read_only_root,
            bwrap_extra_args=bwrap_extra_args,
            optional_tools_jedi=optional_tools_jedi,
            optional_tools_pyright=optional_tools_pyright,
            optional_tools_libcst=optional_tools_libcst,
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        _parse_lan_allowlist(self.lan_allowlist)
        if not self.providers:
            raise ValueError("Configuration must define at least one provider")
        for name, provider in self.providers.items():
            num_ctx = provider.num_ctx
            if num_ctx is not None:
                if type(num_ctx) is not int or num_ctx < 1:
                    raise ValueError(f"providers.{name}.num_ctx must be a positive integer")
                if not is_ollama_endpoint(name, provider.base_url):
                    raise ValueError(f"providers.{name}.num_ctx requires an Ollama endpoint")
            limit = provider.models_response_max_bytes
            if type(limit) is not int or not 1 <= limit <= _MAX_MODELS_RESPONSE_BYTES:
                raise ValueError(
                    f"providers.{name}.models_response_max_bytes must be an integer "
                    f"between 1 and {_MAX_MODELS_RESPONSE_BYTES}"
                )
            extra_body = getattr(provider, "extra_body", {}) or {}
            if not isinstance(extra_body, dict):
                raise ValueError(f"providers.{name}.extra_body must be a table/dict")
            forbidden_extra = {"model", "messages", "stream"} & set(extra_body.keys())
            if forbidden_extra:
                raise ValueError(
                    f"providers.{name}.extra_body cannot override reserved keys: {', '.join(sorted(forbidden_extra))}"
                )
        # Ensure role_settings/chains are consistent
        for role, chain in self.role_chains.items():
            rs = self.role_settings.get(role)
            local_tester = role == "tester" and rs is not None and bool(rs.required_checks)
            local_security = role == "security" and rs is not None and not rs.uses_security_model
            has_pool_node = any(not node.role or node.role == role for node in self.nodes.values())
            if not (local_tester or local_security or has_pool_node) and (not chain or (rs is not None and not rs.chain)):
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
        if type(self.max_quota_attempts_per_account) is not int or self.max_quota_attempts_per_account < 1:
            raise ValueError("agent.max_quota_attempts_per_account must be >= 1")
        if type(self.max_planner_retries) is not int or self.max_planner_retries < 0:
            raise ValueError("agent.max_planner_retries must be a non-negative integer")
        if type(self.coder_repo_map_chars) is not int or self.coder_repo_map_chars < 0:
            raise ValueError("agent.coder_repo_map_chars must be a non-negative integer")
        if self.coder_response_tokens is not None and (type(self.coder_response_tokens) is not int or self.coder_response_tokens < 1):
            raise ValueError("agent.coder_response_tokens must be a positive integer")
        if type(self.planner_repo_map_chars) is not int or self.planner_repo_map_chars < 0:
            raise ValueError("agent.planner_repo_map_chars must be a non-negative integer")
        if self.planner_response_tokens is not None and (type(self.planner_response_tokens) is not int or self.planner_response_tokens < 1):
            raise ValueError("agent.planner_response_tokens must be a positive integer")
        if type(self.max_context_files) is not int or self.max_context_files < 1:
            raise ValueError("agent.max_context_files must be a positive integer")
        if not isinstance(self.verify_default, bool):
            raise ValueError("agent.verify_default must be a boolean")
        if not isinstance(self.max_retries, int) or self.max_retries < 1:
            raise ValueError("agent.max_retries must be >= 1")
        if not isinstance(self.run_deadline_seconds, int) or self.run_deadline_seconds < 0:
            raise ValueError("agent.run_deadline_seconds must be >= 0")
        if not isinstance(self.stream_responses, bool):
            raise ValueError("agent.stream_responses must be a boolean")
        if self.max_diff_attempts_per_provider < 1:
            raise ValueError("agent.max_diff_attempts_per_provider must be >= 1")
        if not isinstance(self.load_dotenv, bool):
            raise ValueError("agent.load_dotenv must be a boolean")
        if not isinstance(self.dotenv_path, str):
            raise ValueError("agent.dotenv_path must be a string")
        if self.dotenv_path and not is_safe_dotenv_path(self.dotenv_path):
            raise ValueError("agent.dotenv_path must be a user-specific path outside git repositories")
        self.mcp.validate()
        self.memory.validate()
        self.notes_recall.validate()
        self.scaffold.validate()
        self.skills.validate()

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
            "max_quota_attempts_per_account": self.max_quota_attempts_per_account,
            "max_planner_retries": self.max_planner_retries,
            "coder_repo_map_chars": self.coder_repo_map_chars,
            "planner_repo_map_chars": self.planner_repo_map_chars,
            "max_context_files": self.max_context_files,
            "verify_default": bool(self.verify_default),
            "max_retries": self.max_retries,
            "run_deadline_seconds": self.run_deadline_seconds,
            "stream_responses": bool(self.stream_responses),
            "max_diff_attempts_per_provider": self.max_diff_attempts_per_provider,
            "tool_loop": self.tool_loop_default,
            "hot_reload": self.hot_reload,
            "model_policy": self.model_policy,
            "auto_sync_models": self.auto_sync_models,
            "load_dotenv": bool(self.load_dotenv),
        }
        for role, reserve in (("planner", self.planner_response_tokens), ("coder", self.coder_response_tokens)):
            if reserve is not None:
                agent[f"{role}_response_tokens"] = reserve
        if self.dotenv_path:
            agent["dotenv_path"] = self.dotenv_path
        if self.lan_allowlist:
            agent["lan_allowlist"] = list(self.lan_allowlist)
        if self.audit_log_path:
            agent["audit_log"] = self.audit_log_path
        # Always emit: empty path means explicitly disabled; missing key means default-on in from_dict().
        agent["state_db"] = self.state_db_path if self.state_db_path else False
        if self.model_help_db:
            agent["model_help_db"] = self.model_help_db
        if self.model_help_routing:
            agent["model_help_routing"] = True
        if self.rate_limits != RateLimitConfig():
            agent["rate_limits"] = asdict(self.rate_limits)
        if self.model_quality != ModelQualityConfig():
            agent["model_quality"] = asdict(self.model_quality)
        out: dict[str, Any] = {"providers": providers, "roles": roles, "agent": agent}
        if self.router_templates:
            out["router_templates"] = self.router_templates
        exec_out: dict[str, Any] = {
            "enabled": bool(self.run_shell_enabled),
            "mode": str(self.run_shell_mode),
            "timeout_max": int(self.run_shell_timeout_max),
            "env_allowlist": list(self.run_shell_env_allowlist),
            "denylist": [list(x) for x in (self.run_shell_denylist or [])],
            "runner": str(self.run_shell_runner),
            "sandbox_profile": str(self.run_shell_sandbox_profile),
            "sandbox_runner": str(self.run_shell_sandbox_runner),
            "oci_executable": str(self.oci_executable),
            "oci_image": str(self.oci_image),
            "oci_network": str(self.oci_network),
            "oci_read_only_root": bool(self.oci_read_only_root),
            "oci_extra_args": list(self.oci_extra_args),
            "oci_memory": str(self.oci_memory),
            "oci_cpus": str(self.oci_cpus),
            "firejail_executable": self.firejail_executable,
            "firejail_profile": self.firejail_profile,
            "bwrap_executable": str(self.bwrap_executable),
            "bwrap_network": str(self.bwrap_network),
            "bwrap_read_only_root": bool(self.bwrap_read_only_root),
            "bwrap_extra_args": list(self.bwrap_extra_args),
        }
        if self.oci_pids_limit is not None:
            exec_out["oci_pids_limit"] = int(self.oci_pids_limit)
        if self.run_shell_allowlist:
            exec_out["commands"] = [list(x) for x in self.run_shell_allowlist]
        git_write_out: dict[str, Any] = {
            "enabled": bool(self.git_write_enabled),
            "require_confirm": bool(self.git_write_require_confirm),
            "protected_branches": list(self.git_write_protected_branches),
            "require_clean_checkout": bool(self.git_write_require_clean_checkout),
        }
        opt_out: dict[str, Any] = {
            "jedi": str(self.optional_tools_jedi),
            "pyright": str(self.optional_tools_pyright),
            "libcst": str(self.optional_tools_libcst),
        }
        out["tools"] = {"exec": exec_out, "optional": opt_out, "git_write": git_write_out}
        if budgets := self.api_budgets.to_dict():
            out["api_budgets"] = budgets
        if self.nodes:
            out["nodes"] = {name: n.to_dict() for name, n in self.nodes.items()}
            out["pool"] = self.pool.to_dict()
        elif self.pool != PoolConfigData():
            out["pool"] = self.pool.to_dict()
        if self.mcp != McpConfig():
            out["mcp"] = self.mcp.to_dict()
        if self.memory != MemoryConfig():
            out["memory"] = self.memory.to_dict()
        if self.notes_recall != NotesRecallConfig():
            out["notes_recall"] = self.notes_recall.to_dict()
        if self.scaffold != ScaffoldConfig():
            out["scaffold"] = self.scaffold.to_dict()
        if (
            self.prompt_guard_model_path
            or self.prompt_guard_threshold != 0.5
            or self.prompt_guard_web_mode != "warn"
        ):
            out["prompt_guard"] = {
                "model_path": self.prompt_guard_model_path,
                "threshold": self.prompt_guard_threshold,
                "web_mode": self.prompt_guard_web_mode,
            }
        if self.skills != SkillsConfig():
            out["skills"] = asdict(self.skills)
        return out


@dataclass(frozen=True)
class ResolvedConfigPath:
    path: Path
    source: str  # explicit | local | global | default-missing


def _pyproject_has_forgepath(path: Path) -> bool:
    try:
        if not path.is_file():
            return False
        with path.open("rb") as f:
            data = tomllib.load(f)
        tool = data.get("tool")
        return isinstance(tool, dict) and isinstance(tool.get("forgepath"), dict)
    except Exception:
        return False


def resolve_config_path(
    config_arg: str | None,
    repo_path: str | Path | None = None,
    cwd: str | Path | None = None,
) -> ResolvedConfigPath:
    """Resolve config path with replace-priority: explicit > local > global.

    Local candidates (when not explicit):
    - ./config.toml (cwd)
    - ./pyproject.toml with [tool.forgepath]
    - <repo>/config.toml
    - <repo>/pyproject.toml with [tool.forgepath]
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

    cwd_pyproject = cwd_path / "pyproject.toml"
    if _pyproject_has_forgepath(cwd_pyproject):
        return ResolvedConfigPath(path=cwd_pyproject.resolve(), source="local")

    if repo_path is not None:
        repo_config = Path(repo_path) / CONFIG_FILENAME
        if repo_config.is_file():
            return ResolvedConfigPath(path=repo_config.resolve(), source="local")
        repo_pyproject = Path(repo_path) / "pyproject.toml"
        if _pyproject_has_forgepath(repo_pyproject):
            return ResolvedConfigPath(path=repo_pyproject.resolve(), source="local")

    global_config = get_global_config_path()
    if global_config.is_file():
        return ResolvedConfigPath(path=global_config.resolve(), source="global")

    return ResolvedConfigPath(path=cwd_config.resolve(), source="default-missing")
