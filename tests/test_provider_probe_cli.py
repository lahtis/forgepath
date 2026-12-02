import json
from types import SimpleNamespace

from forgepath.cli import main


def _cfg():
    return SimpleNamespace(model_lan_allowlist=(), state_db_path=None)


def _registry():
    return SimpleNamespace(
        source="builtin",
        providers=(
            {
                "id": "ovhcloud-catalog",
                "name": "OVHcloud Catalog",
                "kind": "catalog_list",
                "forgepath_status": "experimental",
                "verified": True,
                "docs": {"official": "https://example.com"},
                "api": {"catalog_url": "https://example.com/catalog", "auth": {"type": "none"}},
                "capabilities": {"models_list": True, "chat_completions": False, "chat_probe": False, "catalog": True},
                "limits": {"forgepath_limit_file": False, "declared": {"api_rpm": 400}},
            },
        ),
    )


def test_providers_probe_registry_file_and_draft_export(tmp_path, monkeypatch, capsys):
    reg_file = tmp_path / "reg.json"
    reg_file.write_text(json.dumps({
        "schema_version": 1,
        "providers": [{
            "id": "x",
            "name": "X",
            "forgepath_status": "experimental",
            "verified": False,
            "kind": "catalog_list",
            "docs": {"official": "https://example.com"},
            "api": {"catalog_url": "https://example.com/catalog", "auth": {"type": "none"}},
            "capabilities": {"models_list": True, "chat_completions": False, "chat_probe": False, "catalog": True},
            "limits": {"forgepath_limit_file": False, "declared": {}}
        }]
    }), encoding="utf-8")

    monkeypatch.setattr("forgepath.cli._providers._resolve", lambda args: SimpleNamespace(path=tmp_path / "cfg.toml"))
    monkeypatch.setattr("forgepath.cli._providers.AgentConfig.load", lambda path: _cfg())

    def fake_probe_registry(registry, *, provider_ids=None, options=None):
        return {"schema_version": 1, "source": str(registry.source), "count": 1, "results": [
            {"id": "x", "kind": "catalog_list", "ok": True, "catalog": {"ok": True, "model_count": 1, "models_sample": ["m1"]}, "chat": {"ok": None, "skipped": True, "reason": "not_applicable"}}
        ]}

    from forgepath.core.provider_registry import validate_registry_data
    monkeypatch.setattr("forgepath.core.provider_registry.load_registry_data", lambda p: validate_registry_data(json.loads(reg_file.read_text()), source=str(p)))
    monkeypatch.setattr("forgepath.core.provider_probe.probe_registry", fake_probe_registry)

    draft_dir = tmp_path / "drafts"
    rc = main(["providers", "probe", "--registry", "file", "--registry-file", str(reg_file), "--json", "--export-limit-draft", str(draft_dir)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["count"] == 1
    draft = json.loads((draft_dir / "x.json").read_text())
    assert draft["draft"] is True
    assert draft["verified"] is False
    assert draft["tiers"]["default"]["rpm"] is None
    assert draft["tiers"]["default"]["rpd"] is None
