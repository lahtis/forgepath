
from forgepath.core.provider_registry import (
    ProviderRegistryError,
    load_builtin_registry,
    validate_registry_data,
)


def test_builtin_registry_loads_and_has_unique_ids():
    reg = load_builtin_registry()
    ids = reg.ids()
    assert reg.schema_version == 1
    assert len(ids) == len(set(ids))
    assert "gemini" in ids
    assert "ovhcloud-catalog" in ids


def test_registry_validation_rejects_duplicate_ids():
    data = {
        "schema_version": 1,
        "providers": [
            {
                "id": "dup",
                "name": "Dup",
                "forgepath_status": "experimental",
                "verified": False,
                "kind": "openai_compatible",
                "docs": {"official": "https://example.com"},
                "api": {
                    "base_url": "https://api.example.com/v1",
                    "models_path": "/models",
                    "chat_path": "/chat/completions",
                    "auth": {"type": "none"},
                },
                "capabilities": {"models_list": True, "chat_completions": True, "chat_probe": False},
                "limits": {"forgepath_limit_file": False},
            },
            {
                "id": "dup",
                "name": "Dup2",
                "forgepath_status": "experimental",
                "verified": False,
                "kind": "openai_compatible",
                "docs": {"official": "https://example.com"},
                "api": {
                    "base_url": "https://api.example.com/v1",
                    "models_path": "/models",
                    "chat_path": "/chat/completions",
                    "auth": {"type": "none"},
                },
                "capabilities": {"models_list": True, "chat_completions": True, "chat_probe": False},
                "limits": {"forgepath_limit_file": False},
            },
        ],
    }
    try:
        validate_registry_data(data)
    except ProviderRegistryError as e:
        assert "duplicate provider id" in str(e)
    else:
        raise AssertionError("expected ProviderRegistryError")


def test_registry_validation_rejects_bad_kind():
    data = {
        "schema_version": 1,
        "providers": [
            {
                "id": "x",
                "name": "X",
                "forgepath_status": "experimental",
                "verified": False,
                "kind": "mystery",
                "docs": {"official": "https://example.com"},
                "api": {"auth": {"type": "none"}},
                "capabilities": {"models_list": True, "chat_completions": False, "chat_probe": False},
                "limits": {"forgepath_limit_file": False},
            }
        ],
    }
    try:
        validate_registry_data(data)
    except ProviderRegistryError as e:
        assert "invalid kind" in str(e)
    else:
        raise AssertionError("expected ProviderRegistryError")
