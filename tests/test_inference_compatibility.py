"""Check the OpenAI-compatible contract used by local inference servers."""

import io
import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from coding_agent.cli._providers import _fetch_models, _model_in_list
from coding_agent.core.config import AgentConfig
from coding_agent.core.providers.openai_compat import ProviderEndpoint, post_chat_completion_result
from coding_agent.core.utils import is_allowed_local_url
from coding_agent.core.utils.safe_local_http import model_local_http_options

PROVIDERS = ("llamacpp", "localai", "vllm", "sglang", "ollama")
LIVE_PROVIDERS = (*PROVIDERS, "ollama-local")
EXAMPLE = Path(__file__).resolve().parents[1] / "docs/examples/inference-servers.toml"


def _check_provider(config: AgentConfig, name: str) -> None:
    provider = config.providers[name]
    options = model_local_http_options(provider.base_url, config.lan_allowlist)
    assert is_allowed_local_url(provider.base_url, **options), (
        f"{name} must use a permitted local or LAN address for this check"
    )
    api_key = os.environ.get(provider.api_key_env, "") if provider.api_key_env else ""
    assert api_key or not provider.api_key_env, f"Missing environment variable {provider.api_key_env}"

    models, error = _fetch_models(
        provider.base_url, api_key, provider.timeout, lan_allowlist=config.lan_allowlist,
    )
    assert models is not None, f"{name} /models failed: {error}"
    assert _model_in_list(provider.model, models), f"{name} /models does not list {provider.model!r}"

    endpoint = ProviderEndpoint(
        name=provider.name,
        base_url=provider.base_url,
        model=provider.model,
        timeout=provider.timeout,
        lan_allowlist=config.lan_allowlist,
    )
    result = post_chat_completion_result(
        endpoint, api_key or "ollama",
        system_prompt="Keep your answer short.",
        user_prompt="Reply with the word OK.",
        temperature=0.0,
    )
    assert result.raw is not None
    message = result.raw["choices"][0]["message"]
    content = message.get("content")
    assert isinstance(content, str) and content.strip(), f"{name} returned no chat message text"
    assert result.content == content


@pytest.mark.parametrize("name", PROVIDERS)
def test_inference_example_contract(name, monkeypatch):
    config = AgentConfig.load(EXAMPLE)
    provider = config.providers[name]

    responses = [
        {"data": [{"id": provider.model}]},
        {"choices": [{"message": {"content": "OK"}}]},
    ]
    replies = []
    for response in responses:
        reply = io.BytesIO(json.dumps(response).encode())
        reply.status = 200
        reply.headers = {"Content-Type": "application/json"}
        replies.append(reply)
    opener = Mock(side_effect=replies)
    monkeypatch.setattr("coding_agent.core.utils.safe_local_http._opener.open", opener)

    _check_provider(config, name)

    models, chat = [call.args[0] for call in opener.call_args_list]
    assert (models.get_method(), models.full_url) == ("GET", f"{provider.base_url}/models")
    assert (chat.get_method(), chat.full_url) == ("POST", f"{provider.base_url}/chat/completions")
    payload = json.loads(chat.data)
    assert payload["model"] == provider.model
    assert payload["stream"] is False
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]


@pytest.fixture(scope="module")
def inference_config():
    path = os.environ.get("CODING_AGENT_INFERENCE_CONFIG")
    if not path:
        pytest.skip("Set CODING_AGENT_INFERENCE_CONFIG to run live inference checks")
    config = AgentConfig.load(Path(path).expanduser())
    if not any(name in config.providers for name in LIVE_PROVIDERS):
        pytest.fail("Define at least one of these providers: " + ", ".join(LIVE_PROVIDERS))
    return config


@pytest.mark.parametrize("name", LIVE_PROVIDERS)
def test_live_inference_server(inference_config, name):
    if name not in inference_config.providers:
        pytest.skip(f"{name} is not configured for this run")
    _check_provider(inference_config, name)
