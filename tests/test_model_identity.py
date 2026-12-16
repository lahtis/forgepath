from forgepath.core.model_identity import adapter_for, resolve_model_identity
from forgepath.core.providers.openai_compat import ProviderEndpoint


def test_openai_compatible_identity_uses_response_metadata() -> None:
    ep = ProviderEndpoint(name="openai", base_url="https://api.openai.com/v1", model="gpt-4o-mini")
    ident = resolve_model_identity(ep, response_model="gpt-4o-mini-2026-01-01", system_fingerprint="fp_123")
    assert ident.provider_type == "openai-compatible"
    assert ident.requested_model == "gpt-4o-mini"
    assert ident.response_model == "gpt-4o-mini-2026-01-01"
    assert ident.system_fingerprint == "fp_123"
    assert ident.identity_key == "fingerprint:fp_123"


def test_azure_identity_extracts_deployment_and_api_version() -> None:
    ep = ProviderEndpoint(
        name="azure",
        base_url="https://example.openai.azure.com/openai/deployments/my-deploy/chat/completions?api-version=2024-10-21",
        model="gpt-4o",
        provider_type="azure-openai",
    )
    ident = resolve_model_identity(ep, response_model="gpt-4o-2024-11-20")
    assert ident.provider_type == "azure-openai"
    assert ident.deployment_id == "my-deploy"
    assert ident.api_version == "2024-10-21"
    assert ident.identity_key == "response:gpt-4o-2024-11-20|my-deploy|2024-10-21"


def test_ollama_adapter_selected_for_ollama_endpoint() -> None:
    ep = ProviderEndpoint(name="ollama", base_url="http://127.0.0.1:11434/v1", model="qwen2.5-coder:14b")
    assert adapter_for(ep).provider_type == "ollama"
    ident = resolve_model_identity(ep, model_digest="sha256:abc", response_model="qwen2.5-coder:14b")
    assert ident.model_digest == "sha256:abc"
    assert ident.identity_key == "digest:sha256:abc"


def test_unknown_provider_falls_back_to_openai_compatible() -> None:
    ep = ProviderEndpoint(name="lmstudio", base_url="http://127.0.0.1:1234/v1", model="local-model")
    ident = resolve_model_identity(ep, response_model="local-model")
    assert ident.provider_type == "openai-compatible"
    assert ident.identity_key == "response:local-model"


def test_openai_compatible_fixture_fields_only() -> None:
    # Representative OpenAI-compatible local engine response shape (LM Studio/llama.cpp/vLLM style).
    ep = ProviderEndpoint(name="lm-studio", base_url="http://127.0.0.1:1234/v1", model="local-model")
    ident = resolve_model_identity(ep, response_model="local-model", system_fingerprint=None)
    assert ident.provider_type == "openai-compatible"
    assert ident.model_digest == ""
    assert ident.response_model == "local-model"
    assert ident.system_fingerprint == ""
    assert ident.identity_key == "response:local-model"


def test_vllm_like_fixture_system_fingerprint() -> None:
    # Representative shape: model + system_fingerprint present.
    ep = ProviderEndpoint(name="vllm", base_url="http://127.0.0.1:8000/v1", model="Qwen/Qwen2.5-Coder-7B-Instruct")
    ident = resolve_model_identity(ep, response_model="Qwen/Qwen2.5-Coder-7B-Instruct", system_fingerprint="vllm-abc123")
    assert ident.provider_type == "openai-compatible"
    assert ident.identity_key == "fingerprint:vllm-abc123"


def test_ollama_fixture_prefers_digest_over_fingerprint() -> None:
    ep = ProviderEndpoint(name="ollama", base_url="http://127.0.0.1:11434/v1", model="qwen2.5-coder:14b")
    ident = resolve_model_identity(ep, response_model="qwen2.5-coder:14b", system_fingerprint="fp1", model_digest="sha256:deadbeef")
    assert ident.provider_type == "ollama"
    assert ident.identity_key == "digest:sha256:deadbeef"


def test_config_source_deployment_and_api_version_override_url() -> None:
    ep = ProviderEndpoint(
        name="azure",
        base_url="https://example.openai.azure.com/openai/deployments/url-deploy/chat/completions?api-version=2024-01-01",
        model="gpt-4o",
        provider_type="azure-openai",
        deployment_id="config-deploy",
        api_version="2025-01-01",
    )
    ident = resolve_model_identity(ep, response_model="gpt-4o-2024-11-20")
    assert ident.deployment_id == "config-deploy"
    assert ident.api_version == "2025-01-01"
    assert "config.deployment_id" in ident.source
    assert "config.api_version" in ident.source


def test_openai_fixture_model_and_fingerprint() -> None:
    # Representative OpenAI cloud response fields.
    ep = ProviderEndpoint(name="openai", base_url="https://api.openai.com/v1", model="gpt-4.1-mini")
    ident = resolve_model_identity(ep, response_model="gpt-4.1-mini-2025-04-14", system_fingerprint="fp_openai_123")
    assert ident.provider_type == "openai-compatible"
    assert ident.identity_key == "fingerprint:fp_openai_123"


def test_bedrock_fixture_uses_model_id_when_present() -> None:
    # Representative Bedrock-like metadata shape (best-effort, no live assumption).
    ep = ProviderEndpoint(name="bedrock-proxy", base_url="https://bedrock-runtime.us-east-1.amazonaws.com", model="anthropic.claude-3-5-sonnet")
    ident = resolve_model_identity(ep, raw={"modelId": "anthropic.claude-3-5-sonnet-20241022-v2:0"})
    assert ident.provider_type == "bedrock"
    assert ident.response_model == "anthropic.claude-3-5-sonnet-20241022-v2:0"
    assert ident.identity_key == "response:anthropic.claude-3-5-sonnet-20241022-v2:0"
