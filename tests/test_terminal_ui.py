from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

from forgepath.cli._parser import main
from forgepath.core.trace_report import aggregate_trace
from forgepath.ui.terminal.trace import TRACE_WINDOW_BYTES, read_snapshot


def call(model: str = "model-a") -> bytes:
    return (
        json.dumps(
            {
                "provider": "provider-a",
                "model": model,
                "role": "coder",
                "outcome": "success",
                "latency_ms": 30,
                "ttft_ms": 10,
                "input_tokens": 6,
                "output_tokens": 4,
            }
        ).encode()
        + b"\n"
    )


def test_snapshot_matches_trace_report_and_tracks_file_version(tmp_path: Path):
    path = tmp_path / "trace.jsonl"
    with pytest.raises(FileNotFoundError):
        read_snapshot(path)

    path.write_bytes(call() + b'{"event":"provider_rate_limit_skip","provider":"provider-a"}\n')
    initial = read_snapshot(path)
    assert initial is not None
    assert initial.report == aggregate_trace(path)
    assert read_snapshot(path, previous=initial.version) is None

    with path.open("ab") as stream:
        stream.write(call("model-b").rstrip(b"\n"))
    partial = read_snapshot(path, previous=initial.version)
    assert partial is not None
    assert partial.records == initial.records
    with path.open("ab") as stream:
        stream.write(b"\n")
    grown = read_snapshot(path, previous=partial.version)
    assert grown is not None
    assert grown.report["call_records"] == 2

    path.write_bytes(call("model-c"))
    truncated = read_snapshot(path, previous=grown.version)
    assert truncated is not None
    assert [record["model"] for record in truncated.records] == ["model-c"]

    replacement = path.with_suffix(".new")
    replacement.write_bytes(call("model-d"))
    replacement.replace(path)
    rotated = read_snapshot(path, previous=truncated.version)
    assert rotated is not None
    assert [record["model"] for record in rotated.records] == ["model-d"]


def test_snapshot_reads_only_complete_records_in_tail(tmp_path: Path):
    path = tmp_path / "trace.jsonl"
    # The window lands inside a large UTF-8 line. Also include damaged and incomplete records.
    path.write_bytes(
        call("outside-window")
        + "ä".encode() * TRACE_WINDOW_BYTES
        + b"\n\xff\n"
        + call()
        + b'{"event":"unfinished"}'
    )
    snapshot = read_snapshot(path)
    assert snapshot is not None
    assert snapshot.clipped
    assert [record["model"] for record in snapshot.records] == ["model-a"]


@pytest.mark.parametrize("command", ["status", "monitor"])
def test_terminal_cli_arguments(command, monkeypatch, capsys):
    monkeypatch.delenv("FORGEPATH_TRACE_FILE", raising=False)
    monkeypatch.delenv("CODING_AGENT_TRACE_FILE", raising=False)
    assert main([command]) == 2
    assert "FORGEPATH_TRACE_FILE" in capsys.readouterr().err
    for args, code in ((["--help"], 0), (["first", "second"], 2)):
        with pytest.raises(SystemExit) as exc:
            main([command, *args])
        assert exc.value.code == code


def test_monitor_reports_missing_optional_dependency(tmp_path, monkeypatch, capsys):
    monkeypatch.delitem(sys.modules, "forgepath.ui.terminal.monitor", raising=False)
    monkeypatch.setitem(sys.modules, "textual", None)
    monkeypatch.setitem(sys.modules, "textual.app", None)
    assert main(["monitor", str(tmp_path / "trace.jsonl")]) == 2
    assert "forgepath[terminal]" in capsys.readouterr().err


def test_status_path_precedence_and_missing_file(tmp_path, monkeypatch, capsys):
    pytest.importorskip("rich")
    trace = tmp_path / "trace.jsonl"
    trace.write_bytes(call())
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace))
    assert main(["status"]) == 0
    assert "Model calls: 1" in capsys.readouterr().out
    assert main(["status", str(tmp_path / "missing.jsonl")]) == 2
    assert "missing.jsonl" in capsys.readouterr().err
    assert main(["status", str(tmp_path)]) == 2
    assert "regular file" in capsys.readouterr().err


def test_monitor_overview_shows_metrics_and_six_latest_calls(tmp_path):
    pytest.importorskip("rich")
    from rich.console import Console

    from forgepath.ui.terminal.presentation import (
        PROVIDER_COLUMNS,
        cooldown_detail,
        monitor_overview,
        provider_rows,
    )

    path = tmp_path / "trace.jsonl"
    path.write_bytes(
        b"".join(call(f"model-{index}") for index in range(8))
        + b'{"event":"circuit_open","provider":"provider-a","model":"cooling-model","timestamp":3661,"cooldown_seconds":30}\n'
        + b'{"event":"provider_cooldown_skip","provider":"provider-a"}\n'
        + b'{"event":"provider_cooldown_skip","provider":"provider-a"}\n'
    )
    snapshot = read_snapshot(path)
    assert snapshot is not None
    provider = dict(zip(PROVIDER_COLUMNS, next(provider_rows(snapshot.report)), strict=True))
    assert provider["Cooldowns"] == "1" and provider["CD skips"] == "2"
    detail = cooldown_detail(snapshot.records[8], now=3662).plain
    assert "provider-a / cooling-model" in detail
    assert "30 s cooldown" in detail and "ends 1970-01-01 01:01:31 UTC" in detail
    assert "29 s left" in detail
    assert "Ready to retry" in cooldown_detail(snapshot.records[8], now=3691).plain
    assert "end time unavailable" in cooldown_detail({"cooldown_seconds": 30}, now=3691).plain
    for width in (50, 100):
        console = Console(width=width)
        with console.capture() as capture:
            console.print(monitor_overview(snapshot))
        display = capture.get()
        assert "Model calls: 8" in display and "30.0 ms p95" in display
        assert "Cooldowns: 1" in display and "Skipped on cooldown: 2" in display
        assert "model-0" not in display and "model-1" not in display
        assert display.index("model-7") < display.index("model-2")


def test_error_rows_show_reasons_and_combine_guard_failures_with_model_calls():
    pytest.importorskip("rich")
    from forgepath.ui.terminal.presentation import error_rows

    model = {"request_id": "r1", "role": "coder", "provider": "local", "model": "demo"}
    records = [
        {**model, "event": "llm_output_guard", "ok": True},
        {
            **model,
            "event": "llm_output_guard",
            "ok": False,
            "expected": "edit_json",
            "error_type": "schema_error",
            "failure_class": "missing_edits",
            "detail": "missing_edits_key",
        },
        {
            **model,
            "outcome": "retry",
            "error_type": "OutputGuardError",
            "timestamp": 3661,
            "error_code": "SCHEMA_ERROR",
            "http_status": 200,
        },
        {**model, "event": "circuit_open", "error": "cooldown started", "error_code": "LOCAL_CONNECTION_FAILED"},
        {
            **model,
            "outcome": "failover",
            "error_code": "LOCAL_CONNECTION_FAILED",
            "timestamp": 3662,
        },
        {**model, "event": "provider_cooldown_skip"},
        {**model, "event": "provider_rate_limit_skip", "outcome": "error"},
        {**model, "outcome": "cooldown_skip", "error_code": "COOLDOWN"},
        {**model, "outcome": "success"},
        {
            "event": "benchmark_task",
            "case": "01",
            "mode": "edit",
            "phase": "finished",
            "exit_code": 0,
        },
        {"event": "orchestrate_error", "detail": "No applicable edits", "timestamp": 3663},
        {
            "event": "benchmark_task",
            "case": "02",
            "mode": "edit",
            "phase": "finished",
            "exit_code": 4,
        },
    ]
    failed_benchmark, orchestration, connection, guard = error_rows(records)
    assert failed_benchmark == ("–", "Exit 4", "–", "Benchmark", "Task 02 · edit")
    assert orchestration[-1] == "No applicable edits"
    assert connection[:4] == ("01:01:02", "LOCAL_CONNECTION_FAILED", "local / demo", "Model call")
    assert guard[:4] == ("01:01:01", "SCHEMA_ERROR", "local / demo", "Output guard")
    assert "missing_edits_key" in guard[-1] and "expected edit_json" in guard[-1]


def test_monitor_follows_file_and_handles_keys(tmp_path, monkeypatch):
    pytest.importorskip("textual")
    from textual.widgets import DataTable, Static, TabbedContent

    from forgepath.ui.terminal.monitor import TraceMonitor

    path = tmp_path / "trace.jsonl"
    app = TraceMonitor(path)
    now = 3661
    monkeypatch.setattr("forgepath.ui.terminal.monitor.time", lambda: now)

    async def exercise_monitor():
        nonlocal now
        async with app.run_test(size=(110, 30)) as pilot:
            calls = app.query_one("#call-table", DataTable)
            events = app.query_one("#event-table", DataTable)
            providers = app.query_one("#provider-table", DataTable)
            errors = app.query_one("#error-table", DataTable)
            cooldowns = app.query_one("#cooldown-table", DataTable)
            overview = app.query_one("#cooldown-detail", Static)

            def cooldown_text():
                # Textual 1.x exposes the original renderable via a different property.
                return str(
                    overview.content if hasattr(overview, "content") else overview.renderable
                )

            assert app.snapshot is None
            assert not errors.display
            assert not cooldowns.display
            path.write_bytes(
                b'{"provider":"provider-a","role":"coder","outcome":"error","http_status":429,"error_code":"rate_limit"}\n'
                b'{"event":"circuit_open","provider":"provider-a","model":"cooling-model","timestamp":3661,"cooldown_seconds":30,"error_code":"rate_limit"}\n'
            )
            await pilot.pause(1.1)
            assert calls.row_count == events.row_count == providers.row_count == 1
            assert errors.row_count == 1
            assert "HTTP 429" in errors.get_row_at(0)[-1].plain
            await pilot.press("5")
            assert app.query_one(TabbedContent).active == "errors"
            await pilot.press("6")
            assert app.query_one(TabbedContent).active == "cooldowns"
            assert {value.plain for value in cooldowns.get_row_at(0)} >= {
                "provider-a", "cooling-model", "1970-01-01 01:01:01",
                "1970-01-01 01:01:31", "30 s left",
            }
            assert {value.plain for value in calls.get_row_at(0)} >= {"error", "rate_limit", "429"}
            assert {value.plain for value in events.get_row_at(0)} >= {
                "circuit_open",
                "provider-a",
                "cooling-model",
                "01:01:01",
                "30",
                "1970-01-01 01:01:31",
                "30 s left",
                "rate_limit",
            }
            original_snapshot = app.snapshot
            now += 1
            await pilot.pause(1.1)
            assert events.get_cell("0", "cooldown_remaining").plain == "29 s left"
            assert cooldowns.get_cell("0", "cooldown_remaining").plain == "29 s left"
            assert "29 s left" in cooldown_text()
            assert app.snapshot is original_snapshot
            await pilot.press("3")
            assert app.query_one(TabbedContent).active == "calls"

            await pilot.press("space")
            assert app.paused
            now += 5
            with path.open("ab") as stream:
                stream.write(call("model-b"))
            await pilot.pause(1.1)
            assert calls.row_count == 1
            assert events.get_cell("0", "cooldown_remaining").plain == "29 s left"
            await pilot.press("r")
            assert app.paused and calls.row_count == 2
            assert events.get_cell("1", "cooldown_remaining").plain == "24 s left"

            await pilot.press("p")
            assert not app.paused
            now = 3691
            await pilot.pause(1.1)
            assert events.get_cell("1", "cooldown_remaining").plain == "Ended"
            assert cooldowns.get_cell("1", "cooldown_remaining").plain == "Ready to retry"
            assert "Ready to retry" in cooldown_text()

            replacement = path.with_suffix(".new")
            replacement.write_bytes(call("model-c"))
            replacement.replace(path)
            await pilot.press("r")
            assert not app.paused and calls.row_count == 1
            assert events.row_count == errors.row_count == 0
            assert app.snapshot is not None and app.snapshot.records[0]["model"] == "model-c"
            path.unlink()
            await pilot.press("r")
            assert app.snapshot is None and calls.row_count == providers.row_count == 0
            benchmark = app.query_one("#benchmark-state", Static)
            path.write_bytes(b'{"event":"benchmark_run","phase":"preparing"}\n')
            await pilot.press("r")
            assert benchmark.display
            assert "Preparing benchmark" in str(
                benchmark.content if hasattr(benchmark, "content") else benchmark.renderable
            )
            path.write_bytes(
                b'{"event":"benchmark_run","phase":"running"}\n'
                b'{"event":"benchmark_task","case":"02","mode":"diff","phase":"running"}\n'
            )
            await pilot.press("r")
            assert benchmark.display
            assert "Task 02 · diff · Running" in str(
                benchmark.content if hasattr(benchmark, "content") else benchmark.renderable
            )
            activity = app.query_one("#activity-state", Static)
            assert not activity.display
            with path.open("ab") as stream:
                stream.write(
                    b'{"event":"provider_models_check","phase":"running","provider":"demo","model":"m","timestamp":3691}\n'
                )
            await pilot.press("r")
            assert activity.display
            assert "Checking provider models" in str(
                activity.content if hasattr(activity, "content") else activity.renderable
            )
            with path.open("ab") as stream:
                stream.write(b'{"event":"provider_models_check","phase":"finished"}\n')
                stream.write(
                    b'{"event":"model_call_started","request_id":"r1","role":"planner","provider":"demo","model":"m","attempt":1,"timestamp":3691}\n'
                )
            await pilot.press("r")
            now += 1
            await pilot.pause(1.1)
            assert "Waiting for model · planner · demo / m · 1 s" in str(
                activity.content if hasattr(activity, "content") else activity.renderable
            )
            with path.open("ab") as stream:
                stream.write(
                    b'{"request_id":"r1","role":"planner","provider":"demo","model":"m","attempt":1,"outcome":"success"}\n'
                )
            await pilot.press("r")
            assert not activity.display
            with path.open("ab") as stream:
                stream.write(b'{"event":"benchmark_run","phase":"finished"}\n')
                stream.write(
                    b'{"event":"tester_candidate_prepare","outcome":"error","detail":"Git apply failed"}\n'
                )
                stream.write(b'{"event":"orchestrate_error","detail":"No applicable edits"}\n')
            await pilot.press("r")
            assert "Benchmark · Complete" in str(
                benchmark.content if hasattr(benchmark, "content") else benchmark.renderable
            )
            await pilot.press("5")
            assert app.focused is errors
            await pilot.press("down")
            details = app.query_one("#error-detail", Static)
            assert "Git apply failed" in str(
                details.content if hasattr(details, "content") else details.renderable
            )
            await pilot.press("q")

    asyncio.run(exercise_monitor())


@pytest.mark.parametrize("pytest_exit", [0, 5])
def test_monitor_sqlite_retry_runs_open_plan_task(tmp_path, monkeypatch, pytest_exit):
    from subprocess import CompletedProcess

    pytest.importorskip("textual")
    from textual.widgets import Button, DataTable

    from forgepath.core.state_db import StateDB
    from forgepath.ui.terminal.monitor import TraceMonitor

    path = tmp_path / "trace.jsonl"
    plans = tmp_path / "docs" / "plans"
    plans.mkdir(parents=True)
    plan = plans / "plan-1.md"
    plan.write_text("## Tasks\n- [x] Done\n- [ ] Add tests\n")
    database = StateDB(tmp_path / "state.sqlite")
    key = ("pool", "", "fixture")
    import time

    now = time.time()
    monkeypatch.setattr("forgepath.ui.terminal.monitor.time", lambda: now)
    database.block_quota_budget(key, 28)
    path.write_text(
        "\n".join(json.dumps(row) for row in [
            {"event": "model_call_started", "role": "planner", "provider": "planner-primary", "model": "p-main",
             "meta": {"context_window": 8192, "response_reserve": 1024, "estimated_input_tokens": 1200,
                      "context_window_source": {"effective": 8192, "source": "model_setting", "model_setting": 8192,
                                                "service_default": 4096, "local_engine": None, "gtk4_override": None},
                      "trimmed_context": {}}},
            {"event": "llm_call", "role": "planner", "provider": "planner-primary", "model": "p-main", "outcome": "failover"},
            {"event": "model_call_started", "role": "coder", "provider": "coder-fallback", "model": "c-fb",
             "meta": {"context_window": 4096, "response_reserve": 1024, "estimated_input_tokens": 900,
                      "context_window_source": {"effective": 4096, "source": "service_default", "model_setting": None,
                                                "service_default": 4096, "local_engine": None, "gtk4_override": None},
                      "trimmed_context": {"repo_map": 12}}},
            {"event": "provider_rate_limit_skip", "role": "coder", "provider": "coder-fallback", "model": "c-fb",
             "reason": "request_quota", "wait_seconds": 60,
             "meta": {"node_rpm_limit": 1, "node_rpm_remaining": 0, "node_rpm_next_at": 1060.0,
                      "node_next_attempt_at": 1120.0, "node_tags": ["planner"]}},
            {"event": "provider_rate_limit_skip", "reason": "shared_quota_cooldown",
             "cooldown_db": str(database.path), "cooldown_scope": json.dumps(key),
             "cooldown_until": 1028, "wait_seconds": 28},
        ]) + "\n"
    )
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return CompletedProcess(argv, pytest_exit if "pytest" in argv else 0, "", "")

    from types import SimpleNamespace

    monkeypatch.setattr("forgepath.ui.terminal.plan_retry.subprocess", SimpleNamespace(run=fake_run, DEVNULL=-3))
    app = TraceMonitor(path, repo=tmp_path, plan=plan.name)

    fixture = path.read_text()
    path.unlink()

    async def exercise():
        nonlocal now
        async with app.run_test(size=(120, 35)):
            path.write_text(fixture)
            app._poll()
            app.action_show_tab("cooldowns")
            button = app.query_one("#retry-plan", Button)
            table = app.query_one("#cooldown-table", DataTable)
            assert button.disabled
            now += 29
            app._poll()
            assert not button.disabled
            database.block_quota_budget(key, 69)
            app._poll()
            assert button.disabled
            assert table.get_cell("0", "wait_seconds").plain == "28"
            assert table.get_cell("0", "cooldown_remaining").plain in {"39 s left", "40 s left", "41 s left"}
            now += 41
            app._poll()
            assert not button.disabled
            assert not button.disabled
            from forgepath.ui.terminal.plan_retry import run_plan

            run_plan(tmp_path, plan.name, path)
            marker = " " if pytest_exit else "x"
            assert plan.read_text() == f"## Tasks\n- [x] Done\n- [{marker}] Add tests\n"
            assert len(calls) == 2
            assert "Implement this project task: Add tests" in calls[0]
            assert calls[1][-3:] == ["-m", "pytest", "-q"]

    asyncio.run(exercise())


def test_monitor_retry_click_starts_local_cli(tmp_path, monkeypatch):
    import os
    from subprocess import run

    pytest.importorskip("textual")
    if os.environ.get("FORGEPATH_MONITOR_TEST_CHILD") != "1":
        run([sys.executable, "-m", "pytest", "-q", f"{__file__}::test_monitor_retry_click_starts_local_cli"],
            env={**os.environ, "FORGEPATH_MONITOR_TEST_CHILD": "1"}, check=True, timeout=15)
        return
    pytest.importorskip("textual")
    from textual.widgets import Button

    from forgepath.ui.terminal.monitor import TraceMonitor

    fixture = tmp_path / "fixture"
    cli = fixture / "forgepath" / "cli"
    cli.mkdir(parents=True)
    (cli.parent / "__init__.py").touch()
    (cli / "__init__.py").touch()
    (cli / "main.py").write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "Path('calls.json').write_text(json.dumps(sys.argv[1:]))\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(fixture))
    plans = tmp_path / "docs" / "plans"
    plans.mkdir(parents=True)
    plan = plans / "plan-1.md"
    plan.write_text("## Tasks\n- [x] Already done\n- [ ] Resume here\n")
    trace = tmp_path / "trace.jsonl"
    trace.write_text(json.dumps({
        "event": "provider_rate_limit_skip",
        "reason": "shared_quota_cooldown",
        "cooldown_until": 1,
        "wait_seconds": 28,
    }) + "\n")
    app = TraceMonitor(trace, repo=tmp_path, plan=plan.name)

    async def exercise():
        async with app.run_test(size=(120, 35)) as pilot:
            await pilot.press("6")
            button = app.query_one("#retry-plan", Button)
            assert str(button.label) == "Retry"
            assert not button.disabled
            button.press()
            for _ in range(100):
                if "[x] Resume here" in plan.read_text():
                    break
                await asyncio.sleep(0.03)
            assert plan.read_text() == "## Tasks\n- [x] Already done\n- [x] Resume here\n"
            assert json.loads((tmp_path / "calls.json").read_text()) == [
                "Implement this project task: Resume here", "--repo", str(tmp_path),
            ]
            os._exit(0)

    asyncio.run(exercise())
