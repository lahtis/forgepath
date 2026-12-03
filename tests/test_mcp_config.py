import pytest

from forgepath.core.config import AgentConfig, McpConfig, default_config_dict


def test_mcp_default_disabled():
    cfg = AgentConfig.from_dict(default_config_dict())
    assert cfg.mcp.enabled is False
    assert cfg.mcp.loading_strategy == "lazy"
    assert cfg.mcp.servers == {}
    # default mcp should not pollute to_dict
    assert "mcp" not in cfg.to_dict()


def test_mcp_roundtrip():
    data = default_config_dict()
    data["mcp"] = {
        "enabled": True,
        "loading_strategy": "hybrid",
        "max_active_servers": 2,
        "max_active_tools": 5,
        "max_tool_schema_tokens": 1200,
        "discovery_cache_ttl": 600,
        "idle_timeout": 120,
        "discovery": {"enabled": True, "cache_enabled": False, "refresh_on_startup": True},
        "selection": {"strategy": "rules", "allow_dynamic_loading": False, "max_dynamic_loads": 1},
        "servers": {
            "gbrain": {
                "enabled": True,
                "autoload": False,
                "transport": "stdio",
                "command": "gbrain",
                "args": ["serve"],
                "categories": ["memory"],
                "allowed_tools": ["memory_search"],
            }
        },
    }
    cfg = AgentConfig.from_dict(data)
    assert cfg.mcp.enabled is True
    assert cfg.mcp.loading_strategy == "hybrid"
    assert cfg.mcp.discovery.cache_enabled is False
    assert cfg.mcp.selection.strategy == "rules"
    assert cfg.mcp.servers["gbrain"].command == "gbrain"
    out = cfg.to_dict()
    assert out["mcp"]["servers"]["gbrain"]["transport"] == "stdio"
    cfg2 = AgentConfig.from_dict(out)
    assert cfg2.mcp == cfg.mcp


@pytest.mark.parametrize("strategy", ["eager", "lazy", "manual", "hybrid", "disabled"])
def test_mcp_loading_strategy_valid(strategy):
    data = default_config_dict()
    data["mcp"] = {"loading_strategy": strategy}
    cfg = AgentConfig.from_dict(data)
    assert cfg.mcp.loading_strategy == strategy


def test_mcp_invalid_loading_strategy():
    data = default_config_dict()
    data["mcp"] = {"loading_strategy": "bogus"}
    with pytest.raises(ValueError, match="mcp.loading_strategy"):
        AgentConfig.from_dict(data)


def test_mcp_invalid_selection_strategy():
    data = default_config_dict()
    data["mcp"] = {"selection": {"strategy": "llm-only"}}
    with pytest.raises(ValueError, match="mcp.selection.strategy"):
        AgentConfig.from_dict(data)


def test_mcp_stdio_requires_command():
    data = default_config_dict()
    data["mcp"] = {"servers": {"s": {"transport": "stdio"}}}
    with pytest.raises(ValueError, match="mcp.servers.s.command is required for stdio"):
        AgentConfig.from_dict(data)


def test_mcp_http_requires_url():
    data = default_config_dict()
    data["mcp"] = {"servers": {"s": {"transport": "streamable-http"}}}
    with pytest.raises(ValueError, match="mcp.servers.s.url is required for streamable-http"):
        AgentConfig.from_dict(data)


def test_mcp_oauth_requires_a_public_https_server():
    data = default_config_dict()
    data["mcp"] = {"servers": {"s": {
        "transport": "streamable-http", "url": "http://localhost:8123/mcp", "oauth": True,
    }}}
    with pytest.raises(ValueError, match="OAuth requires a public HTTPS MCP server"):
        AgentConfig.from_dict(data)


def test_mcp_invalid_transport():
    data = default_config_dict()
    data["mcp"] = {"servers": {"s": {"transport": "websocket"}}}
    with pytest.raises(ValueError, match="mcp.servers.s.transport"):
        AgentConfig.from_dict(data)


def test_mcp_config_from_dict_direct():
    cfg = McpConfig.from_dict({"enabled": False})
    assert cfg.enabled is False
    assert cfg.discovery.enabled is True
