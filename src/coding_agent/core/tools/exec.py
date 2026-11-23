from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


DEFAULT_BLOCKED_PATTERNS = [
    r"\brm\s+-rf\s+/",
    r"\brm\s+-rf\s+~",
    r"\bcurl\b[^\n|]*\|\s*(sh|bash)\b",
    r"\bwget\b[^\n|]*\|\s*(sh|bash)\b",
    r"\bgit\s+push\s+--force\b",
    r"\bgit\s+push\s+-f\b",
    r"\bsudo\b",
    r"\bchmod\s+777\b",
    r":\(\)\s*\{\s*:|:\s*&\s*\}\s*;\s*:",
]


@dataclass
class ExecResult:
    success: bool
    stdout: str
    stderr: str
    returncode: int
    timed_out: bool = False
    blocked: bool = False


def is_command_blocked(command: str, extra_patterns: Sequence[str] | None = None) -> str | None:
    patterns = list(DEFAULT_BLOCKED_PATTERNS)
    if extra_patterns:
        patterns.extend(extra_patterns)
    for p in patterns:
        if re.search(p, command):
            return p
    return None


def truncate_output(text: str, max_chars: int = 12000, head_chars: int = 4000, tail_chars: int = 4000) -> str:
    if len(text) <= max_chars:
        return text
    marker = f"\n... (output truncated, {len(text)} chars total) ...\n"
    if max_chars <= len(marker) + 10:
        return (text[: max(0, max_chars - 3)] + "...")[:max_chars]
    available = max_chars - len(marker)
    head = min(head_chars, max(0, available - 1))
    tail = min(tail_chars, max(0, available - head))
    # if still space imbalance, prefer tail a bit
    if head + tail < available:
        extra = available - (head + tail)
        add_h = min(extra, max(0, head_chars - head))
        head += add_h
        extra -= add_h
        tail += min(extra, max(0, tail_chars - tail))
    return text[:head] + marker + (text[-tail:] if tail > 0 else "")


DEFAULT_EXEC_ENV_ALLOWLIST = [
    "PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "USER", "TMPDIR", "VIRTUAL_ENV", "PYTHONPATH", "COLORTERM",
]


def build_sanitized_env(env_allowlist: Sequence[str] | None = None) -> dict[str, str]:
    """Build a minimal environment from os.environ using an allowlist.

    Guardrail to reduce accidental secret leakage to child processes.
    """
    allow = list(env_allowlist) if env_allowlist is not None else list(DEFAULT_EXEC_ENV_ALLOWLIST)
    allow_set = {str(k) for k in allow}
    return {k: v for k, v in os.environ.items() if k in allow_set and isinstance(v, str)}


def normalize_argv(argv: Sequence[str] | str) -> list[str]:
    if isinstance(argv, str):
        # Do not shell-split arbitrary strings for security; caller should provide argv.
        # Keep a minimal split for simple configured commands.
        return [p for p in argv.strip().split() if p]
    return [str(x) for x in argv]


def is_argv_allowed(argv: Sequence[str], allowlist: Sequence[Sequence[str]] | None) -> bool:
    """Exact argv match against allowlist entries."""
    if not allowlist:
        return False
    cand = [str(x) for x in argv]
    for entry in allowlist:
        if [str(x) for x in entry] == cand:
            return True
    return False


def run_subprocess(
    command: str | Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: int = 30,
    shell: bool | None = None,
    env: dict[str, str] | None = None,
    env_allowlist: Sequence[str] | None = None,
    max_output_chars: int = 12000,
    allow_blocked: bool = False,
) -> ExecResult:
    """Run a subprocess with timeout, stdin disabled, and basic command blocking.

    Best-effort guardrail only, not a security boundary. No sandbox isolation.
    For shell=False, pass a sequence. For shell=True, pass a string.
    """
    if shell is None:
        shell = isinstance(command, str)
    cmd_str = command if isinstance(command, str) else " ".join(command)
    blocked_pat = None if allow_blocked else is_command_blocked(cmd_str)
    if blocked_pat:
        return ExecResult(False, "", f"Blocked command (matched: {blocked_pat})", 126, blocked=True)

    effective_env = env
    if effective_env is None and env_allowlist is not None:
        effective_env = build_sanitized_env(env_allowlist)

    try:
        res = subprocess.run(
            command,
            cwd=str(cwd) if cwd is not None else None,
            shell=shell,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env=effective_env,
        )
        stdout = truncate_output(res.stdout or "", max_chars=max_output_chars)
        stderr = truncate_output(res.stderr or "", max_chars=max_output_chars)
        return ExecResult(res.returncode == 0, stdout, stderr, res.returncode)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or "") if isinstance(e.stdout, str) else ""
        err = (e.stderr or "") if isinstance(e.stderr, str) else ""
        err_msg = truncate_output((err + "\nCommand timed out").strip(), max_chars=max_output_chars)
        return ExecResult(False, truncate_output(out, max_chars=max_output_chars), err_msg, 124, timed_out=True)
    except Exception as e:
        return ExecResult(False, "", str(e), 1)
