import os
import stat
from pathlib import Path

import pytest

from forgepath.core.config import (
    AgentConfig,
    is_safe_dotenv_path,
    load_dotenv_file,
    load_dotenv_for_config,
    load_global_dotenv,
    reload_global_dotenv_if_changed,
)


def _base_config(home: Path) -> dict:
    return {
        "providers": {"p": {"base_url": "http://localhost/v1", "model": "m"}},
        "roles": {"planner": {"chain": ["p"]}, "coder": {"chain": ["p"]}},
        "agent": {},
    }


def test_load_dotenv_file_does_not_override_existing_env(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("A=from_file\nB=from_file\n", encoding="utf-8")
    monkeypatch.setenv("A", "from_env")
    monkeypatch.delenv("B", raising=False)
    loaded = load_dotenv_file(env_file, override=False)
    assert os.environ["A"] == "from_env"
    assert os.environ["B"] == "from_file"
    assert loaded["B"] == "from_file"
    assert "A" not in loaded


def test_load_dotenv_file_permission_warning(tmp_path, monkeypatch, capsys):
    env_file = tmp_path / ".env"
    env_file.write_text("SECRET=value\n", encoding="utf-8")
    os.chmod(env_file, 0o644)
    monkeypatch.delenv("SECRET", raising=False)
    load_dotenv_file(env_file)
    err = capsys.readouterr().err
    assert "permissive permissions" in err.lower()
    assert "SECRET=value" not in err
    assert os.environ.get("SECRET") == "value"


def test_is_safe_dotenv_path_rejects_git_repo(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    (home / "repo").mkdir()
    (home / "repo" / ".git").mkdir()
    env_file = home / "repo" / ".env"
    env_file.write_text("A=1\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    assert is_safe_dotenv_path(env_file) is False


def test_load_global_dotenv_ignores_unsafe_path(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    (home / "repo").mkdir()
    (home / "repo" / ".git").mkdir()
    env_file = home / "repo" / ".env"
    env_file.write_text("SHOULD_NOT_LOAD=1\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("SHOULD_NOT_LOAD", raising=False)
    loaded = load_global_dotenv(path=env_file)
    assert loaded is None
    assert "SHOULD_NOT_LOAD" not in os.environ
    assert "Ignoring dotenv path" in capsys.readouterr().err


def test_agent_config_load_dotenv_controls_loading(tmp_path, monkeypatch):
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "forgepath"
    cfg_dir.mkdir(parents=True)
    env_file = cfg_dir / ".env"
    env_file.write_text("CFG_SECRET=from_dotenv\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv("CFG_SECRET", raising=False)

    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        """
[providers.p]
base_url = "http://localhost/v1"
model = "m"

[roles.planner]
chain = ["p"]

[roles.coder]
chain = ["p"]

[agent]
load_dotenv = false
""".strip()
        + "\n",
        encoding="utf-8",
    )
    # Clear dotenv state so test is deterministic
    from forgepath.core import config as config_mod
    config_mod._DOTENV_STATE["path"] = None
    config_mod._DOTENV_STATE["mtime_ns"] = None
    config_mod._DOTENV_STATE["loaded_keys"] = set()
    AgentConfig.load(cfg_path)
    assert "CFG_SECRET" not in os.environ


def test_reload_global_dotenv_only_overrides_managed_keys(tmp_path, monkeypatch):
    home = tmp_path / "home"
    cfg_dir = home / ".config" / "forgepath"
    cfg_dir.mkdir(parents=True)
    env_file = cfg_dir / ".env"
    env_file.write_text("MANAGED=one\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("SHELL_ONLY", "keep")
    monkeypatch.delenv("MANAGED", raising=False)

    from forgepath.core import config as config_mod
    config_mod._DOTENV_STATE["path"] = None
    config_mod._DOTENV_STATE["mtime_ns"] = None
    config_mod._DOTENV_STATE["loaded_keys"] = set()

    load_global_dotenv(path=env_file)
    assert os.environ["MANAGED"] == "one"

    env_file.write_text("MANAGED=two\nSHELL_ONLY=override_attempt\n", encoding="utf-8")
    # ensure mtime changes
    os.utime(env_file, (env_file.stat().st_atime + 5, env_file.stat().st_mtime + 5))
    reload_global_dotenv_if_changed(path=env_file, override=True)
    assert os.environ["MANAGED"] == "two"
    assert os.environ["SHELL_ONLY"] == "keep"
