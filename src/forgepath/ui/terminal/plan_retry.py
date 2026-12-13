"""Run an explicitly selected project's open plan tasks from the monitor."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from forgepath.core.redaction import scrub_secret_text

_TASK = re.compile(rb"^[ \t]*- \[ \][ \t]+(\S.*)", re.MULTILINE)


def run_plan(repo: Path, name: str, trace: Path) -> str:
    if Path(name).name != name or not name.endswith(".md"):
        raise ValueError("Expected a plan filename inside docs/plans.")
    root = repo.resolve(strict=True)
    path = root / "docs" / "plans" / name
    if path.resolve(strict=True) != path:
        raise ValueError("Expected a regular plan inside docs/plans.")
    document = path.read_bytes()
    heading = re.search(rb"^## Tasks[ \t]*\r?$", document, re.MULTILINE)
    tasks = []
    if heading:
        tail = document[heading.end():]
        section = re.split(rb"^#{1,2} ", tail, maxsplit=1, flags=re.MULTILINE)[0]
        tasks = list(_TASK.finditer(section))
    for index, task in enumerate(tasks):
        text = task[1].decode().strip()
        argv = [sys.executable, "-m", "forgepath.cli.main", f"Implement this project task: {text}", "--repo", str(root)]
        if index:
            argv.append("--no-branch")
        env = {**os.environ, "FORGEPATH_TRACE_FILE": str(trace.resolve())}
        result = subprocess.run(argv, cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if result.returncode:
            return f"Task remains open. Forgepath exited with {result.returncode}.\n{scrub_secret_text(result.stderr)[-2000:]}"
        if re.search(r"\b(?:pytest|tests?|testing|test[ai]\w*)\b", text, re.IGNORECASE):
            python = root / ".venv/bin/python"
            result = subprocess.run(
                [str(python) if python.is_file() else sys.executable, "-m", "pytest", "-q"],
                cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            )
            if result.returncode:
                return f"Task remains open. Pytest exited with {result.returncode}.\n{scrub_secret_text(result.stdout)[-1500:]}\n{scrub_secret_text(result.stderr)[-500:]}"
        marker = heading.end() + task.start() + task[0].index(b"[ ]") + 1
        updated = document[:marker] + b"x" + document[marker + 1:]
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
                temp = Path(handle.name)
                handle.write(updated)
                handle.flush()
                os.fsync(handle.fileno())
            temp.chmod(path.stat().st_mode & 0o777)
            if path.resolve(strict=True) != path or path.read_bytes() != document:
                return "Plan changed during the run. The completion was not saved."
            temp.replace(path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        document = updated
    return f"Completed {len(tasks)} open task(s)." if tasks else "No open tasks in the plan."
