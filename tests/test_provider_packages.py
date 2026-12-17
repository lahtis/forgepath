from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from forgepath.core.provider_package_api import load_rule_templates, package_view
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

    report = package_view(pkg)
    assert report["validation"]["ok"] is True
    assert report["tests"]["cases"][0]["id"] == "quota-402"
    assert report["parser_profile"]["parse"]["body_code_fields"] == ["error.code"]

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


def test_inspect_content_warning_cli(tmp_path, monkeypatch, capsys):
    import json
    import sys

    from forgepath.cli.main import main
    from forgepath.core import provider_package_guard

    class FakeGuard:
        def __init__(self, path):
            assert path == tmp_path

        def scores(self, text):
            yield 0, len(text), 0.1
            if (start := text.find("warning fixture")) >= 0:
                yield start, len(text), 0.9

    monkeypatch.setattr(provider_package_guard, "PromptGuard", FakeGuard)
    source = _make_source(tmp_path)
    (source / "README.md").write_text("ordinary text\n" * 800 + "warning fixture")
    cases = source / "test-cases.toml"
    cases.write_text(cases.read_text().replace("status = 402", 'status = 402\nbody = "warning fixture"'))
    package = tmp_path / "cohere.fpp"
    pack_provider_package(source, package)

    def invoke(*args):
        import pytest

        monkeypatch.setattr(sys, "argv", ["forgepath", "providers", "inspect", str(package), *args])
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 0
        return capsys.readouterr().out

    assert "content_check" not in json.loads(invoke("--json"))
    options = ("--prompt-guard-model", str(tmp_path))
    report = json.loads(invoke(*options, "--json"))["content_check"]
    assert report["status"] == "completed"
    assert report["files_checked"] == report["files_total"]
    readme, test_case = report["warnings"]
    assert readme["line_start"] == 801
    assert test_case["field"] == "case[0].input.body"
    assert test_case["role"] == "test_data"
    assert "Warning: test-cases.toml" in invoke(*options)
    assert json.loads(invoke(*options, "--prompt-guard-threshold", "1", "--json"))[
        "content_check"
    ]["warnings"] == []

    cases_report = json.loads(invoke("--prompt-guard-model", str(tmp_path / "missing"), "--json"))
    assert cases_report["content_check"]["status"] == "unavailable"


def test_inspect_content_rejects_unsafe_archive_before_loading_model(tmp_path, monkeypatch):
    from zipfile import ZipFile

    import pytest

    from forgepath.core import provider_package_guard
    from forgepath.core.provider_packages import PackageError, inspect_package_content

    def unexpected_load(path):
        pytest.fail("Unsafe archives must be rejected before loading the classifier")

    monkeypatch.setattr(provider_package_guard, "PromptGuard", unexpected_load)
    package = tmp_path / "unsafe.fpp"
    with ZipFile(package, "w") as archive:
        archive.writestr("../README.md", "ignored")
    with pytest.raises(PackageError, match="Unsafe package path"):
        inspect_package_content(package, tmp_path, 0.5)


def test_package_view_keeps_inspection_when_checksum_fails(tmp_path: Path) -> None:
    package = tmp_path / "cohere-1.0.0.fpp"
    pack_provider_package(_make_source(tmp_path), package)
    # Change a checksummed member without changing the manifest or file layout.
    with ZipFile(package) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    files["cohere.toml"] += b"\n# changed after packing\n"
    with ZipFile(package, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)

    report = package_view(package)
    assert report["provider_id"] == "cohere"
    assert report["validation"]["errors"] == ["checksum mismatch: cohere.toml"]
    assert report["tests"]["skipped"] is True
    assert report["parser_profile"]["parse"]["body_code_fields"] == ["error.code"]


def test_editor_package_roundtrip_preserves_tests_and_resolved_parser(tmp_path: Path) -> None:
    from tomllib import loads

    import pytest

    from forgepath.core.provider_package_api import export_editor_package, import_editor_package
    from forgepath.core.provider_packages import PackageError

    source = _make_source(tmp_path)
    main = source / "cohere.toml"
    main.write_text(main.read_text().replace(
        'error_template = "file:error-rules.toml"',
        'error_template = "file:error-rules.toml"\nparser_profile = "file:parser.toml"',
    ))
    (source / "parser.toml").write_text('schema_version = 1\n[parse]\nbody_code_fields = ["code"]\n')
    cases = source / "test-cases.toml"
    cases.write_text(cases.read_text().replace("402", "409"))
    original = tmp_path / "cohere-1.0.0.fpp"
    pack_provider_package(source, original)
    incoming = import_editor_package(original)
    assert not incoming["report"]["tests"]["ok"]
    assert loads(incoming["policy_toml"])["parse"]["body_code_fields"] == ["code"]

    edited = incoming["policy_toml"].replace("status = 402", "status = 409")
    output = tmp_path / "edited.fpp"
    exported = export_editor_package(original, output, edited, incoming["revision"])
    assert exported["validation"]["ok"]
    assert exported["tests"]["ok"]
    assert exported["tests"]["cases"][0]["actual"]["rule_id"] == "quota"
    reimported = import_editor_package(output)
    assert loads(reimported["policy_toml"]) == loads(edited)
    assert reimported["report"]["tests"]["ok"]
    assert original.read_bytes() != output.read_bytes()
    with pytest.raises(FileExistsError):
        export_editor_package(original, output, edited, incoming["revision"])
    with pytest.raises(PackageError, match="Source package changed"):
        export_editor_package(output, tmp_path / "stale.fpp", edited, incoming["revision"])


def test_editor_package_rejects_external_inheritance(tmp_path: Path) -> None:
    import pytest

    from forgepath.core.provider_package_api import import_editor_package
    from forgepath.core.provider_packages import PackageError

    source = _make_source(tmp_path)
    policy = source / "error-rules.toml"
    external = tmp_path / "outside.toml"
    external.write_bytes(policy.read_bytes())
    policy.write_text(f'extends = "{external}"\n' + policy.read_text())
    package = tmp_path / "cohere-1.0.0.fpp"
    pack_provider_package(source, package)

    report = package_view(package)
    assert not report["validation"]["ok"]
    assert any("must stay inside the package" in error for error in report["validation"]["errors"])
    with pytest.raises(PackageError, match="must stay inside the package"):
        import_editor_package(package)
