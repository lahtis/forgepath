import pytest

from forgepath.core.config import AgentConfig, MemoryConfig, default_config_dict


def test_memory_default_disabled():
    cfg = AgentConfig.from_dict(default_config_dict())
    assert cfg.memory.enabled is False
    assert cfg.memory.provider == "none"
    assert "memory" not in cfg.to_dict()


def test_memory_roundtrip():
    data = default_config_dict()
    data["memory"] = {
        "enabled": True,
        "provider": "sqlite",
        "max_context_tokens": 2048,
        "max_results": 5,
        "project_isolation": True,
        "allow_cloud_context": False,
        "allow_write": True,
        "fail_open": True,
        "providers": {"sqlite": {"path": "~/.local/share/forgepath/test-memory.db"}},
    }
    cfg = AgentConfig.from_dict(data)
    assert cfg.memory.enabled is True
    assert cfg.memory.provider == "sqlite"
    assert cfg.memory.providers.sqlite.path.endswith("test-memory.db")
    out = cfg.to_dict()
    cfg2 = AgentConfig.from_dict(out)
    assert cfg2.memory == cfg.memory


def test_memory_invalid_provider():
    data = default_config_dict()
    data["memory"] = {"provider": "redis"}
    with pytest.raises(ValueError, match="memory.provider"):
        AgentConfig.from_dict(data)


@pytest.mark.parametrize("provider", ["gbrain", "mcp"])
def test_memory_external_provider_names_accepted(provider):
    data = default_config_dict()
    data["memory"] = {"enabled": True, "provider": provider}
    cfg = AgentConfig.from_dict(data)
    assert cfg.memory.provider == provider
