from __future__ import annotations

from pathlib import Path

from forgepath.core.provider_package_api import load_rule_templates
from forgepath.core.provider_packages import (
    export_provider_package,
    inspect_package,
    install_provider_package,
    list_installed_packages,
    pack_provider_package,
    remove_provider_package,
    rollback_provider_package,
    run_package_tests,
    validate_package,
)


def _make_source(tmp_path: Path, version: str = "1.0.0") -> Path:
    src = tmp_path / f"src-{version}"
    src.mkdir()
    (src / "cohere.toml").write_text(
        f"""[package]
id = "cohere"
version = "{version}"
name = "Cohere"

[template_selection]
error_template = "file:error-rules.toml"
test_cases = "file:test-cases.toml"

[provider]
base_url = "https://api.cohere.com/v2"
api_key_env = "COHERE_API_KEY"
""",
        encoding="utf-8",
    )
    (src / "error-rules.toml").write_text(
        """schema_version = 1
kind = "cohere"

[parse]
body_code_fields = ["error.code"]

[[rule]]
id = "quota"
when = { status = 402 }
code = "QUOTA_EXCEEDED"

[fallback]
code = "UNKNOWN_ERROR"

[policy.QUOTA_EXCEEDED]
temporary = false
cooldown = "max"
retry_after = "ignore"

[policy.UNKNOWN_ERROR]
temporary = false
cooldown = "none"
""",
        encoding="utf-8",
    )
    (src / "test-cases.toml").write_text(
        """[[case]]
id = "quota-402"
[case.input]
status = 402
[case.expect]
code = "QUOTA_EXCEEDED"
""",
        encoding="utf-8",
    )
    return src


def test_pack_inspect_validate_test_install_export_rollback_remove(tmp_path: Path) -> None:
    src = _make_source(tmp_path, "1.0.0")
    pkg = tmp_path / "cohere-1.0.0.fpp"
    packed = pack_provider_package(src, pkg)
    assert packed["ok"] is True

    manifest = inspect_package(pkg)
    assert manifest.provider_id == "cohere"
    assert manifest.version == "1.0.0"

    validation = validate_package(pkg)
    assert validation["ok"] is True
    assert validation["errors"] == []

    tests = run_package_tests(pkg)
    assert tests["ok"] is True
    assert tests["cases"][0]["ok"] is True

    config_dir = tmp_path / "cfg"
    installed = install_provider_package(pkg, config_dir=config_dir)
    assert installed["ok"] is True
    assert (config_dir / "providers" / "cohere" / "cohere.toml").exists()

    listed = list_installed_packages(config_dir=config_dir)
    assert listed[0]["provider_id"] == "cohere"
    assert listed[0]["version"] == "1.0.0"

    exported = tmp_path / "exported.fpp"
    result = export_provider_package("cohere", exported, config_dir=config_dir)
    assert result["ok"] is True
    assert exported.exists()

    # update + rollback
    src2 = _make_source(tmp_path, "1.0.1")
    pkg2 = tmp_path / "cohere-1.0.1.fpp"
    pack_provider_package(src2, pkg2)
    install_provider_package(pkg2, config_dir=config_dir)
    rolled = rollback_provider_package("cohere", config_dir=config_dir)
    assert rolled["ok"] is True
    text = (config_dir / "providers" / "cohere" / "cohere.toml").read_text(encoding="utf-8")
    assert 'version = "1.0.0"' in text

    removed = remove_provider_package("cohere", config_dir=config_dir)
    assert removed["ok"] is True
    assert not (config_dir / "providers" / "cohere").exists()


def test_rule_templates_catalog() -> None:
    data = load_rule_templates()
    assert data["schema_version"] == 1
    ids = [item["id"] for item in data["templates"]]
    assert "http" in ids
    assert "provider_code_set" in ids


def test_parser_profile_view_summarizes_config() -> None:
    from forgepath.core.provider_package_api import parser_profile_view

    view = parser_profile_view({
        "template_selection": {"error_template": "builtin:openai-compatible", "parser_profile": "file:parser.toml"},
        "error_policy": {"parse": {"body_error_path": ["error"]}},
        "error_rules": {"rules": [{"id": "x"}, {"id": "y"}]},
    })
    assert view["template_selection"]["parser_profile"] == "file:parser.toml"
    assert view["parse"]["body_error_path"] == ["error"]
    assert view["error_rule_count"] == 2
    assert view["has_error_rules"] is True
