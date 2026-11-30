from __future__ import annotations

import locale
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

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
    runner: str = "local"


def _timeout_result(exc: subprocess.TimeoutExpired, max_chars: int, runner: str) -> ExecResult:
    def decode(output: str | bytes | None) -> str:
        if isinstance(output, bytes):
            output = output.decode(locale.getpreferredencoding(False), errors="replace")
        return (output or "").replace("\r\n", "\n").replace("\r", "\n")

    stdout = truncate_output(decode(exc.stdout), max_chars=max_chars)
    stderr = decode(exc.stderr).rstrip("\n")
    stderr = truncate_output((stderr + "\nCommand timed out").lstrip("\n"), max_chars=max_chars)
    return ExecResult(False, stdout, stderr, 124, timed_out=True, runner=runner)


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


@dataclass
class ExecSpec:
    command: str | Sequence[str]
    cwd: str | Path | None = None
    timeout: int = 30
    shell: bool | None = None
    env: dict[str, str] | None = None
    env_allowlist: Sequence[str] | None = None
    max_output_chars: int = 12000
    allow_blocked: bool = False
    repo_root: str | Path | None = None


class ExecRunner:
    name: str = "base"

    def run(self, spec: ExecSpec) -> ExecResult:
        raise NotImplementedError


class LocalRunner(ExecRunner):
    name = "local"

    def run(self, spec: ExecSpec) -> ExecResult:
        shell = spec.shell if spec.shell is not None else isinstance(spec.command, str)
        cmd_str = spec.command if isinstance(spec.command, str) else " ".join(str(x) for x in spec.command)
        blocked_pat = None if spec.allow_blocked else is_command_blocked(cmd_str)
        if blocked_pat:
            return ExecResult(False, "", f"Blocked command (matched: {blocked_pat})", 126, blocked=True, runner=self.name)

        effective_env = spec.env
        if effective_env is None and spec.env_allowlist is not None:
            effective_env = build_sanitized_env(spec.env_allowlist)

        try:
            res = subprocess.run(
                spec.command,
                cwd=str(spec.cwd) if spec.cwd is not None else None,
                shell=shell,
                capture_output=True,
                text=True,
                timeout=spec.timeout,
                stdin=subprocess.DEVNULL,
                env=effective_env,
            )
            stdout = truncate_output(res.stdout or "", max_chars=spec.max_output_chars)
            stderr = truncate_output(res.stderr or "", max_chars=spec.max_output_chars)
            return ExecResult(res.returncode == 0, stdout, stderr, res.returncode, runner=self.name)
        except subprocess.TimeoutExpired as e:
            return _timeout_result(e, spec.max_output_chars, self.name)
        except Exception as e:
            return ExecResult(False, "", str(e), 1, runner=self.name)


@dataclass
class OciRunnerConfig:
    executable: str = "docker"  # docker|podman
    image: str = "python:3.12-slim"
    network: str = "none"
    read_only_root: bool = True
    extra_args: list[str] = field(default_factory=list)
    memory: str = ""
    cpus: str = ""
    pids_limit: int | None = None


class OciRunner(ExecRunner):
    name = "oci"

    def __init__(self, config: OciRunnerConfig | None = None):
        self.config = config or OciRunnerConfig()

    def _resolve_executable(self) -> str | None:
        exe = str(self.config.executable or "docker").strip()
        if not exe:
            return None
        found = shutil.which(exe)
        return found or (exe if Path(exe).exists() else None)

    def run(self, spec: ExecSpec) -> ExecResult:
        shell = spec.shell if spec.shell is not None else isinstance(spec.command, str)
        cmd_str = spec.command if isinstance(spec.command, str) else " ".join(str(x) for x in spec.command)
        blocked_pat = None if spec.allow_blocked else is_command_blocked(cmd_str)
        if blocked_pat:
            return ExecResult(False, "", f"Blocked command (matched: {blocked_pat})", 126, blocked=True, runner=self.name)

        exe = self._resolve_executable()
        if not exe:
            return ExecResult(False, "", f"OCI runner executable not found: {self.config.executable}", 127, runner=self.name)

        repo_root = Path(spec.repo_root or spec.cwd or ".").resolve()
        workdir = Path(spec.cwd or repo_root).resolve()
        try:
            workdir.relative_to(repo_root)
        except Exception:
            return ExecResult(False, "", f"cwd escapes repo root: {workdir}", 126, blocked=True, runner=self.name)

        container_workdir = "/work" / workdir.relative_to(repo_root)
        container_workdir_s = str(container_workdir).replace("\\", "/")

        env_map = spec.env if spec.env is not None else build_sanitized_env(spec.env_allowlist)

        docker_cmd: list[str] = [exe, "run", "--rm", "-i"]
        # network
        net = str(self.config.network or "none").strip()
        if net:
            docker_cmd.extend(["--network", net])
        if self.config.read_only_root:
            docker_cmd.append("--read-only")
            docker_cmd.extend(["--tmpfs", "/tmp:rw,noexec,nosuid,size=64m"])
        if self.config.memory:
            docker_cmd.extend(["--memory", str(self.config.memory)])
        if self.config.cpus:
            docker_cmd.extend(["--cpus", str(self.config.cpus)])
        if self.config.pids_limit is not None:
            docker_cmd.extend(["--pids-limit", str(int(self.config.pids_limit))])
        for a in self.config.extra_args or []:
            if isinstance(a, str) and a:
                docker_cmd.append(a)
        # mount repo
        docker_cmd.extend(["-v", f"{str(repo_root)}:/work", "-w", container_workdir_s])
        # env vars
        for k, v in (env_map or {}).items():
            if isinstance(k, str) and isinstance(v, str):
                docker_cmd.extend(["-e", f"{k}={v}"])
        docker_cmd.append(str(self.config.image))

        if shell:
            inner_cmd = spec.command if isinstance(spec.command, str) else " ".join(shlex.quote(str(x)) for x in spec.command)
            docker_cmd.extend(["/bin/sh", "-lc", inner_cmd])
        else:
            argv = [str(x) for x in spec.command] if isinstance(spec.command, (list, tuple)) else normalize_argv(spec.command)
            docker_cmd.extend(argv)

        try:
            res = subprocess.run(
                docker_cmd,
                cwd=str(repo_root),
                shell=False,
                capture_output=True,
                text=True,
                timeout=spec.timeout,
                stdin=subprocess.DEVNULL,
                env=os.environ.copy(),  # docker CLI needs host env; container env is passed via -e
            )
            stdout = truncate_output(res.stdout or "", max_chars=spec.max_output_chars)
            stderr = truncate_output(res.stderr or "", max_chars=spec.max_output_chars)
            return ExecResult(res.returncode == 0, stdout, stderr, res.returncode, runner=self.name)
        except subprocess.TimeoutExpired as e:
            return _timeout_result(e, spec.max_output_chars, self.name)
        except Exception as e:
            return ExecResult(False, "", str(e), 1, runner=self.name)


def build_exec_runner(runner: str = "local", oci_config: OciRunnerConfig | None = None) -> ExecRunner:
    r = (runner or "local").strip().lower()
    if r in {"local"}:
        return LocalRunner()
    if r in {"oci", "docker", "podman"}:
        cfg = oci_config or OciRunnerConfig()
        if r in {"docker", "podman"}:
            cfg.executable = r
        return OciRunner(cfg)
    raise ValueError(f"Unknown exec runner: {runner}")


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
    spec = ExecSpec(
        command=command,
        cwd=cwd,
        timeout=timeout,
        shell=shell,
        env=env,
        env_allowlist=env_allowlist,
        max_output_chars=max_output_chars,
        allow_blocked=allow_blocked,
    )
    return LocalRunner().run(spec)
