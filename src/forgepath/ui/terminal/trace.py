from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from forgepath.core.trace_report import aggregate_trace_records, parse_trace_records

TRACE_WINDOW_BYTES = 512 * 1024
FileVersion = tuple[int, int, int, int, int]


@dataclass(frozen=True)
class TraceSnapshot:
    version: FileVersion
    records: list[dict[str, Any]]
    report: dict[str, Any]
    clipped: bool


def _file_version(info: os.stat_result) -> FileVersion:
    if not stat.S_ISREG(info.st_mode):
        raise OSError("Expected a regular file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _open_trace(path: str, flags: int) -> int:
    # A FIFO could replace the regular file between stat() and open().
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0))


def read_snapshot(path: Path, *, previous: FileVersion | None = None) -> TraceSnapshot | None:
    """Load complete records from the current file tail, or None if unchanged."""
    if _file_version(path.stat()) == previous:
        return None

    with open(path, "rb", buffering=0, opener=_open_trace) as source:
        info = os.fstat(source.fileno())
        version = _file_version(info)
        start = max(0, info.st_size - TRACE_WINDOW_BYTES)
        source.seek(start)
        tail = source.read(info.st_size - start)

    if start:
        # The window may begin in the middle of a record or UTF-8 character.
        tail = tail.partition(b"\n")[2]
    complete_lines = tail.rpartition(b"\n")[0].split(b"\n")
    records = parse_trace_records(complete_lines)
    return TraceSnapshot(version, records, aggregate_trace_records(records, path=path), bool(start))
