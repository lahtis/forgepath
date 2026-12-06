from __future__ import annotations

from pathlib import Path
from time import time
from typing import Any

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import DataTable, Footer, Header, Static, TabbedContent, TabPane

from forgepath.core.trace_report import COOLDOWN_EVENTS, is_call_record

from .presentation import (
    PROVIDER_COLUMNS,
    benchmark_status,
    cooldown_deadline,
    cooldown_detail,
    cooldown_remaining,
    label,
    monitor_overview,
    provider_rows,
    trace_time,
)
from .trace import TraceSnapshot, read_snapshot

CALL_FIELDS = (
    ("Timestamp", "timestamp"),
    ("Role", "role"),
    ("Provider", "provider"),
    ("Model", "model"),
    ("Outcome", "outcome"),
    ("Error code", "error_code"),
    ("HTTP", "http_status"),
    ("Latency ms", "latency_ms"),
    ("TTFT ms", "ttft_ms"),
    ("Selection", "selection_path"),
    ("Request", "request_id"),
)
EVENT_FIELDS = (
    ("Event", "event"),
    ("Provider", "provider"),
    ("Model", "model"),
    ("Time UTC", "timestamp"),
    ("Cooldown s", "cooldown_seconds"),
    ("Ends UTC", "cooldown_end"),
    ("Remaining", "cooldown_remaining"),
    ("Error code", "error_code"),
    ("Node", "node"),
    ("Reason", "reason"),
    ("Outcome", "outcome"),
    ("Request", "request_id"),
)


class TraceMonitor(App[None]):
    TITLE = "Forgepath Monitor"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #feed-state { height: auto; padding: 0 1; background: $panel; }
    #benchmark-state { height: auto; padding: 0 1; }
    #cooldown-detail { height: auto; padding: 0 1; }
    TabbedContent { height: 1fr; }
    #overview-body { padding: 1; }
    """
    BINDINGS = [
        Binding("1", "show_tab('overview')", "Overview", show=False),
        Binding("2", "show_tab('providers')", "Providers", show=False),
        Binding("3", "show_tab('calls')", "Model calls", show=False),
        Binding("4", "show_tab('events')", "Events", show=False),
        Binding("space", "toggle_pause", "Pause / resume", priority=True),
        Binding("p", "toggle_pause", "Pause / resume", show=False),
        Binding("r", "refresh_trace", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self.snapshot: TraceSnapshot | None = None
        self.paused = False
        self._problem: str | None = None
        self._latest_cooldown: dict[str, Any] | None = None
        self._cooldown_rows: dict[str, float] = {}

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="feed-state")
        yield Static(id="benchmark-state")
        with TabbedContent():
            with TabPane("1 Overview", id="overview"):
                with VerticalScroll():
                    yield Static(id="cooldown-detail")
                    yield Static(id="overview-body")
            with TabPane("2 Providers", id="providers"):
                yield DataTable(id="provider-table", cursor_type="row", zebra_stripes=True)
            with TabPane("3 Model calls", id="calls"):
                yield DataTable(id="call-table", cursor_type="row", zebra_stripes=True)
            with TabPane("4 Events", id="events"):
                yield DataTable(id="event-table", cursor_type="row", zebra_stripes=True)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#provider-table", DataTable).add_columns(*PROVIDER_COLUMNS)
        self.query_one("#call-table", DataTable).add_columns(
            *(heading for heading, _ in CALL_FIELDS)
        )
        events = self.query_one("#event-table", DataTable)
        for heading, key in EVENT_FIELDS:
            events.add_column(heading, key=key)
        self._refresh_trace()
        self.set_interval(1, self._poll)

    def _poll(self) -> None:
        if not self.paused:
            self._refresh_trace()

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused
        if not self.paused:
            self._refresh_trace()
        self._update_feed_state()

    def action_refresh_trace(self) -> None:
        self._refresh_trace(force=True)

    def action_show_tab(self, tab: str) -> None:
        self.query_one(TabbedContent).active = tab

    def _update_feed_state(self) -> None:
        mode = "Paused" if self.paused else "Live"
        detail = self._problem or label(str(self.path))
        mode_style = (
            "bold #ffa9a2" if self._problem else "bold #ffd479" if self.paused else "bold #6ee7d0"
        )
        self.query_one("#feed-state", Static).update(
            Text.assemble((mode, mode_style), "  |  ", detail)
        )

    def _refresh_trace(self, *, force: bool = False) -> None:
        previous = self.snapshot.version if self.snapshot and not force else None
        try:
            snapshot = read_snapshot(self.path, previous=previous)
        except OSError as exc:
            if isinstance(exc, FileNotFoundError):
                problem = f"Waiting for trace file: {label(str(self.path))}"
            else:
                problem = f"Unable to read trace file: {label(exc.strerror or str(exc))}"
            if problem != self._problem:
                self._problem = problem
                self._show_snapshot(None)
            return
        if snapshot is not None:
            self._problem = None
            self._show_snapshot(snapshot)
        else:
            self._update_cooldown_time(time())

    def _update_cooldown_time(self, now: float) -> None:
        detail = self.query_one("#cooldown-detail", Static)
        detail.display = self._latest_cooldown is not None
        if self._latest_cooldown is not None:
            detail.update(cooldown_detail(self._latest_cooldown, now))
        if self._cooldown_rows:
            events = self.query_one("#event-table", DataTable)
            for key, deadline in tuple(self._cooldown_rows.items()):
                events.update_cell(
                    key, "cooldown_remaining", Text(cooldown_remaining(deadline, now))
                )
                if deadline <= now:
                    del self._cooldown_rows[key]

    def _show_snapshot(self, snapshot: TraceSnapshot | None) -> None:
        self.snapshot = snapshot
        self._latest_cooldown = None
        self._cooldown_rows.clear()
        now = time()
        self._update_feed_state()
        benchmark = self.query_one("#benchmark-state", Static)
        status = benchmark_status(snapshot.records) if snapshot else None
        benchmark.display = status is not None
        if status is not None:
            benchmark.update(status)
        overview = self.query_one("#overview-body", Static)
        providers = self.query_one("#provider-table", DataTable)
        calls = self.query_one("#call-table", DataTable)
        events = self.query_one("#event-table", DataTable)
        for table in (providers, calls, events):
            table.clear()
        if snapshot is None:
            overview.update(Text("No trace records to display."))
            self._update_cooldown_time(now)
            return
        overview.update(monitor_overview(snapshot))
        providers.add_rows(
            tuple(Text(value) for value in row) for row in provider_rows(snapshot.report)
        )
        for index, record in enumerate(reversed(snapshot.records)):
            if is_call_record(record):
                calls.add_row(*(Text(label(record.get(key))) for _, key in CALL_FIELDS))
            elif record.get("event"):
                key = str(index)
                values = {**record, "timestamp": trace_time(record.get("timestamp"))}
                if record["event"] in COOLDOWN_EVENTS:
                    if self._latest_cooldown is None:
                        self._latest_cooldown = record
                    deadline = cooldown_deadline(record)
                    values["cooldown_end"] = trace_time(deadline, include_date=True)
                    values["cooldown_remaining"] = cooldown_remaining(deadline, now)
                    if deadline is not None and deadline > now:
                        self._cooldown_rows[key] = deadline
                events.add_row(
                    *(Text(label(values.get(field))) for _, field in EVENT_FIELDS), key=key
                )
        self._update_cooldown_time(now)
