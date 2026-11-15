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
