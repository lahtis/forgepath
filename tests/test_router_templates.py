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
