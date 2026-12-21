from __future__ import annotations

import locale
import os
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Sequence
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

_OUTPUT_CALLBACK: threading.local = threading.local()


def set_output_callback(cb: Callable[[str, str], None] | None) -> None:
    _OUTPUT_CALLBACK.cb = cb


def get_output_callback() -> Callable[[str, str], None] | None:
    return getattr(_OUTPUT_CALLBACK, "cb", None)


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


def is_argv_allowed(argv: Sequence[str], allowlist: Sequence[Sequence[str]] | None) -> bool:
    """Exact argv match against allowlist entries."""
    if not allowlist:
        return False
    cand = [str(x) for x in argv]
    for entry in allowlist:
        if [str(x) for x in entry] == cand:
            return True
    return False


def is_argv_denied(argv: Sequence[str], denylist: Sequence[Sequence[str]] | None) -> bool:
    """Return True when argv matches a configured denylist entry (exact argv match)."""
    if not denylist:
        return False
    cand = [str(x) for x in argv]
    for entry in denylist:
        if [str(x) for x in entry] == cand:
            return True
    return False


@dataclass
class ExecSpec:
    command: Sequence[str]
    cwd: str | Path | None = None
    timeout: int = 30
    shell: bool | None = None
    env: dict[str, str] | None = None
    env_allowlist: Sequence[str] | None = None
    max_output_chars: int = 12000
    allow_blocked: bool = False
    repo_root: str | Path | None = None
    on_output: Callable[[str, str], None] | None = None  # (stream, line)


class ExecRunner:
    name: str = "base"

    def run(self, spec: ExecSpec) -> ExecResult:
        raise NotImplementedError


def _run_popen_streaming(
    *,
    popen_args: Sequence[str],
    cwd: str | Path | None,
    timeout: int,
    env: dict[str, str] | None,
    max_output_chars: int,
    runner: str,
    on_output: Callable[[str, str], None] | None,
) -> ExecResult:
    try:
        proc = subprocess.Popen(
            popen_args,
            cwd=str(cwd) if cwd is not None else None,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            stdin=subprocess.DEVNULL,
            env=env,
            bufsize=1,
        )
    except Exception as e:
        return ExecResult(False, "", str(e), 1, runner=runner)

    out_buf: list[str] = []
    err_buf: list[str] = []
    lock = threading.Lock()

    def _reader(stream, name: str, buf: list[str]) -> None:
        try:
            for line in iter(stream.readline, ""):
                with lock:
                    buf.append(line)
                if on_output is not None:
                    try:
                        on_output(name, line.rstrip("\n"))
                    except Exception:
                        pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    threads = [
        threading.Thread(target=_reader, args=(proc.stdout, "stdout", out_buf), daemon=True),
        threading.Thread(target=_reader, args=(proc.stderr, "stderr", err_buf), daemon=True),
    ]
    for t in threads:
        t.start()

    timed_out = False
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=2)
        except Exception:
            pass
    except KeyboardInterrupt:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait(timeout=2)
        except Exception:
            pass
        for t in threads:
            t.join(timeout=1)
        raise
    except Exception as e:
        try:
            proc.kill()
        except Exception:
            pass
        for t in threads:
            t.join(timeout=1)
        return ExecResult(False, "", str(e), 1, runner=runner)

    for t in threads:
        t.join(timeout=2)

    stdout = truncate_output("".join(out_buf), max_chars=max_output_chars)
    stderr_text = "".join(err_buf)
    if timed_out:
        stderr_text = (stderr_text.rstrip("\n") + "\nCommand timed out").lstrip("\n")
    stderr = truncate_output(stderr_text, max_chars=max_output_chars)
    rc = proc.returncode if proc.returncode is not None else 1
    return ExecResult((rc == 0) and not timed_out, stdout, stderr, rc, timed_out=timed_out, runner=runner)


class LocalRunner(ExecRunner):
    name = "local"

    def run(self, spec: ExecSpec) -> ExecResult:
        if spec.shell or isinstance(spec.command, (str, bytes)) or not spec.command:
            return ExecResult(False, "", "An argv sequence is required; shell execution is disabled.", 126, blocked=True, runner=self.name)
        cmd_str = " ".join(spec.command)
        blocked_pat = None if spec.allow_blocked else is_command_blocked(cmd_str)
        if blocked_pat:
            return ExecResult(False, "", f"Blocked command (matched: {blocked_pat})", 126, blocked=True, runner=self.name)

        effective_env = spec.env
        if effective_env is None and spec.env_allowlist is not None:
            effective_env = build_sanitized_env(spec.env_allowlist)

        return _run_popen_streaming(
            popen_args=spec.command,
            cwd=spec.cwd,
            timeout=spec.timeout,
            env=effective_env,
            max_output_chars=spec.max_output_chars,
            runner=self.name,
            on_output=spec.on_output,
        )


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

    def __init__(self, config: OciRunnerConfig | None = None, *, runtime: str | None = None):
        self.config = config or OciRunnerConfig()
        self.runtime = runtime
        self.name = runtime or "oci"

    def _resolve_executable(self) -> str | None:
        exe = str(self.config.executable or "docker").strip()
        if not exe:
            return None
        found = shutil.which(exe)
        return found or (exe if Path(exe).exists() else None)

    def run(self, spec: ExecSpec) -> ExecResult:
        if spec.shell or isinstance(spec.command, (str, bytes)) or not spec.command:
            return ExecResult(False, "", "An argv sequence is required; shell execution is disabled.", 126, blocked=True, runner=self.name)
        cmd_str = " ".join(spec.command)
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
        if self.runtime is not None:
            docker_cmd.extend(["--runtime", self.runtime])
        docker_cmd.append(str(self.config.image))

        docker_cmd.extend(spec.command)

        return _run_popen_streaming(
            popen_args=docker_cmd,
            cwd=repo_root,
            timeout=spec.timeout,
            env=os.environ.copy(),
            max_output_chars=spec.max_output_chars,
            runner=self.name,
            on_output=spec.on_output,
        )


@dataclass
class BwrapRunnerConfig:
    executable: str = "bwrap"
    network: str = "none"  # none | host
    read_only_root: bool = True
    extra_args: list[str] = field(default_factory=list)


class BwrapRunner(ExecRunner):
    name = "bwrap"

    def __init__(self, config: BwrapRunnerConfig | None = None):
        self.config = config or BwrapRunnerConfig()

    def _resolve_executable(self) -> str | None:
        exe = str(self.config.executable or "bwrap").strip()
        if not exe:
            return None
        found = shutil.which(exe)
        return found or (exe if Path(exe).exists() else None)

    def run(self, spec: ExecSpec) -> ExecResult:
        if spec.shell or isinstance(spec.command, (str, bytes)) or not spec.command:
            return ExecResult(False, "", "An argv sequence is required; shell execution is disabled.", 126, blocked=True, runner=self.name)
        cmd_str = " ".join(spec.command)
        blocked_pat = None if spec.allow_blocked else is_command_blocked(cmd_str)
        if blocked_pat:
            return ExecResult(False, "", f"Blocked command (matched: {blocked_pat})", 126, blocked=True, runner=self.name)

        exe = self._resolve_executable()
        if not exe:
            return ExecResult(False, "", f"bwrap runner executable not found: {self.config.executable}", 127, runner=self.name)

        repo_root = Path(spec.repo_root or spec.cwd or ".").resolve()
        workdir = Path(spec.cwd or repo_root).resolve()
        try:
            workdir.relative_to(repo_root)
        except Exception:
            return ExecResult(False, "", f"cwd escapes repo root: {workdir}", 126, blocked=True, runner=self.name)

        container_workdir = "/work" / workdir.relative_to(repo_root)
        container_workdir_s = str(container_workdir).replace("\\", "/")
        env_map = spec.env if spec.env is not None else build_sanitized_env(spec.env_allowlist)

        cmd: list[str] = [exe, "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--unshare-uts"]
        net = str(self.config.network or "none").strip().lower()
        if net == "none":
            cmd.append("--unshare-net")
        elif net != "host":
            return ExecResult(False, "", f"Unsupported bwrap network mode: {self.config.network}", 2, runner=self.name)

        # Minimal system binds (read-only). Only bind paths that exist on host.
        ro_binds = ["/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc", "/run"]
        for p in ro_binds:
            if Path(p).exists():
                cmd.extend(["--ro-bind", p, p])
        # Common tool locations.
        for p in ["/nix", "/opt"]:
            if Path(p).exists():
                cmd.extend(["--ro-bind", p, p])

        cmd.extend(["--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"])
        # Workspace is writable; system binds above are read-only.
        # read_only_root is accepted for config parity with OCI; bwrap root is always composed from explicit binds.
        _ = self.config.read_only_root
        cmd.extend(["--bind", str(repo_root), "/work"])
        cmd.extend(["--chdir", container_workdir_s])
        cmd.append("--clearenv")
        for k, v in (env_map or {}).items():
            if isinstance(k, str) and isinstance(v, str):
                cmd.extend(["--setenv", k, v])
        for a in self.config.extra_args or []:
            if isinstance(a, str) and a:
                cmd.append(a)
        cmd.append("--")
        cmd.extend(spec.command)

        return _run_popen_streaming(
            popen_args=cmd,
            cwd=repo_root,
            timeout=spec.timeout,
            env=os.environ.copy(),
            max_output_chars=spec.max_output_chars,
            runner=self.name,
            on_output=spec.on_output,
        )


class FirejailRunner(ExecRunner):
    name = "firejail"

    def __init__(self, executable: str, profile: str):
        self.executable = executable
        self.profile = profile

    def run(self, spec: ExecSpec) -> ExecResult:
        def blocked(message: str) -> ExecResult:
            return ExecResult(False, "", message, 126, blocked=True, runner=self.name)

        if spec.shell or isinstance(spec.command, (str, bytes)) or not spec.command:
            return blocked("Firejail requires an argv sequence.")
        if not spec.allow_blocked and is_command_blocked(" ".join(spec.command)):
            return blocked("Command is blocked by the exec policy.")
        repo = Path(spec.repo_root or spec.cwd or ".").resolve()
        workdir = Path(spec.cwd or repo).resolve()
        if not workdir.is_relative_to(repo):
            return blocked("Firejail working directory escapes the repository.")
        profile = Path(self.profile).expanduser()
        if not profile.is_absolute():
            return blocked("Firejail requires an absolute path to a trusted profile.")
        profile = profile.resolve()
        if not profile.is_file() or profile.is_relative_to(repo):
            return blocked("Firejail profile must be an existing file outside the repository.")
        executable = shutil.which(self.executable)
        python = shutil.which("python3", path=os.defpath)
        if not executable or not python:
            return blocked("Firejail and a system Python are required.")
        try:
            namespaces = [os.readlink(f"/proc/self/ns/{name}") for name in ("mnt", "net", "pid")]
        except OSError as error:
            return blocked(f"Could not inspect Linux namespaces: {error}")

        # Some Firejail configurations may launch without a sandbox. The trusted
        # bootstrap checks the isolation before it execs any requested program.
        guard = """
import os
import sys
names = ("mnt", "net", "pid")
if not all(os.readlink(f"/proc/self/ns/{name}") != original
           for name, original in zip(names, sys.argv[1:4], strict=True)):
    sys.exit("Firejail did not establish the required namespaces")
if os.getcwd() != sys.argv[4]:
    sys.exit("Firejail did not preserve the requested working directory")
os.execvpe(sys.argv[5], sys.argv[5:], os.environ)
"""
        env = spec.env if spec.env is not None else build_sanitized_env(spec.env_allowlist)
        command = [
            executable, f"--profile={profile}", "--net=none", "--nonewprivs",
            "--dbus-user=none", "--dbus-system=none", f"--private-cwd={workdir}",
            python, "-I", "-S", "-c", guard, *namespaces, str(workdir), *spec.command,
        ]
        return _run_popen_streaming(
            popen_args=command, cwd=workdir, timeout=spec.timeout, env=env,
            max_output_chars=spec.max_output_chars, runner=self.name, on_output=spec.on_output,
        )


def build_exec_runner(
    runner: str = "local",
    oci_config: OciRunnerConfig | None = None,
    bwrap_config: BwrapRunnerConfig | None = None,
    *,
    firejail_executable: str = "firejail",
    firejail_profile: str = "",
) -> ExecRunner:
    r = (runner or "local").strip().lower()
    if r in {"local"}:
        return LocalRunner()
    if r in {"oci", "docker", "podman", "runsc"}:
        cfg = oci_config or OciRunnerConfig()
        if r in {"docker", "podman"}:
            cfg.executable = r
        return OciRunner(cfg, runtime="runsc" if r == "runsc" else None)
    if r in {"bwrap", "bubblewrap"}:
        return BwrapRunner(bwrap_config or BwrapRunnerConfig())
    if r == "firejail":
        return FirejailRunner(firejail_executable, firejail_profile)
    raise ValueError(f"Unknown exec runner: {runner}")


def run_subprocess(
    command: Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: int = 30,
    shell: bool | None = None,
    env: dict[str, str] | None = None,
    env_allowlist: Sequence[str] | None = None,
    max_output_chars: int = 12000,
    allow_blocked: bool = False,
    on_output: Callable[[str, str], None] | None = None,
) -> ExecResult:
    """Run a subprocess with timeout, stdin disabled, and basic command blocking.

    Best-effort guardrail only, not a security boundary. No sandbox isolation.
    Pass an argv sequence. Shell execution is disabled.
    """
    if shell:
        return ExecResult(False, "", "Shell execution is disabled.", 126, blocked=True)
    effective_on_output = on_output if on_output is not None else get_output_callback()
    spec = ExecSpec(
        command=command,
        cwd=cwd,
        timeout=timeout,
        env=env,
        env_allowlist=env_allowlist,
        max_output_chars=max_output_chars,
        allow_blocked=allow_blocked,
        on_output=effective_on_output,
    )
    return LocalRunner().run(spec)
