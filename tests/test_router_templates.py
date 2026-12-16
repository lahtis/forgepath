from __future__ import annotations

import io
import json
import stat
import sys
import tomllib
from pathlib import Path

import pytest

from forgepath.cli._parser import main
from forgepath.core.config import AgentConfig
from forgepath.core.provider_error_policy import BUILTIN_ERROR_TEMPLATE, load_builtin_error_template
from forgepath.core.router import ModelRouter

BASE = """# Keep this config
[providers.local]
base_url = "http://localhost:11434/v1"
model = "local-model"

[roles]
planner = ["local"]

[roles.coder]
chain = ["local"]
retry_on_changes = false

[settings_for_another_tool]
nested = { retained = true }
"""


@pytest.fixture
def prepare(tmp_path, monkeypatch, capsys):
    source = tmp_path / "config.toml"
    source.write_text(BASE)
    request = {
        "config": str(source),
        "profile": {
            "schema_version": 1,
            "research": {"status": "checked", "checked_on": "2026-12-7"},
            "provider": {
                "id": "example",
                "protocol": "openai_chat_completions",
                "base_url": "https://api.example.test/v1",
                "auth": {"header": "Authorization", "scheme": "Bearer"},
                "api_key_env": "EXAMPLE_API_KEY",
            },
        },
        "models": ["team/model", "team-model"],
        "roles": ["coder"],
        "error_template": BUILTIN_ERROR_TEMPLATE,
    }

    def invoke(**overrides):
        payload = {**request, **overrides}
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
        rc = main(["routers", "prepare"])
        output = capsys.readouterr()
        return rc, json.loads(output.out) if rc == 0 else output.err

    return request, source, invoke


def test_preview_then_write_a_new_valid_test_config(prepare):
    _, source, invoke = prepare
    rc, preview = invoke()
    assert rc == 0
    assert "path" not in preview
    assert len(preview["providers"]) == 2  # Two model IDs with the same slug get separate entries.
    assert preview["roles"]["coder"]["before"] == ["local"]
    assert preview["roles"]["coder"]["after"] == ["local", *preview["providers"]]
    assert list(source.parent.iterdir()) == [source]

    rc, result = invoke(confirm=preview["fingerprint"])
    assert rc == 0
    target = Path(result["path"])
    assert target.parent == source.parent
    assert target.name.startswith("config.router-test-")
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert source.read_text() == BASE
    cfg = AgentConfig.load(target, read_dotenv=False)
    assert cfg.role_chains["coder"] == preview["roles"]["coder"]["after"]
    assert cfg.role_chains["planner"] == ["local"]
    assert cfg.role_config("coder").retry_on_changes is False
    data = tomllib.loads(target.read_text())
    assert data["settings_for_another_tool"]["nested"]["retained"] is True
    assert data["router_templates"]["example"]["error_template"] == BUILTIN_ERROR_TEMPLATE


def test_detects_changes_since_preview(prepare):
    _, source, invoke = prepare
    template = source.with_name("custom-errors.toml")
    template.write_bytes(load_builtin_error_template().replace(b"openai_compatible", b"custom"))
    rc, preview = invoke(error_template=str(template))
    assert rc == 0
    template.write_bytes(template.read_bytes() + b"\n# external edit\n")
    rc, error = invoke(error_template=str(template), confirm=preview["fingerprint"])
    assert rc == 2
    assert "Preview the changes again" in error
    assert not list(source.parent.glob("config.router-test-*"))

    rc, preview = invoke()
    assert rc == 0
    source.write_text(BASE + "\n# external edit\n")
    rc, error = invoke(confirm=preview["fingerprint"])
    assert rc == 2
    assert "Preview the changes again" in error
    assert not list(source.parent.glob("config.router-test-*"))


def test_preserves_active_endpoint_and_rejects_collisions(prepare):
    _, source, invoke = prepare
    rc, preview = invoke()
    assert rc == 0
    endpoint = next(iter(preview["providers"]))
    source.write_text(BASE + f'\n[providers.{endpoint}]\nbase_url = "https://existing.example.test"\nmodel = "live"\n')
    rc, error = invoke()
    assert rc == 2
    assert "already exists with different settings" in error
    assert not list(source.parent.glob("config.router-test-*"))


def test_draft_and_unsupported_auth_cannot_be_prepared(prepare):
    request, _, invoke = prepare
    profile = request["profile"]
    profile["research"]["status"] = "draft"
    rc, error = invoke()
    assert rc == 2
    assert "research.status" in error

    profile["research"]["status"] = "checked"
    profile["provider"]["auth"]["header"] = "X-API-Key"
    rc, error = invoke()
    assert rc == 2
    assert "Authorization: Bearer" in error


def test_can_prepare_from_a_pyproject_config(prepare):
    _, source, invoke = prepare
    pyproject = source.with_name("pyproject.toml")
    project_config = BASE.replace("[providers", "[tool.forgepath.providers").replace("[roles", "[tool.forgepath.roles")
    pyproject.write_text("[project]\nname = 'sample'\n" + project_config)
    rc, preview = invoke(config=str(pyproject), error_template="")
    assert rc == 0
    rc, result = invoke(config=str(pyproject), error_template="", confirm=preview["fingerprint"])
    assert rc == 0
    config = AgentConfig.load(result["path"], read_dotenv=False)
    assert config.role_chains["coder"] == preview["roles"]["coder"]["after"]
    assert "error_template" not in result["template"]
    assert pyproject.read_text().startswith("[project]")


@pytest.fixture
def account_profile(prepare):
    request, _, _ = prepare
    profile = request["profile"]
    profile["research"]["status"] = "verified_with_account_limits"
    profile["provider"].update({
        "tiers": {"tier0": "free", "tier1": "developer"},
        "tier0": {
            "limits": {"rpm": 60, "tpm": 20_000, "rpd": 200},
            "model_limits": {
                "team/model": {"tpm": 250_000},
                "team-model": {"rpm": 1, "tpm": 40_000},
            },
        },
        "tier1": {"limits": {"rpm": 1_000, "tpm": 250_000}},
    })
    return prepare


def test_staged_account_tier_applies_model_limits_and_uses_next_model(account_profile, monkeypatch):
    _, source, invoke = account_profile
    rc, preview = invoke(tier="tier0")
    assert rc == 0
    assert preview["template"]["quota_tier"] == "tier0"
    assert list(preview["template"]["quota"]["tiers"]) == ["free"]
    assert invoke(tier="tier1", confirm=preview["fingerprint"])[0] == 2
    assert list(source.parent.iterdir()) == [source]
    rc, result = invoke(tier="tier0", confirm=preview["fingerprint"])
    assert rc == 0

    cfg = AgentConfig.load(result["path"], read_dotenv=False)
    cfg.load_dotenv = False
    # Keep quota reservations out of the shared global state DB so reruns stay deterministic.
    cfg.state_db_path = str(Path(result["path"]).parent / "state.sqlite3")
    aliases = {cfg.providers[name].model: name for name in preview["providers"]}
    large, limited = aliases["team/model"], aliases["team-model"]
    cfg.role_chains["coder"] = [limited, large, "local"]
    router = ModelRouter.from_config(cfg)
    catalog = router._limit_catalog
    assert catalog is not None
    assert catalog.get_limits(large, "free", "team/model").rpm == 60
    assert catalog.get_limits(large, "free", "team/model").tpm == 250_000
    assert catalog.get_limits(limited, "free", "team-model").rpm == 1
    assert catalog.get_limits(limited, "free", "team-model").rpd == 200
    assert catalog.get_limits(limited, "free", "team-model").tpm == 40_000
    assert not catalog.request_windows("local", "local", "local-model", ("local", "local-model", ""))

    monkeypatch.setenv("EXAMPLE_API_KEY", "fake-test-key")
    attempted = []

    def complete(ep, **_kwargs):
        attempted.append(ep.name)
        return "ok"

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", complete)
    assert router.complete("coder", "system", "task").provider_used == limited
    assert router.complete("coder", "system", "task").provider_used == large
    assert attempted == [limited, large]


def test_account_tier_is_explicit_and_unselected_limits_are_excluded(account_profile):
    request, _, invoke = account_profile
    rc, error = invoke()
    assert rc == 2
    assert "Select an account tier" in error
    rc, preview = invoke(tier="tier1")
    assert rc == 0
    assert {provider["tier"] for provider in preview["providers"].values()} == {"developer"}
    assert preview["template"]["quota"]["tiers"] == {
        "developer": {"rpm": 1_000, "tpm": 250_000, "models": {}},
    }

    request["profile"]["provider"]["tier0"]["model_limits"]["team-model"]["rpm"] = -1
    rc, error = invoke(tier="tier0")
    assert rc == 2
    assert "Invalid integer field 'rpm'" in error


@pytest.mark.parametrize("changed", ["base", "parent", "profile", "overrides"])
def test_profile_relative_sidecars_are_pinned_after_preview_and_install(prepare, changed):
    request, config_path, invoke = prepare
    templates = config_path.parent / "templates"
    templates.mkdir()
    provider_path = templates / "provider.toml"
    provider_path.write_text("# profile location\n", encoding="utf-8")
    base = templates / "error.toml"
    base.write_text('schema_version = 1\nextends = "file:parent.toml"\n', encoding="utf-8")
    parent = templates / "parent.toml"
    parent.write_text('schema_version = 1\nextends = "builtin:openai-compatible"\n', encoding="utf-8")
    parser = templates / "parser.toml"
    parser.write_text('schema_version = 1\n[parse]\ntrace_paths = true\n', encoding="utf-8")
    overrides = templates / "local.toml"
    overrides.write_text('schema_version = 1\n[policy.AUTH_FAILED]\ncooldown = "none"\n', encoding="utf-8")
    request.pop("error_template")
    request["profile"]["template_selection"] = {
        "error_template": "file:error.toml",
        "parser_profile": "file:parser.toml",
        "error_overrides": "file:local.toml",
    }
    request["profile_path"] = str(provider_path)

    rc, preview = invoke()
    assert rc == 0
    assert preview["template"]["error_template"] == str(base)
    assert preview["template"]["parser_profile"] == str(parser)
    assert preview["template"]["error_overrides"] == str(overrides)
    rc, written = invoke(confirm=preview["fingerprint"])
    assert rc == 0
    endpoint = next(iter(preview["providers"]))
    saved = AgentConfig.load(written["path"], read_dotenv=False)
    assert saved.provider_error_policies[endpoint].data["policy"]["AUTH_FAILED"]["cooldown"] == "none"

    path = {"base": base, "parent": parent, "profile": parser, "overrides": overrides}[changed]
    path.write_text(path.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    rc, error = invoke(confirm=preview["fingerprint"])
    assert rc == 2
    assert "Preview the changes again" in error
    with pytest.raises(ValueError, match="The error template has changed"):
        AgentConfig.load(written["path"], read_dotenv=False)
