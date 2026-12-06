"""Check the OpenAI-compatible contract used by local inference servers."""

import io
import json
import os
from pathlib import Path
from unittest.mock import Mock

import pytest

from forgepath.cli._providers import _fetch_models, _model_in_list
from forgepath.core.config import AgentConfig
from forgepath.core.providers.openai_compat import ProviderEndpoint, post_chat_completion_result
from forgepath.core.utils import is_allowed_local_url
from forgepath.core.utils.env import get_env
from forgepath.core.utils.safe_local_http import model_local_http_options

EXAMPLE_PROVIDERS = ("llamacpp", "localai", "vllm", "sglang", "ollama")
EXAMPLE = Path(__file__).resolve().parents[1] / "docs/examples/inference-servers.toml"


def _is_local_provider(config: AgentConfig, name: str) -> bool:
    url = config.providers[name].base_url
    return is_allowed_local_url(url, **model_local_http_options(url, config.lan_allowlist))


def _check_provider(config: AgentConfig, name: str) -> None:
    assert _is_local_provider(config, name), (
        f"{name} must use a permitted local or LAN address for this check"
    )
    provider = config.providers[name]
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


@pytest.mark.parametrize("name", EXAMPLE_PROVIDERS)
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
    monkeypatch.setattr("forgepath.core.utils.safe_local_http._opener.open", opener)

    _check_provider(config, name)

    models, chat = [call.args[0] for call in opener.call_args_list]
    assert (models.get_method(), models.full_url) == ("GET", f"{provider.base_url}/models")
    assert (chat.get_method(), chat.full_url) == ("POST", f"{provider.base_url}/chat/completions")
    payload = json.loads(chat.data)
    assert payload["model"] == provider.model
    assert payload["stream"] is False
    assert [message["role"] for message in payload["messages"]] == ["system", "user"]


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "live_config" not in metafunc.fixturenames:
        return
    parameters = ("live_config", "provider_name")
    path = get_env("FORGEPATH_INFERENCE_CONFIG")
    if not path:
        skip = pytest.mark.skip(reason="Set FORGEPATH_INFERENCE_CONFIG to run live inference checks")
        metafunc.parametrize(parameters, [pytest.param(None, None, marks=skip, id="disabled")])
        return

    try:
        config = AgentConfig.load(Path(path).expanduser())
    except (OSError, ValueError) as exc:
        error = ValueError(f"Cannot load FORGEPATH_INFERENCE_CONFIG={path!r}: {exc}")
        metafunc.parametrize(parameters, [pytest.param(error, None, id="invalid-config")])
        return
    providers = [
        pytest.param(config, name, id=name)
        for name in config.providers
        if _is_local_provider(config, name)
    ]
    metafunc.parametrize(parameters, providers or [pytest.param(config, None, id="no-local-providers")])


def test_live_inference_server(
    live_config: AgentConfig | ValueError,
    provider_name: str | None,
) -> None:
    if isinstance(live_config, ValueError):
        pytest.fail(str(live_config), pytrace=False)
    assert provider_name is not None, (
        "Define at least one provider with a permitted local or LAN base_url "
        "in FORGEPATH_INFERENCE_CONFIG"
    )
    _check_provider(live_config, provider_name)

def test_openai_compat_extra_body_merge_and_reserved_keys(monkeypatch):
    from forgepath.core.utils.safe_http_common import JSONPostResponse

    captured = {}

    def fake_post(url, payload, *, api_key, timeout, allowed_local_ports=None, lan_allowlist=()):
        captured["url"] = url
        captured["payload"] = json.loads(json.dumps(payload))
        return JSONPostResponse(
            data={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}},
            http_status=200,
            rate_limit_headers={},
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post)

    ep = ProviderEndpoint(
        name="venice",
        base_url="https://api.venice.ai/api/v1",
        model="qwen3-coder",
        extra_body={
            "venice_parameters": {"include_venice_system_prompt": False},
            "model": "EVIL",
            "messages": [{"role": "user", "content": "EVIL"}],
            "stream": True,
            "top_k": 40,
        },
    )
    result = post_chat_completion_result(ep, "k", system_prompt="sys", user_prompt="hi", temperature=0.2)
    assert result.content == "ok"
    payload = captured["payload"]
    assert payload["model"] == "qwen3-coder"
    assert payload["stream"] is False
    assert [m["role"] for m in payload["messages"]] == ["system", "user"]
    assert payload["temperature"] == 0.2
    assert payload["venice_parameters"] == {"include_venice_system_prompt": False}
    assert payload["top_k"] == 40


@pytest.mark.parametrize("num_ctx", [8192, 12288])
def test_ollama_chat_uses_configured_context_and_maps_response(monkeypatch, num_ctx):
    from forgepath.core.router import ModelRouter
    from forgepath.core.utils.safe_http_common import JSONPostResponse

    config = AgentConfig.from_dict({
        "providers": {"ollama": {
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "fixture",
            "num_ctx": num_ctx,
            "extra_body": {"response_format": {"type": "json_object"}, "max_tokens": 64},
        }},
        "roles": {"planner": ["ollama"], "coder": ["ollama"]},
    })
    assert config.providers["ollama"].to_dict()["num_ctx"] == num_ctx
    endpoint = ModelRouter.from_config(config).role_chains["coder"][0]
    assert endpoint.max_ctx == num_ctx

    def fake_post(url, payload, **kwargs):
        assert url == "http://127.0.0.1:11434/api/chat"
        assert payload["options"] == {"num_ctx": num_ctx, "num_predict": 64, "temperature": 0.1}
        assert payload["format"] == "json"
        assert payload["stream"] is False
        return JSONPostResponse(
            data={
                "message": {"content": '{"edits":[]}'},
                "done_reason": "length",
                "prompt_eval_count": 24,
                "eval_count": 64,
            },
            http_status=200,
            rate_limit_headers={},
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", fake_post)
    result = post_chat_completion_result(endpoint, "", system_prompt="sys", user_prompt="hi")
    assert result.content == '{"edits":[]}'
    assert result.finish_reason == "length"
    assert result.usage == {"prompt_tokens": 24, "completion_tokens": 64}


@pytest.mark.parametrize("value", ["8192", 0, True])
def test_invalid_ollama_context_size_is_rejected(value):
    with pytest.raises(ValueError, match=r"providers\.ollama\.num_ctx must be a positive integer"):
        AgentConfig.from_dict({"providers": {"ollama": {
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "fixture",
            "num_ctx": value,
        }}})
