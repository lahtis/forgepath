from __future__ import annotations

import io
import json
import tomllib
from pathlib import Path

import pytest

import forgepath.core.config as config_mod
from forgepath.cli import _providers
from forgepath.cli._parser import main


def test_provider_sync_preserves_configuration_other_than_updated_model(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    original = b'''[providers."local.v1"]
base_url = "http://localhost:11434/v1"
model = "retired"
max_ctx = 16384
supports_tools = true
[roles]
planner = ["local.v1"]
coder = ["local.v1"]
[extension]
custom = {enabled = true}
'''
    path.write_bytes(original)
    monkeypatch.setattr(_providers, "_fetch_models", lambda *args, **kwargs: (["replacement"], None))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    assert main(["providers", "sync", "--config", str(path), "--apply", "--no-mark", "--json"]) == 0
    backup_dir = tmp_path / "home" / ".config" / "forgepath" / "backup"
    backups = list(backup_dir.glob("config.toml.*.bak"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original
    expected = tomllib.loads(original.decode())
    expected["providers"]["local.v1"]["model"] = "replacement"
    assert tomllib.loads(path.read_text()) == expected


@pytest.mark.parametrize("command", ["check", "sync"])
def test_model_listing_uses_per_provider_response_limit(command, tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.toml"
    path.write_text(
        """
[providers.openrouter]
base_url = "https://openrouter.ai/api/v1"
model = "m"
models_response_max_bytes = 1048576

[providers.other]
base_url = "https://example.com/v1"
model = "m"

[roles]
planner = ["openrouter"]
coder = ["openrouter"]
""",
        encoding="utf-8",
    )
    response = json.dumps({"data": [{"id": "m", "description": "x" * 70000}]}).encode()
    monkeypatch.setattr("forgepath.core.model_sync.is_safe_url", lambda url: True)
    monkeypatch.setattr("forgepath.core.model_sync.safe_urlopen", lambda *args, **kwargs: io.BytesIO(response))

    assert main(["providers", command, "--config", str(path), "--no-mark", "--json"]) == 0
    results = {item["provider"]: item for item in json.loads(capsys.readouterr().out)["results"]}
    assert results["openrouter"]["model_available"] is True
    assert results["other"]["status"] == "error"
    assert results["other"]["error"] == "Response exceeds 65536 byte limit."


def write_valid_config(path: Path) -> Path:
    path.write_text(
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
""".lstrip(),
        encoding="utf-8",
    )
    return path


def test_config_path_shows_resolved_and_source(tmp_path, monkeypatch, capsys):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: tmp_path / "global" / "config.toml")
    cfg = write_valid_config(cwd / "config.toml")

    code = main(["config", "path", "--repo", str(tmp_path / "repo")])
    out = capsys.readouterr().out

    assert code == 0
    assert f"resolved: {cfg.resolve()} (source=local)" in out
    assert "global:" in out


def test_config_path_explicit_source(tmp_path, monkeypatch, capsys):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: tmp_path / "global" / "config.toml")
    cfg = write_valid_config(tmp_path / "custom.toml")

    code = main(["config", "path", "--config", str(cfg)])
    out = capsys.readouterr().out

    assert code == 0
    assert f"resolved: {cfg.resolve()} (source=explicit)" in out
    assert f"explicit: {cfg}" in out


def test_config_validate_valid(tmp_path, capsys):
    cfg = write_valid_config(tmp_path / "config.toml")
    code = main(["config", "validate", "--config", str(cfg)])
    out = capsys.readouterr().out
    assert code == 0
    assert "valid:" in out
    assert "source=explicit" in out


def test_config_validate_invalid_returns_config_error(tmp_path, capsys):
    bad = tmp_path / "bad.toml"
    bad.write_text(
        """
[providers.p]
base_url = "http://x/v1"
model = "m"

[roles.planner]
chain = ["p"]
""".lstrip(),
        encoding="utf-8",
    )
    code = main(["config", "validate", "--config", str(bad)])
    err = capsys.readouterr().err
    assert code == 2
    assert "invalid:" in err
    assert "Required role is missing" in err


def test_config_validate_missing_returns_config_error(tmp_path, capsys):
    missing = tmp_path / "missing.toml"
    code = main(["config", "validate", "--config", str(missing)])
    err = capsys.readouterr().err
    assert code == 2
    assert "invalid:" in err
    assert "Configuration file not found" in err


def test_config_show_masks_nothing_secret_and_reports_source(tmp_path, capsys):
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        """
[providers.cloud]
base_url = "https://api.example.com/v1"
model = "m"
api_key_env = "MY_API_KEY"
timeout = 30

[roles.planner]
chain = ["cloud"]

[roles.coder]
chain = ["cloud"]

[agent]
cooldown_seconds = 60
""".lstrip(),
        encoding="utf-8",
    )
    code = main(["config", "show", "--config", str(cfg)])
    out = capsys.readouterr().out
    assert code == 0
    assert "Effective configuration" in out
    assert "source=explicit" in out
    assert "MY_API_KEY" in out  # env var reference name is shown
    assert "sk-" not in out


def test_config_show_json(tmp_path, capsys):
    cfg = write_valid_config(tmp_path / "config.toml")
    code = main(["config", "show", "--config", str(cfg), "--json"])
    out = capsys.readouterr().out
    assert code == 0
    payload = json.loads(out)
    assert payload["source"] == "explicit"
    assert payload["path"] == str(cfg.resolve())
    assert payload["config"]["providers"]["ollama"]["model"] == "qwen"
    assert payload["config"]["agent"]["cooldown_seconds"] == 60


def test_config_init_creates_default_in_cwd(tmp_path, monkeypatch, capsys):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    code = main(["config", "init"])
    out = capsys.readouterr().out
    target = cwd / "config.toml"
    assert code == 0
    assert f"created: {target.resolve()}" in out
    assert target.is_file()
    assert main(["config", "validate", "--config", str(target)]) == 0


def test_config_init_refuses_overwrite_without_force(tmp_path, capsys):
    target = tmp_path / "config.toml"
    target.write_text("x", encoding="utf-8")
    code = main(["config", "init", "--path", str(target)])
    err = capsys.readouterr().err
    assert code == 2
    assert "use --force to overwrite" in err
    assert target.read_text(encoding="utf-8") == "x"


def test_config_init_force_overwrites(tmp_path, capsys):
    target = tmp_path / "config.toml"
    target.write_text("x", encoding="utf-8")
    code = main(["config", "init", "--path", str(target), "--force"])
    out = capsys.readouterr().out
    assert code == 0
    assert "created:" in out
    assert "[providers." in target.read_text(encoding="utf-8")


def test_config_init_repo_target(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    code = main(["config", "init", "--repo", str(repo)])
    out = capsys.readouterr().out
    target = repo / "config.toml"
    assert code == 0
    assert target.resolve().as_posix() in Path(out.strip().split()[-1]).resolve().as_posix()
    assert target.is_file()


def test_config_init_global_target(tmp_path, monkeypatch, capsys):
    import forgepath.cli._config as cli_config_mod

    global_path = tmp_path / "global" / "forgepath" / "config.toml"
    monkeypatch.setattr(config_mod, "get_global_config_path", lambda: global_path)
    monkeypatch.setattr(cli_config_mod, "get_global_config_path", lambda: global_path)
    code = main(["config", "init", "--global"])
    out = capsys.readouterr().out
    assert code == 0
    assert global_path.is_file()
    assert str(global_path.resolve()) in out


def test_config_subcommand_dispatch_does_not_break_run_parser_help(capsys):
    # Ensure legacy run parser still builds and can show help for run usage context
    from forgepath.cli._parser import build_parser

    parser = build_parser()
    help_text = parser.format_help()
    assert "prompt" in help_text
    assert "--dry-run" in help_text
