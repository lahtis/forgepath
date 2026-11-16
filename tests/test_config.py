from pathlib import Path

import pytest

from coding_agent.core.config import AgentConfig


def write_config(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    return path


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
    from coding_agent.core.config import resolve_config_path

    monkeypatch.chdir(tmp_path)
    explicit = tmp_path / "custom.toml"
    explicit.write_text("[providers]", encoding="utf-8")
    resolved = resolve_config_path("custom.toml", repo_path=tmp_path)
    assert resolved.source == "explicit"
    assert resolved.path == explicit.resolve()


def test_resolve_local_cwd_over_repo_and_global(tmp_path: Path, monkeypatch):
    import coding_agent.core.config as config_mod
    from coding_agent.core.config import resolve_config_path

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
    import coding_agent.core.config as config_mod
    from coding_agent.core.config import resolve_config_path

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
    import coding_agent.core.config as config_mod
    from coding_agent.core.config import resolve_config_path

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
    import coding_agent.core.config as config_mod
    from coding_agent.core.config import resolve_config_path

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
    assert cfg.tool_loop_default is True
    out = cfg.to_dict()["agent"]
    assert out["max_cooldown_seconds"] == 120
    assert out["max_llm_calls_per_run"] == 7


def test_invalid_max_llm_calls_per_run():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {"max_llm_calls_per_run": 0},
    }
    with pytest.raises(ValueError, match="max_llm_calls_per_run"):
        AgentConfig.from_dict(data)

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


def test_required_role_cannot_be_disabled():
    data = {
        "providers": {"p": {"base_url": "http://x/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"], "enabled": False}, "coder": {"chain": ["p"]}},
    }
    with pytest.raises(ValueError, match="cannot be disabled"):
        AgentConfig.from_dict(data)
