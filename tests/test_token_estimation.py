from __future__ import annotations

import json
from pathlib import Path

from forgepath.core import token_estimation as te


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "token_estimation_samples.json"


def _load_samples() -> list[dict[str, str]]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["samples"], "token estimation samples fixture must not be empty"
    return data["samples"]


def _measured_tokens(text: str, model: str = "gpt-4o") -> int | None:
    """Return tokenizer-measured count when a local tokenizer is available."""
    enc = te._get_tiktoken_encoding(model)
    if enc is None:
        return None
    return len(enc.encode(text, disallowed_special=()))


def test_local_samples_have_conservative_heuristic_estimates(monkeypatch):
    # Force heuristic path so the test is stable without tiktoken installed.
    if hasattr(te._get_tiktoken_encoding, "cache_clear"):
        te._get_tiktoken_encoding.cache_clear()
    monkeypatch.setattr(te, "_get_tiktoken_encoding", lambda _model=None: None)
    for sample in _load_samples():
        text = sample["text"]
        estimate = te.estimate_text_tokens(text, model="qwen2.5-coder:7b", provider="ollama")
        assert estimate >= 1
        # Conservative bounds: never absurdly low or absurdly high.
        assert estimate >= max(1, len(text) // 6)
        assert estimate <= max(8, len(text))


def test_heuristic_reserves_margin_for_unknown_models(monkeypatch):
    if hasattr(te._get_tiktoken_encoding, "cache_clear"):
        te._get_tiktoken_encoding.cache_clear()
    monkeypatch.setattr(te, "_get_tiktoken_encoding", lambda _model=None: None)
    for sample in _load_samples():
        text = sample["text"]
        unknown = te.estimate_text_tokens(text, model="", provider="")
        known_openai = te.estimate_text_tokens(text, model="gpt-4o", provider="openai")
        # Unknown models default conservatively and must not estimate lower than a known family.
        assert unknown >= known_openai
        # Safety margin: heuristic should be comfortably above a naive chars/4 guess.
        assert unknown >= max(1, int(len(text) / 4))


def test_estimates_compare_to_measured_tokens_when_tokenizer_available():
    available = _measured_tokens("probe")
    if available is None:
        # No local tokenizer installed; heuristic-path tests above still lock behavior.
        return
    for sample in _load_samples():
        text = sample["text"]
        measured = _measured_tokens(text)
        assert measured is not None and measured >= 1
        # When a tokenizer is available, the estimate uses the measured count.
        estimated = te.estimate_text_tokens(text, model="gpt-4o", provider="openai")
        assert estimated == measured
        # The no-tokenizer heuristic must reserve margin over measured usage.
        heuristic = te._heuristic_estimate(text, model="unknown-model", provider="")
        assert heuristic >= int(measured * 1.0)
        assert heuristic <= int(measured * 2.2)


def test_non_ascii_finnish_text_gets_no_smaller_estimate_than_ascii_equivalent(monkeypatch):
    if hasattr(te._get_tiktoken_encoding, "cache_clear"):
        te._get_tiktoken_encoding.cache_clear()
    monkeypatch.setattr(te, "_get_tiktoken_encoding", lambda _model=None: None)
    ascii_text = "Lisaa kayttajalle nakyva virheilmoitus kun paikallinen malli puuttuu."
    finnish_text = "Lisää käyttäjälle näkyvä virheilmoitus, kun paikallinen malli puuttuu."
    ascii_est = te.estimate_text_tokens(ascii_text, model="", provider="")
    finnish_est = te.estimate_text_tokens(finnish_text, model="", provider="")
    assert finnish_est >= ascii_est
