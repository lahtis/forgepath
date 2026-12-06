from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from itertools import islice
from math import ceil, isfinite
from pathlib import Path
from typing import Any

from rich import box
from rich.columns import Columns
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from forgepath.core.redaction import scrub_secret_text
from forgepath.core.trace_report import is_call_record

from .trace import TraceSnapshot

PROVIDER_COLUMNS = (
    "Provider",
    "Calls",
    "Errors",
    "Failover",
    "Cooldowns",
    "CD skips",
    "429",
    "Quota",
    "P95 ms",
    "Tokens",
)


def label(value: object) -> str:
    if not isinstance(value, (str, int, float)):
        return "–"
    safe = scrub_secret_text(str(value))
    return "".join(char if char.isprintable() else "�" for char in safe)


def _cooldown_summary(report: dict[str, Any]) -> str:
    providers = report["by_provider"].values()
    events = sum(stats["cooldown_events"] for stats in providers)
    skips = sum(stats["cooldown_skips"] for stats in providers)
    return f"Cooldowns: {events}    Skipped on cooldown: {skips}"


def benchmark_status(records: list[dict[str, Any]]) -> Text | None:
    run = next(
        (record for record in reversed(records) if record.get("event") == "benchmark_run"), {}
    )
    task = next(
        (record for record in reversed(records) if record.get("event") == "benchmark_task"), {}
    )
    if not run and not task:
        return None

    status = Text("Benchmark", style="bold #6ee7d0")
    phase = {
        "running": "Running",
        "tasks_finished": "Tasks finished",
        "analyzing": "Analyzing results",
        "finished": "Complete",
        "failed": "Failed",
        "interrupted": "Interrupted",
    }.get(label(run.get("phase")))
    if phase and (phase != "Running" or not task):
        status.append(f" · {phase}")
    if task:
        status.append(f" · Task {label(task.get('case'))} · {label(task.get('mode'))}")
        if task.get("phase") == "running":
            status.append(" · Running")
        elif task.get("exit_code") == 0:
            status.append(" · Task finished")
        else:
            status.append(f" · Exit {label(task.get('exit_code'))}")
    return status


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
    result.append(f"{_cooldown_summary(report)}\n")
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
                stats["cooldown_events"],
                stats["cooldown_skips"],
                stats["http_429"],
                stats["quota_errors"],
                stats["latency"]["p95_ms"],
                stats["tokens"]["total_tokens"],
            )
        )


def monitor_overview(snapshot: TraceSnapshot) -> Group:
    report = snapshot.report
    outcomes = report["outcomes"]
    latency, ttft = report["latency"], report["ttft"]
    tokens = report["tokens"]
    metrics = (
        ("Requests", label(report["requests"]), f"Model calls: {report['call_records']}"),
        ("Errors", label(outcomes.get("error", 0)), f"Failovers: {outcomes.get('failover', 0)}"),
        ("Latency", f"{label(latency['p95_ms'])} ms p95", f"{label(ttft['avg_ms'])} ms avg TTFT"),
        (
            "Tokens",
            label(tokens["total_tokens"]),
            f"{label(tokens['input_tokens'])} in / {label(tokens['output_tokens'])} out",
        ),
    )
    cards = Columns(
        [
            Panel(
                Text.assemble((value, "bold"), "\n", (detail, "dim")),
                title=Text(title, style="#6ee7d0"),
                title_align="left",
                box=box.SQUARE,
                border_style="#548298",
            )
            for title, value, detail in metrics
        ],
        expand=True,
    )

    recent = Table(
        box=box.SIMPLE_HEAD,
        expand=True,
        header_style="bold #6ee7d0",
        collapse_padding=True,
        pad_edge=False,
    )
    recent.add_column("UTC", width=8, no_wrap=True)
    recent.add_column("Model", ratio=2, no_wrap=True)
    recent.add_column("Provider", ratio=1, no_wrap=True)
    recent.add_column("Outcome", width=8, no_wrap=True)
    recent.add_column("ms", width=7, justify="right", no_wrap=True)
    calls = (record for record in reversed(snapshot.records) if is_call_record(record))
    for call in islice(calls, 6):
        outcome = label(call.get("outcome"))
        style = {"success": "#81e4b7", "error": "#ffa9a2", "failover": "#ffd479"}.get(outcome, "")
        recent.add_row(
            Text(trace_time(call.get("timestamp"))),
            Text(label(call.get("model"))),
            Text(label(call.get("provider"))),
            Text(outcome, style=style),
            Text(label(call.get("latency_ms"))),
        )
    window = "Last 512 KiB" if snapshot.clipped else "Current trace file"
    if ttft["count"]:
        window += " · TTFT can use total latency for non-streaming calls"
    return Group(
        cards,
        Text(_cooldown_summary(report), style="bold"),
        Text(window, style="dim"),
        Text("\nRecent model calls", style="bold"),
        recent if recent.row_count else Text("No model calls in this window.", style="dim"),
    )


def cooldown_deadline(record: dict[str, Any]) -> float | None:
    started, duration = record.get("timestamp"), record.get("cooldown_seconds")
    if type(started) not in (int, float) or type(duration) not in (int, float) or duration < 0:
        return None
    try:
        deadline = float(started) + float(duration)
    except OverflowError:
        return None
    return deadline if isfinite(deadline) else None


def cooldown_remaining(deadline: float | None, now: float) -> str:
    if deadline is None:
        return "–"
    remaining = ceil(max(0, deadline - now))
    return f"{remaining} s left" if remaining else "Ended"


def cooldown_detail(record: dict[str, Any], now: float) -> Text:
    provider, model = label(record.get("provider")), label(record.get("model"))
    detail = Text(f"Cooldown: {provider} / {model}")
    duration = label(record.get("cooldown_seconds"))
    if duration != "–":
        detail.append(f" · {duration} s cooldown")
    deadline = cooldown_deadline(record)
    if deadline is not None:
        end_time = trace_time(deadline, include_date=True)
        if deadline > now:
            detail.append(f" · ends {end_time} UTC · ")
            detail.append(cooldown_remaining(deadline, now), style="bold #ffd479")
        else:
            detail.append(f" · ended {end_time} UTC · ")
            detail.append("Ready to retry", style="bold #81e4b7")
    else:
        detail.append(" · end time unavailable")
    return detail


def trace_time(value: object, *, include_date: bool = False) -> str:
    if isinstance(value, (float, int)):
        try:
            return datetime.fromtimestamp(value, tz=UTC).strftime(
                "%Y-%m-%d %H:%M:%S" if include_date else "%H:%M:%S"
            )
        except (OverflowError, OSError, ValueError):
            pass
    return "–"
