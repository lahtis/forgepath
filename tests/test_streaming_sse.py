from __future__ import annotations

from forgepath.core.providers.openai_compat import _iter_sse_events


def test_iter_sse_events_parses_data_lines():
    lines = [
        b': keepalive\n',
        b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n',
        b'\n',
        b'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":"stop"}],"usage":{"total_tokens":3}}\n',
        b'data: [DONE]\n',
    ]
    events = list(_iter_sse_events(lines))
    assert events[0]["choices"][0]["delta"]["content"] == "Hel"
    assert events[1]["choices"][0]["delta"]["content"] == "lo"
    assert len(events) == 2
