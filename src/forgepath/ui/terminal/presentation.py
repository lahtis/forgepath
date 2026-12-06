from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from rich.text import Text

from forgepath.core.redaction import scrub_secret_text

from .trace import TraceSnapshot

PROVIDER_COLUMNS = (
    "Provider",
    "Calls",
    "Errors",
    "Failovers",
    "HTTP 429",
    "Quota",
    "P95 ms",
    "Tokens",
)


def label(value: object) -> str:
    if not isinstance(value, (str, int, float)):
        return "–"
    safe = scrub_secret_text(str(value))
    return "".join(char if char.isprintable() else "�" for char in safe)


def summary(path: Path, snapshot: TraceSnapshot) -> Text:
    report = snapshot.report
    result = Text("Trace activity\n", style="bold")
    result.append(f"{label(str(path))}\n", style="dim")
    if snapshot.clipped:
        result.append("Window: last 512 KiB\n", style="dim")
    if not snapshot.records:
        result.append("No complete trace records.\n")
    result.append(f"\nRequests: {report['requests']}    Model calls: {report['call_records']}\n")
    outcomes = report["outcomes"]
    result.append(
        f"Errors: {outcomes.get('error', 0)}    Failovers: {outcomes.get('failover', 0)}\n"
    )
    for metric, title in (("latency", "Latency"), ("ttft", "TTFT")):
        stats = report[metric]
        result.append(
            f"{title} (ms): avg {label(stats['avg_ms'])}    p95 {label(stats['p95_ms'])}\n"
        )
    if report["ttft"]["count"]:
        result.append("TTFT can use total latency for non-streaming calls.\n", style="dim")
    tokens = report["tokens"]
    result.append(
        f"Tokens: {label(tokens['total_tokens'])}    Input: {label(tokens['input_tokens'])}    Output: {label(tokens['output_tokens'])}"
    )
    return result


def provider_rows(report: dict[str, Any]) -> Iterator[tuple[str, ...]]:
    for provider, stats in report["by_provider"].items():
        yield tuple(
            label(value)
            for value in (
                provider,
                stats["calls"],
                stats["errors"],
                stats["failovers"],
                stats["http_429"],
                stats["quota_errors"],
                stats["latency"]["p95_ms"],
                stats["tokens"]["total_tokens"],
            )
        )
