import tomllib
from pathlib import Path

import pytest

from forgepath.core.config import (
    AgentConfig,
    _dump_simple_toml,
    default_config_dict,
    write_config_file,
)


def write_config(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    return path


@pytest.mark.parametrize("role", ["planner", "coder"])
def test_repo_map_limit_config_roundtrip(role):
    key = f"{role}_repo_map_chars"
    data = default_config_dict()
    data["agent"][key] = 0
    assert AgentConfig.from_dict(data).to_dict()["agent"][key] == 0
    data["agent"][key] = -1
    with pytest.raises(ValueError, match=key):
        AgentConfig.from_dict(data)


@pytest.mark.parametrize("value", [-1, 1.5, True, "2"])
def test_invalid_planner_retry_limit(value):
    data = default_config_dict()
    data["agent"]["max_planner_retries"] = value
    with pytest.raises(ValueError, match="agent.max_planner_retries"):
        AgentConfig.from_dict(data)


def test_planner_retry_limit_roundtrip(tmp_path):
    data = default_config_dict()
    data["agent"]["max_planner_retries"] = 0
    cfg = AgentConfig.from_dict(data)
    path = write_config_file(tmp_path / "config.toml", cfg.to_dict())
    assert AgentConfig.load(path).max_planner_retries == 0


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "1048576", 16 * 1024 * 1024 + 1])
def test_invalid_models_response_limit(value):
    data = default_config_dict()
    data["providers"]["ollama-local"]["models_response_max_bytes"] = value
    with pytest.raises(ValueError, match=r"providers\.ollama-local\.models_response_max_bytes"):
        AgentConfig.from_dict(data)


def test_models_response_limit_roundtrip(tmp_path):
    data = default_config_dict()
    assert AgentConfig.from_dict(data).providers["ollama-local"].models_response_max_bytes == 65536

    data["providers"]["ollama-local"]["models_response_max_bytes"] = 1048576
    config = AgentConfig.from_dict(data)
    path = write_config_file(tmp_path / "config.toml", config.to_dict())
    assert AgentConfig.load(path).providers["ollama-local"].models_response_max_bytes == 1048576


def test_fallback_toml_preserves_all_values():
    data = tomllib.loads('''
enabled = true
[providers."local.v1"]
max_ctx = 16384
supports_tools = true
cost_in = 0.25
[[extension.adapters]]
name = "ääkköset\\nnext\\t\\u007f"
created = 2026-11-27T08:30:00Z
options = { "a.b" = [[1, 2], [3]] }
[extension.empty]
''')
    assert tomllib.loads(_dump_simple_toml(data)) == data


def test_failed_config_serialization_preserves_original(tmp_path):
    path = write_config(tmp_path / "config.toml", "enabled = true\n")
    with pytest.raises(TypeError):
        write_config_file(path, {"invalid": object()})
    assert path.read_text(encoding="utf-8") == "enabled = true\n"


def test_load_valid_config(tmp_path: Path):
    p = write_config(
        tmp_path / "config.toml",
        """
[providers.ollama]
base_url = "http://localhost:11434/v1"
model = "qwen"
api_key_env = ""
timeout = 30

[roles.planner]
chain = ["ollama"]

[roles.coder]
chain = ["ollama"]

[agent]
cooldown_seconds = 60
""",
    )
    cfg = AgentConfig.load(p)
    assert "ollama" in cfg.providers
    assert cfg.providers["ollama"].model == "qwen"
    assert cfg.role_chains["planner"] == ["ollama"]
    assert cfg.cooldown_seconds == 60


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        AgentConfig.load(tmp_path / "missing.toml")


def test_invalid_provider_missing_fields(tmp_path: Path):
    p = write_config(
        tmp_path / "config.toml",
        """
[providers.bad]
base_url = "http://x"
[roles.planner]
chain = ["bad"]
[roles.coder]
chain = ["bad"]
""",
    )
    with pytest.raises(ValueError, match="requires base_url and model"):
        AgentConfig.load(p)


def test_unknown_provider_in_chain(tmp_path: Path):
    p = write_config(
        tmp_path / "config.toml",
        """
[providers.ok]
base_url = "http://x/v1"
model = "m"
[roles.planner]
chain = ["missing"]
[roles.coder]
chain = ["ok"]
""",
    )
    with pytest.raises(ValueError, match="references unknown provider"):
        AgentConfig.load(p)


def test_missing_required_role(tmp_path: Path):
    p = write_config(
        tmp_path / "config.toml",
        """
[providers.ok]
base_url = "http://x/v1"
model = "m"
[roles.planner]
chain = ["ok"]
""",
    )
    with pytest.raises(ValueError, match="Required role is missing"):
        AgentConfig.load(p)


def test_negative_cooldown_invalid():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"cooldown_seconds": -1},
    }
    with pytest.raises(ValueError, match="cannot be negative"):
        AgentConfig.from_dict(data)


def test_to_dict_roundtrip():
    data = {
        "providers": {
            "p": {"base_url": "http://x/v1", "model": "m", "api_key_env": "K", "timeout": 42}
        },
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"cooldown_seconds": 123},
    }
    cfg = AgentConfig.from_dict(data)
    out = cfg.to_dict()
    assert out["providers"]["p"]["model"] == "m"
    assert out["providers"]["p"]["api_key_env"] == "K"
    assert out["roles"]["planner"]["chain"] == ["p"]
    assert out["agent"]["cooldown_seconds"] == 123
    cfg2 = AgentConfig.from_dict(out)
    assert cfg2.providers["p"].timeout == 42
    assert cfg2.cooldown_seconds == 123


def test_resolve_explicit_config(tmp_path: Path, monkeypatch):
    from forgepath.core.config import resolve_config_path

    monkeypatch.chdir(tmp_path)
    explicit = tmp_path / "custom.toml"
    explicit.write_text("[providers]", encoding="utf-8")
    resolved = resolve_config_path("custom.toml", repo_path=tmp_path)
    assert resolved.source == "explicit"
    assert resolved.path == explicit.resolve()


def test_resolve_local_cwd_over_repo_and_global(tmp_path: Path, monkeypatch):
    import forgepath.core.config as config_mod
    from forgepath.core.config import resolve_config_path

    cwd = tmp_path / "cwd"
    repo = tmp_path / "repo"
    cwd.mkdir()
    repo.mkdir()
    (cwd / "config.toml").write_text("[x]\n", encoding="utf-8")
    (repo / "config.toml").write_text("[y]\n", encoding="utf-8")
    global_dir = tmp_path / "global"
    global_dir.mkdir()
    (global_dir / "config.toml").write_text("[z]\n", encoding="utf-8")
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: global_dir / "config.toml")
    resolved = resolve_config_path(None, repo_path=repo)
    assert resolved.source == "local"
    assert resolved.path == (cwd / "config.toml").resolve()


def test_resolve_repo_local_when_cwd_missing(tmp_path: Path, monkeypatch):
    import forgepath.core.config as config_mod
    from forgepath.core.config import resolve_config_path

    cwd = tmp_path / "cwd"
    repo = tmp_path / "repo"
    cwd.mkdir()
    repo.mkdir()
    (repo / "config.toml").write_text("[y]\n", encoding="utf-8")
    global_dir = tmp_path / "global"
    global_dir.mkdir()
    (global_dir / "config.toml").write_text("[z]\n", encoding="utf-8")
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: global_dir / "config.toml")
    resolved = resolve_config_path(None, repo_path=repo)
    assert resolved.source == "local"
    assert resolved.path == (repo / "config.toml").resolve()


def test_resolve_global_fallback_when_no_local(tmp_path: Path, monkeypatch):
    import forgepath.core.config as config_mod
    from forgepath.core.config import resolve_config_path

    cwd = tmp_path / "cwd"
    repo = tmp_path / "repo"
    cwd.mkdir()
    repo.mkdir()
    global_dir = tmp_path / "global"
    global_dir.mkdir()
    global_cfg = global_dir / "config.toml"
    global_cfg.write_text("[z]\n", encoding="utf-8")
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: global_cfg)
    resolved = resolve_config_path(None, repo_path=repo)
    assert resolved.source == "global"
    assert resolved.path == global_cfg.resolve()


def test_resolve_default_missing_when_none_found(tmp_path: Path, monkeypatch):
    import forgepath.core.config as config_mod
    from forgepath.core.config import resolve_config_path

    cwd = tmp_path / "cwd"
    repo = tmp_path / "repo"
    cwd.mkdir()
    repo.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: tmp_path / "global" / "config.toml")
    resolved = resolve_config_path(None, repo_path=repo)
    assert resolved.source == "default-missing"
    assert resolved.path == (cwd / "config.toml").resolve()


def test_agent_budget_and_cooldown_config_fields():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {
            "cooldown_seconds": 30,
            "max_cooldown_seconds": 120,
            "max_llm_calls_per_run": 7,
            "tool_loop": True,
        },
    }
    cfg = AgentConfig.from_dict(data)
    assert cfg.cooldown_seconds == 30
    assert cfg.max_cooldown_seconds == 120
    assert cfg.max_llm_calls_per_run == 7


def test_provider_and_node_capability_fields_roundtrip():
    data = {
        "providers": {
            "p": {
                "base_url": "http://x/v1",
                "model": "m",
                "max_ctx": 8192,
                "supports_tools": True,
                "supports_json_mode": True,
                "tier": "local",
                "cost_in": 0.1,
                "cost_out": 0.2,
            }
        },
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "nodes": {
            "n1": {
                "endpoint": "http://localhost:11434/v1",
                "models": ["m"],
                "max_ctx": 16384,
                "supports_tools": True,
                "supports_json_mode": False,
                "tier": "free",
                "cost_in": 0.0,
                "cost_out": 0.0,
            }
        },
    }
    cfg = AgentConfig.from_dict(data)
    p = cfg.providers["p"]
    assert p.max_ctx == 8192
    assert p.supports_tools is True
    assert p.supports_json_mode is True
    assert p.tier == "local"
    assert p.cost_in == 0.1
    assert p.cost_out == 0.2
    n = cfg.nodes["n1"]
    assert n.max_ctx == 16384
    assert n.supports_tools is True
    assert n.supports_json_mode is False
    assert n.tier == "free"
    out = cfg.to_dict()
    assert out["providers"]["p"]["max_ctx"] == 8192
    assert out["nodes"]["n1"]["supports_tools"] is True


def test_supports_json_mode_missing_is_unknown_and_allowed():
    data = {
        "providers": {
            "p": {
                "base_url": "http://x/v1",
                "model": "m",
            }
        },
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
    }
    cfg = AgentConfig.from_dict(data)
    assert cfg.providers["p"].supports_json_mode is None
    out = cfg.to_dict()
    assert "supports_json_mode" not in out["providers"]["p"]


def test_invalid_max_llm_calls_per_run():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"max_llm_calls_per_run": 0},
    }
    with pytest.raises(ValueError, match="max_llm_calls_per_run"):
        AgentConfig.from_dict(data)


def test_load_dotenv_file_parses_and_does_not_override(monkeypatch, tmp_path: Path):
    from forgepath.core.config import load_dotenv_file

    env_file = tmp_path / ".env"
    env_file.write_text(
        """
# comment
export OPENROUTER_API_KEY=sk-or-test
GROQ_API_KEY="gsk_test"
EMPTY=
INVALID LINE
QUOTED='single'
EXISTING=fromfile
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("EMPTY", raising=False)
    monkeypatch.delenv("QUOTED", raising=False)
    monkeypatch.setenv("EXISTING", "fromenv")

    loaded = load_dotenv_file(env_file)

    assert loaded["OPENROUTER_API_KEY"] == "sk-or-test"
    assert loaded["GROQ_API_KEY"] == "gsk_test"
    assert loaded["EMPTY"] == ""
    assert loaded["QUOTED"] == "single"
    assert "EXISTING" not in loaded
    import os
    assert os.environ["OPENROUTER_API_KEY"] == "sk-or-test"
    assert os.environ["GROQ_API_KEY"] == "gsk_test"
    assert os.environ["EXISTING"] == "fromenv"


def test_load_global_dotenv_reads_from_config_dir(monkeypatch, tmp_path: Path):
    import forgepath.core.config as config_mod

    home = tmp_path / "home"
    global_dir = home / ".config" / "forgepath"
    global_dir.mkdir(parents=True)
    env_file = global_dir / ".env"
    env_file.write_text("MY_TEST_KEY=abc123\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(config_mod, "get_global_env_path", lambda: env_file)
    monkeypatch.delenv("MY_TEST_KEY", raising=False)
    config_mod._DOTENV_STATE["path"] = None
    config_mod._DOTENV_STATE["mtime_ns"] = None
    config_mod._DOTENV_STATE["loaded_keys"] = set()

    loaded_path = config_mod.load_global_dotenv()

    assert loaded_path == env_file
    import os
    assert os.environ["MY_TEST_KEY"] == "abc123"


def test_reload_global_dotenv_if_changed(monkeypatch, tmp_path: Path):
    import os

    import forgepath.core.config as config_mod

    home = tmp_path / "home"
    global_dir = home / ".config" / "forgepath"
    global_dir.mkdir(parents=True)
    env_file = global_dir / ".env"
    env_file.write_text("MY_KEY=old\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setattr(config_mod, "get_global_env_path", lambda: env_file)
    monkeypatch.delenv("MY_KEY", raising=False)
    config_mod._DOTENV_STATE["path"] = None
    config_mod._DOTENV_STATE["mtime_ns"] = None
    config_mod._DOTENV_STATE["loaded_keys"] = set()

    config_mod.load_global_dotenv()
    assert os.environ["MY_KEY"] == "old"

    env_file.write_text("MY_KEY=new\n", encoding="utf-8")
    # Ensure mtime changes
    st = env_file.stat()
    os.utime(env_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    changed = config_mod.reload_global_dotenv_if_changed()
    assert changed is True
    assert os.environ["MY_KEY"] == "new"

def test_role_settings_backward_compatible_and_extended():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {
            "planner": {"chain": ["p"]},
            "coder": {"chain": ["p"], "enabled": True, "retry_on_changes": False, "model": "m2", "provider": "p", "prefer_tags": ["fast"]},
            "reviewer": {"chain": ["p"], "enabled": False, "retry_on_changes": False},
        },
        "agent": {"cooldown_seconds": 1},
    }
    cfg = AgentConfig.from_dict(data)
    assert cfg.role_chains["coder"] == ["p"]
    assert cfg.role_settings["coder"].model == "m2"
    assert cfg.role_settings["coder"].prefer_tags == ["fast"]
    assert cfg.is_role_enabled("reviewer") is False
    assert cfg.reviewer_retry_enabled() is False
    out = cfg.to_dict()
    assert out["roles"]["coder"]["enabled"] is True
    assert out["roles"]["coder"]["model"] == "m2"
    assert out["roles"]["reviewer"]["enabled"] is False
    cfg2 = AgentConfig.from_dict(out)
    assert cfg2.role_settings["coder"].provider == "p"


def test_required_tester_checks_roundtrip_without_provider():
    config = AgentConfig.from_dict({
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {
            "planner": ["p"],
            "coder": ["p"],
            "tester": {"required_checks": ["ruff", "pytest", "mypy", "pyright", "eslint"]},
        },
    })
    restored = AgentConfig.from_dict(config.to_dict())
    assert restored.is_role_enabled("tester")
    assert restored.role_settings["tester"].required_checks == ["ruff", "pytest", "mypy", "pyright", "eslint"]
    assert restored.role_chains["tester"] == []


@pytest.mark.parametrize("checks", [[], "pytest", ["pytest", "pytest"], ["shell"], [0]])
def test_required_tester_checks_reject_invalid_configuration(checks):
    with pytest.raises(ValueError, match=r"roles\.tester\.required_checks"):
        AgentConfig.from_dict({
            "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
            "roles": {"planner": ["p"], "coder": ["p"], "tester": {"required_checks": checks}},
        })


def test_required_role_cannot_be_disabled():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"], "enabled": False}, "coder": {"chain": ["p"]}},
    }
    with pytest.raises(ValueError, match="cannot be disabled"):
        AgentConfig.from_dict(data)


def test_exec_runner_oci_config_defaults_and_roundtrip():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "tools": {
            "exec": {
                "enabled": True,
                "mode": "allowlist",
                "runner": "oci",
                "oci_executable": "podman",
                "oci_image": "python:3.12-alpine",
                "oci_network": "none",
                "oci_read_only_root": False,
                "oci_extra_args": ["--pull=never"],
                "oci_memory": "512m",
                "oci_cpus": "1.0",
                "oci_pids_limit": 128,
                "commands": [["python3", "-c", "print('ok')"]],
            }
        },
    }
    cfg = AgentConfig.from_dict(data)
    assert cfg.run_shell_enabled is True
    assert cfg.run_shell_runner == "oci"
    assert cfg.oci_executable == "podman"
    assert cfg.oci_image == "python:3.12-alpine"
    assert cfg.oci_network == "none"
    assert cfg.oci_read_only_root is False
    assert cfg.oci_extra_args == ["--pull=never"]
    assert cfg.oci_memory == "512m"
    assert cfg.oci_cpus == "1.0"
    assert cfg.oci_pids_limit == 128

    out = cfg.to_dict()
    exec_out = out["tools"]["exec"]
    assert exec_out["runner"] == "oci"
    assert exec_out["oci_executable"] == "podman"
    assert exec_out["oci_pids_limit"] == 128
    cfg2 = AgentConfig.from_dict(out)
    assert cfg2.run_shell_runner == "oci"
    assert cfg2.oci_executable == "podman"


def test_exec_runner_rejects_unknown():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "tools": {"exec": {"enabled": True, "runner": "weird"}},
    }
    with pytest.raises(ValueError, match="tools.exec.runner"):
        AgentConfig.from_dict(data)


def test_lan_allowlist_round_trips_through_toml():
    import tomllib

    from forgepath.core.config import _dump_simple_toml, default_config_dict

    data = default_config_dict()
    assert AgentConfig.from_dict(data).lan_allowlist == ()
    data["agent"]["lan_allowlist"] = ["192.168.50.20", "fd00:0::20", "192.168.50.20"]
    config = AgentConfig.from_dict(data)
    saved = tomllib.loads(_dump_simple_toml(config.to_dict()))
    assert AgentConfig.from_dict(saved).lan_allowlist == ("192.168.50.20", "fd00::20")


@pytest.mark.parametrize("allowlist", [
    "192.168.50.20",
    ["192.168.50.0/24"],
    ["inference.lan"],
    ["8.8.8.8"],
    ["169.254.169.254"],
    ["fe80::1%eth0"],
])
def test_lan_allowlist_rejects_non_lan_literals(allowlist):
    from forgepath.core.config import default_config_dict

    data = default_config_dict()
    data["agent"]["lan_allowlist"] = allowlist
    with pytest.raises(ValueError, match="agent.lan_allowlist"):
        AgentConfig.from_dict(data)


def test_security_strict_mode_is_not_supported():
    from forgepath.core.config import default_config_dict

    data = default_config_dict()
    data["roles"]["security"] = {"chain": ["ollama-local"], "enabled": True, "strict_mode": True}
    with pytest.raises(ValueError, match="only supports reporting"):
        AgentConfig.from_dict(data)


def test_agent_auto_sync_models_defaults_and_validates():
    from forgepath.core.config import default_config_dict

    data = default_config_dict()
    cfg = AgentConfig.from_dict(data)
    assert cfg.model_policy == "dynamic-first"
    assert cfg.auto_sync_models == "suggest"
    assert cfg.to_dict()["agent"]["model_policy"] == "dynamic-first"
    assert cfg.to_dict()["agent"]["auto_sync_models"] == "suggest"

    data["agent"]["model_policy"] = "static-only"
    data["agent"]["auto_sync_models"] = "off"
    cfg = AgentConfig.from_dict(data)
    assert cfg.model_policy == "static-only"
    assert cfg.auto_sync_models == "off"

    data["agent"]["model_policy"] = "off"
    data.pop("auto_sync_models", None)
    cfg = AgentConfig.from_dict(data)
    assert cfg.model_policy == "off"
    assert cfg.auto_sync_models == "off"

    data["agent"]["auto_sync_models"] = "APPLY"
    data["agent"]["model_policy"] = "dynamic-first"
    cfg = AgentConfig.from_dict(data)
    assert cfg.auto_sync_models == "apply"

    data["agent"]["auto_sync_models"] = "maybe"
    with pytest.raises(ValueError, match="agent.auto_sync_models"):
        AgentConfig.from_dict(data)

    data["agent"]["auto_sync_models"] = "suggest"
    data["agent"]["model_policy"] = "wat"
    with pytest.raises(ValueError, match="agent.model_policy"):
        AgentConfig.from_dict(data)

def test_provider_extra_body_round_trip():
    from forgepath.core.config import default_config_dict

    data = default_config_dict()
    data["providers"]["ollama-local"]["extra_body"] = {
        "venice_parameters": {"include_venice_system_prompt": False},
        "top_k": 40,
    }
    cfg = AgentConfig.from_dict(data)
    p = cfg.providers["ollama-local"]
    assert p.extra_body["top_k"] == 40
    assert p.extra_body["venice_parameters"]["include_venice_system_prompt"] is False

    out = cfg.to_dict()
    assert out["providers"]["ollama-local"]["extra_body"]["top_k"] == 40
    cfg2 = AgentConfig.from_dict(out)
    assert cfg2.providers["ollama-local"].extra_body == p.extra_body


def test_provider_extra_body_toml_round_trip(tmp_path):
    from forgepath.core.config import write_config_file

    data = default_config_dict()
    data["providers"]["ollama-local"]["extra_body"] = {
        "venice_parameters": {"include_venice_system_prompt": False},
    }
    cfg = AgentConfig.from_dict(data)
    path = tmp_path / "config.toml"
    write_config_file(path, cfg.to_dict())
    loaded = AgentConfig.load(path)
    assert loaded.providers["ollama-local"].extra_body == {
        "venice_parameters": {"include_venice_system_prompt": False},
    }


@pytest.mark.parametrize("bad", [
    {"model": "x"},
    {"messages": []},
    {"stream": True},
    {"model": "x", "stream": False},
])
def test_provider_extra_body_rejects_reserved_keys(bad):
    from forgepath.core.config import default_config_dict

    data = default_config_dict()
    data["providers"]["ollama-local"]["extra_body"] = bad
    with pytest.raises(ValueError, match="extra_body cannot override reserved keys"):
        AgentConfig.from_dict(data)


def test_provider_extra_body_rejects_non_dict():
    from forgepath.core.config import default_config_dict

    data = default_config_dict()
    data["providers"]["ollama-local"]["extra_body"] = "nope"
    with pytest.raises(ValueError, match="extra_body must be a table/dict"):
        AgentConfig.from_dict(data)


def test_tools_optional_config_round_trip(tmp_path):
    from forgepath.core.config import write_config_file

    data = default_config_dict()
    data.setdefault("tools", {}).setdefault("optional", {})
    data["tools"]["optional"]["jedi"] = "enabled"
    data["tools"]["optional"]["pyright"] = "disabled"
    data["tools"]["optional"]["libcst"] = "auto"
    cfg = AgentConfig.from_dict(data)
    assert cfg.optional_tools_jedi == "enabled"
    assert cfg.optional_tools_pyright == "disabled"
    assert cfg.optional_tools_libcst == "auto"
    path = tmp_path / "config.toml"
    write_config_file(path, cfg.to_dict())
    loaded = AgentConfig.load(path)
    assert loaded.optional_tools_jedi == "enabled"
    assert loaded.optional_tools_pyright == "disabled"
    assert loaded.optional_tools_libcst == "auto"


def test_tools_optional_config_rejects_bad_value():
    data = default_config_dict()
    data.setdefault("tools", {}).setdefault("optional", {})["jedi"] = "maybe"
    with pytest.raises(ValueError, match="tools.optional.jedi"):
        AgentConfig.from_dict(data)


def test_load_config_from_pyproject_toml(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        """
[project]
name = "demo"

[tool.forgepath.providers.ollama-local]
base_url = "http://localhost:11434/v1"
model = "qwen2.5-coder:14b"

[tool.forgepath.roles.planner]
chain = ["ollama-local"]

[tool.forgepath.roles.coder]
chain = ["ollama-local"]

[tool.forgepath.tools.optional]
jedi = "enabled"
""".strip()
        + "\n",
        encoding="utf-8",
    )
    cfg = AgentConfig.load(pyproject)
    assert cfg.providers["ollama-local"].model == "qwen2.5-coder:14b"
    assert cfg.optional_tools_jedi == "enabled"


def test_resolve_config_path_prefers_config_toml_over_pyproject(tmp_path):
    from forgepath.core.config import resolve_config_path

    (tmp_path / "config.toml").write_text("[providers]\n[roles]\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        "[tool.forgepath.providers.p]\nbase_url='http://x/v1'\nmodel='m'\n[tool.forgepath.roles.coder]\nchain=['p']\n",
        encoding="utf-8",
    )
    resolved = resolve_config_path(None, repo_path=tmp_path, cwd=tmp_path)
    assert resolved.path.name == "config.toml"


def test_resolve_config_path_finds_pyproject_forgepath(tmp_path):
    from forgepath.core.config import resolve_config_path

    (tmp_path / "pyproject.toml").write_text(
        "[tool.forgepath.providers.p]\nbase_url='http://x/v1'\nmodel='m'\n[tool.forgepath.roles.coder]\nchain=['p']\n",
        encoding="utf-8",
    )
    resolved = resolve_config_path(None, repo_path=tmp_path, cwd=tmp_path)
    assert resolved.path.name == "pyproject.toml"
    assert resolved.source == "local"


def test_load_pyproject_without_forgepath_section_raises(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text("[project]\nname='demo'\n", encoding="utf-8")
    with pytest.raises(ValueError, match="tool.forgepath"):
        AgentConfig.load(pyproject)


def test_resolve_config_path_ignores_pyproject_without_forgepath(tmp_path, monkeypatch):
    from forgepath.core import config as config_mod

    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: tmp_path / "no-global-config.toml")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    resolved = config_mod.resolve_config_path(None, repo_path=tmp_path, cwd=tmp_path)
    assert resolved.path.name == "config.toml"
    assert resolved.source == "default-missing"


def test_exec_rejects_removed_restricted_shell_mode():
    with pytest.raises(ValueError, match="migrate shell commands to explicit argv"):
        AgentConfig.from_dict({
            "providers": {"p": {"base_url": "http://localhost/v1", "model": "m"}},
            "roles": {"planner": ["p"], "coder": ["p"]},
            "tools": {"exec": {"enabled": True, "mode": "restricted-shell"}},
        })


def test_bandit_min_severity_roundtrip():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {
            "planner": ["p"],
            "coder": ["p"],
            "tester": {"required_checks": ["bandit"]},
        },
    }
    default = AgentConfig.from_dict(data)
    assert default.role_settings["tester"].bandit_min_severity == "high"

    data["roles"]["tester"]["bandit_min_severity"] = "medium"
    configured = AgentConfig.from_dict(data)
    restored = AgentConfig.from_dict(configured.to_dict())
    assert restored.role_settings["tester"].bandit_min_severity == "medium"

    data["roles"]["tester"]["bandit_min_severity"] = "critical"
    with pytest.raises(ValueError, match=r"roles\.tester\.bandit_min_severity"):
        AgentConfig.from_dict(data)


def test_security_scan_only_and_explicit_triage_configuration():
    data = default_config_dict()
    data["roles"]["security"] = {"enabled": True}
    config = AgentConfig.from_dict(data)
    assert config.is_role_enabled("security")
    assert not config.role_settings["security"].uses_security_model

    data["roles"]["security"]["triage"] = True
    with pytest.raises(ValueError, match="Role 'security' must have a non-empty chain"):
        AgentConfig.from_dict(data)
    data["roles"]["security"]["chain"] = [next(iter(data["providers"]))]
    config = AgentConfig.from_dict(data)
    assert config.role_settings["security"].uses_security_model

    data["roles"]["security"]["triage"] = False
    config = AgentConfig.from_dict(data)
    restored = AgentConfig.from_dict(config.to_dict())
    assert not restored.role_settings["security"].uses_security_model

def test_resolve_exec_runner_sandbox_profile_ci(monkeypatch):
    from forgepath.core.config import AgentConfig, resolve_exec_runner

    cfg = AgentConfig()
    cfg.run_shell_runner = "local"
    cfg.run_shell_sandbox_profile = "ci"
    cfg.run_shell_sandbox_runner = "bwrap"
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert resolve_exec_runner(cfg, env={}) == "local"
    assert resolve_exec_runner(cfg, env={"CI": "true"}) == "bwrap"

    cfg.run_shell_sandbox_profile = "always"
    assert resolve_exec_runner(cfg, env={}) == "bwrap"

    cfg.run_shell_runner = "oci"  # explicit runner wins
    assert resolve_exec_runner(cfg, env={"CI": "true"}) == "oci"


def test_state_db_defaults_to_enabled_but_can_be_disabled():
    from forgepath.core.config import get_default_state_db_path

    data = default_config_dict()
    data["agent"].pop("state_db", None)
    cfg = AgentConfig.from_dict(data)
    assert cfg.state_db_path == str(get_default_state_db_path())

    # Explicit false/empty disables.
    data["agent"]["state_db"] = False
    cfg3 = AgentConfig.from_dict(data)
    assert cfg3.state_db_path == ""

    data["agent"]["state_db"] = ""
    cfg4 = AgentConfig.from_dict(data)
    assert cfg4.state_db_path == ""

    data["agent"]["state_db"] = "auto"
    cfg5 = AgentConfig.from_dict(data)
    assert cfg5.state_db_path == str(get_default_state_db_path())

    # Starter template enables it by default.
    assert default_config_dict()["agent"]["state_db"] == "auto"
