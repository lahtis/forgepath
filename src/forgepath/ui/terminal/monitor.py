from __future__ import annotations

import asyncio
import math
import sqlite3
from contextlib import closing
from pathlib import Path
from time import time
from typing import Any

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widgets import Button, DataTable, Footer, Header, Static, TabbedContent, TabPane

from forgepath.core.trace_report import COOLDOWN_EVENTS, is_call_record

from .plan_retry import run_plan
from .presentation import (
    ERROR_COLUMNS,
    PROVIDER_COLUMNS,
    active_trace_event,
    activity_detail,
    benchmark_status,
    cooldown_deadline,
    cooldown_detail,
    cooldown_remaining,
    error_rows,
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
COOLDOWN_FIELDS = (
    ("Provider", "provider"),
    ("Model", "model"),
    ("Node", "node"),
    ("Started UTC", "timestamp"),
    ("Ends UTC", "cooldown_end"),
    ("Status", "cooldown_remaining"),
    ("Wait at skip (s)", "wait_seconds"),
    ("Reason", "reason"),
)


class PlanRetryFinished(Message):
    def __init__(self, result: str) -> None:
        super().__init__()
        self.result = result


class TraceMonitor(App[None]):
    TITLE = "Forgepath Monitor"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #feed-state { height: auto; padding: 0 1; background: $panel; }
    #benchmark-state { height: auto; padding: 0 1; }
    #activity-state { height: auto; padding: 0 1; }
    #cooldown-detail { height: auto; padding: 0 1; }
    #cooldown-empty { height: auto; padding: 0 1; }
    TabbedContent { height: 1fr; }
    #overview-body { padding: 1; }
    #error-table { height: 1fr; }
    #error-info { height: auto; max-height: 7; padding: 0 1; }
    """
    BINDINGS = [
        Binding("1", "show_tab('overview')", "Overview", show=False, priority=True),
        Binding("2", "show_tab('providers')", "Providers", show=False, priority=True),
        Binding("3", "show_tab('calls')", "Model calls", show=False, priority=True),
        Binding("4", "show_tab('events')", "Events", show=False, priority=True),
        Binding("5", "show_tab('errors')", "Errors", show=False, priority=True),
        Binding("6", "show_tab('cooldowns')", "Cooldowns", show=False, priority=True),
        Binding("space", "toggle_pause", "Pause / resume", priority=True),
        Binding("p", "toggle_pause", "Pause / resume", show=False),
        Binding("r", "refresh_trace", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, path: Path, *, repo: Path | None = None, plan: str | None = None) -> None:
        super().__init__()
        self.path = path.resolve()
        self.repo = repo.resolve() if repo else None
        self.plan = plan
        self._retry_running = False
        self._shared_rows: dict[str, dict[str, Any]] = {}
        self.snapshot: TraceSnapshot | None = None
        self.paused = False
        self._problem: str | None = None
        self._active_event: dict[str, Any] | None = None
        self._latest_cooldown: dict[str, Any] | None = None
        self._cooldown_rows: dict[str, float] = {}

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="feed-state")
        yield Static(id="benchmark-state")
        yield Static(id="activity-state")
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
            with TabPane("5 Errors", id="errors"):
                yield DataTable(id="error-table", cursor_type="row", zebra_stripes=True)
                with VerticalScroll(id="error-info"):
                    yield Static(id="error-detail")
            with TabPane("6 Cooldowns", id="cooldowns"):
                yield Static("No cooldowns in this trace window.", id="cooldown-empty")
                yield DataTable(id="cooldown-table", cursor_type="row", zebra_stripes=True)
                if self.repo and self.plan:
                    yield Button("Retry", id="retry-plan", disabled=True)
                    yield Static(id="retry-result")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#provider-table", DataTable).add_columns(*PROVIDER_COLUMNS)
        self.query_one("#call-table", DataTable).add_columns(
            *(heading for heading, _ in CALL_FIELDS)
        )
        events = self.query_one("#event-table", DataTable)
        for heading, key in EVENT_FIELDS:
            events.add_column(heading, key=key)
        self.query_one("#error-table", DataTable).add_columns(*ERROR_COLUMNS)
        cooldowns = self.query_one("#cooldown-table", DataTable)
        for heading, key in COOLDOWN_FIELDS:
            cooldowns.add_column(heading, key=key)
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
        if tab != "errors" and self.focused is self.query_one("#error-table", DataTable):
            self.screen.set_focus(None)
        self.query_one(TabbedContent).active = tab

    @on(TabbedContent.TabActivated)
    def focus_errors(self, event: TabbedContent.TabActivated) -> None:
        if event.pane.id == "errors":
            errors = self.query_one("#error-table", DataTable)
            if errors.display:
                errors.focus()

    @on(DataTable.RowHighlighted, "#error-table")
    def show_error(self, event: DataTable.RowHighlighted) -> None:
        if event.row_key in event.data_table.rows:
            self._show_error_detail(event.data_table.get_row(event.row_key))

    def _show_error_detail(self, row: list[Text]) -> None:
        _, code, target, source, detail = row
        self.query_one("#error-detail", Static).update(
            Text.assemble(source, " · ", target, " · ", (code.plain, "bold red"), "\n", detail)
        )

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
            self._update_timers(time())

    @staticmethod
    def _shared_deadline(record: dict[str, Any]) -> float | None:
        deadline = record.get("cooldown_until")
        path, scope = record.get("cooldown_db"), record.get("cooldown_scope")
        if isinstance(path, str) and isinstance(scope, str):
            try:
                uri = Path(path).resolve().as_uri() + "?mode=ro"
                with closing(sqlite3.connect(uri, uri=True, timeout=0)) as conn:
                    row = conn.execute("SELECT expires FROM quota_cooldowns WHERE scope = ?", (scope,)).fetchone()
                if row:
                    deadline = row[0]
                    record["cooldown_until"] = deadline
            except (OSError, sqlite3.Error):
                pass
        return float(deadline) if isinstance(deadline, (int, float)) and math.isfinite(deadline) else None

    @on(Button.Pressed, "#retry-plan")
    def _retry_plan(self) -> None:
        self._update_timers(time())
        if self.query_one("#retry-plan", Button).disabled:
            return
        self._retry_running = True
        self.query_one("#retry-plan", Button).disabled = True
        self.query_one("#retry-result", Static).update("Running open plan tasks…")
        self._run_plan()

    @work
    async def _run_plan(self) -> None:
        assert self.repo is not None and self.plan is not None
        try:
            result = await asyncio.to_thread(run_plan, self.repo, self.plan, self.path)
        except (OSError, ValueError) as exc:
            result = str(exc)
        self.post_message(PlanRetryFinished(result))

    @on(PlanRetryFinished)
    def _retry_finished(self, event: PlanRetryFinished) -> None:
        self._retry_running = False
        self.query_one("#retry-result", Static).update(Text(event.result))
        self._update_timers(time())

    def _update_timers(self, now: float) -> None:
        cooldowns = self.query_one("#cooldown-table", DataTable)
        events = self.query_one("#event-table", DataTable)
        deadlines = []
        for key, record in self._shared_rows.items():
            deadline = self._shared_deadline(record)
            if deadline is None:
                continue
            deadlines.append(deadline)
            for table in (events, cooldowns):
                table.update_cell(key, "cooldown_end", Text(trace_time(deadline, include_date=True)))
                table.update_cell(key, "cooldown_remaining", Text(
                    "Ready to retry" if deadline <= now else cooldown_remaining(deadline, now)
                ))
        if self.repo and self.plan:
            self.query_one("#retry-plan", Button).disabled = (
                self._retry_running or not deadlines or any(deadline > now for deadline in deadlines)
            )
        activity = self.query_one("#activity-state", Static)
        activity.display = self._active_event is not None
        if self._active_event is not None:
            activity.update(activity_detail(self._active_event, now))
        detail = self.query_one("#cooldown-detail", Static)
        detail.display = self._latest_cooldown is not None
        if self._latest_cooldown is not None:
            detail.update(cooldown_detail(self._latest_cooldown, now))
        if self._cooldown_rows:
            events = self.query_one("#event-table", DataTable)
            cooldowns = self.query_one("#cooldown-table", DataTable)
            for key, deadline in tuple(self._cooldown_rows.items()):
                remaining = cooldown_remaining(deadline, now)
                events.update_cell(key, "cooldown_remaining", Text(remaining))
                cooldowns.update_cell(
                    key, "cooldown_remaining", Text("Ready to retry" if deadline <= now else remaining),
                )
                if deadline <= now:
                    del self._cooldown_rows[key]

    def _show_snapshot(self, snapshot: TraceSnapshot | None) -> None:
        self.snapshot = snapshot
        self._active_event = active_trace_event(snapshot.records) if snapshot else None
        self._latest_cooldown = None
        self._cooldown_rows.clear()
        self._shared_rows.clear()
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
        errors = self.query_one("#error-table", DataTable)
        cooldowns = self.query_one("#cooldown-table", DataTable)
        cooldown_empty = self.query_one("#cooldown-empty", Static)
        cooldown_empty.display = True
        cooldowns.display = False
        for table in (providers, calls, events, errors, cooldowns):
            table.clear()
        if snapshot is not None:
            errors.add_rows(
                tuple(Text(value) for value in row) for row in error_rows(snapshot.records)
            )
        errors.display = errors.row_count > 0
        if errors.row_count:
            self._show_error_detail(errors.get_row_at(0))
        else:
            self.query_one("#error-detail", Static).update(Text("No errors in this trace window."))
        if snapshot is None:
            overview.update(Text("No trace records to display."))
            self._update_timers(now)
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
                shared = record.get("reason") == "shared_quota_cooldown"
                if shared or record["event"] in COOLDOWN_EVENTS:
                    if shared:
                        self._shared_rows[key] = dict(record)
                    if self._latest_cooldown is None:
                        self._latest_cooldown = self._shared_rows[key] if shared else record
                    deadline = self._shared_deadline(self._shared_rows[key]) if shared else cooldown_deadline(record)
                    values["cooldown_end"] = trace_time(deadline, include_date=True)
                    values["cooldown_remaining"] = cooldown_remaining(deadline, now)
                    if not shared and deadline is not None and deadline > now:
                        self._cooldown_rows[key] = deadline
                    remaining = values["cooldown_remaining"]
                    cooldown_values = {
                        **values,
                        "timestamp": trace_time(record.get("timestamp"), include_date=True),
                        "cooldown_remaining": "Ready to retry" if remaining == "Ended" else remaining,
                        "reason": record.get("reason") or record.get("error_code"),
                    }
                    cooldowns.add_row(
                        *(Text(label(cooldown_values.get(field))) for _, field in COOLDOWN_FIELDS),
                        key=key,
                    )
                events.add_row(
                    *(Text(label(values.get(field))) for _, field in EVENT_FIELDS), key=key
                )
        cooldowns.display = cooldowns.row_count > 0
        cooldown_empty.display = not cooldowns.display
        self._update_timers(now)
