from __future__ import annotations

from pathlib import Path

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .presentation import PROVIDER_COLUMNS, provider_rows, summary
from .trace import read_snapshot


def run_status(path: Path) -> None:
    snapshot = read_snapshot(path)
    assert snapshot is not None  # The one-shot view never supplies a previous version.
    console = Console()
    console.print(summary(path, snapshot))
    if snapshot.report["by_provider"]:
        table = Table(box=box.MINIMAL, padding=0, header_style="bold cyan")
        for heading in PROVIDER_COLUMNS:
            table.add_column(heading, justify="left" if heading == "Provider" else "right")
        for row in provider_rows(snapshot.report):
            table.add_row(*(Text(value) for value in row))
        console.print(table)
