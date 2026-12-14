import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class GitResult:
    success: bool
    output: str
    error: str = ""


class GitRepo:
    def __init__(self, repo_path: Path):
        self.repo_path = repo_path.resolve()

    def _run(self, *args: str, strip_output: bool = True) -> GitResult:
        res = subprocess.run(
            ["git", *args],
            cwd=self.repo_path,
            capture_output=True,
            text=True,
        )
        return GitResult(
            success=(res.returncode == 0),
            output=res.stdout.strip() if strip_output else res.stdout,
            error=res.stderr.strip(),
        )

    def create_scratch_notes(self) -> Path:
        """Create a private run notes file in the project's ignored scratch directory."""
        scratch = self.repo_path / "scratch"
        if scratch.is_symlink():
            raise OSError("The scratch directory must be inside the project")
        tracked = self._run("ls-files", "--", "scratch/")
        if not tracked.success or tracked.output:
            raise OSError("The scratch directory must not contain tracked files")
        exclude = self._run("rev-parse", "--git-path", "info/exclude")
        if not exclude.success:
            raise OSError("Could not locate Git's local exclude file")
        exclude_path = self.repo_path / exclude.output
        exclude_path.parent.mkdir(parents=True, exist_ok=True)
        with exclude_path.open("a+", encoding="utf-8") as rules:
            rules.seek(0)
            if "/scratch/" not in rules.read().splitlines():
                rules.write("\n/scratch/\n")
        if not self._run("check-ignore", "--no-index", "--", "scratch/").success:
            raise OSError("Git does not ignore the scratch directory")
        scratch.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=scratch, prefix="run-", suffix=".md", delete=False,
        ) as note:
            return Path(note.name)

    def read_scratch_notes(self) -> str:
        """Read a bounded tail of recent private run notes."""
        scratch = self.repo_path / "scratch"
        if scratch.is_symlink() or not scratch.is_dir():
            return ""
        recent = []
        for path in scratch.glob("run-*.md"):
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                recent.append((info.st_mtime_ns, path))
        blocks = []
        for _, path in sorted(recent, reverse=True)[:3]:
            try:
                with open(path, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as handle:
                    info = os.fstat(handle.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    handle.seek(max(0, info.st_size - 1000))
                    text = handle.read(1000).decode("utf-8", errors="replace").strip()
            except OSError:
                continue
            if text:
                blocks.append(f"{path.name}:\n{text}")
        return "\n\n".join(blocks)

    def is_clean(self) -> bool:
        """Check whether the working tree is clean before running the agent."""
        res = self._run("status", "--porcelain")
        return res.success and res.output == ""

    def tracked_python_paths(self) -> list[str]:
        result = self._run("ls-files", "-z", "--", ":(glob)**/*.py", strip_output=False)
        if not result.success:
            raise RuntimeError("Git could not list tracked Python files")
        return result.output.rstrip("\0").split("\0") if result.output else []

    def copy_working_files_to(self, destination: Path) -> None:
        """Copy present tracked and non-ignored untracked files into a private directory."""
        destination = destination.resolve()
        result = self._run("ls-files", "-z", "--cached", "--others", "--exclude-standard", strip_output=False)
        if not result.success:
            raise RuntimeError(f"Git could not list working files: {result.error}")

        for relative in dict.fromkeys(result.output.rstrip("\0").split("\0")):
            if not relative:
                continue
            source = self.repo_path / relative
            if source.parent.resolve() != source.parent:
                continue
            target = destination / relative
            if source.is_symlink():
                link = source.readlink()
                target_path = Path(os.path.normpath(target.parent / link))
                if (
                    not link.is_absolute()
                    and target_path.is_relative_to(destination)
                    and source.resolve().is_relative_to(self.repo_path)
                ):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.symlink_to(link)
            elif source.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)

    def add_worktree(self, path: Path, *, detach: bool = True) -> GitResult:
        args = ["worktree", "add"]
        if detach:
            args.append("--detach")
        args.extend([str(path), "HEAD"])
        return self._run(*args)

    def remove_worktree(self, path: Path, *, force: bool = True) -> GitResult:
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(str(path))
        return self._run(*args)

    def prepare_candidate_worktree(self, destination: Path) -> str:
        """Prepare isolated candidate directory. Uses git worktree when clean, else copies files.
        Returns mode: 'worktree' or 'copy'."""
        destination = destination.resolve()
        if self.is_clean():
            # git worktree add requires the target path to not already exist.
            if destination.exists():
                try:
                    destination.rmdir()
                except OSError:
                    self.copy_working_files_to(destination)
                    return "copy"
            res = self.add_worktree(destination, detach=True)
            if res.success:
                return "worktree"
            # Fallback to copy on failure.
            if not destination.exists():
                destination.mkdir(parents=True, exist_ok=True)
        self.copy_working_files_to(destination)
        return "copy"

    def current_branch(self) -> str:
        res = self._run("rev-parse", "--abbrev-ref", "HEAD")
        return res.output if res.success else "HEAD"

    def list_branches(self, limit: int = 50) -> list[dict[str, Any]]:
        """List local branches (read-only)."""
        res = self._run("branch", "--format=%(refname:short)	%(HEAD)	%(objectname:short)")
        out: list[dict[str, Any]] = []
        for line in (res.output or "").splitlines():
            if not line.strip():
                continue
            parts = line.split("	")
            name = parts[0].strip()
            head = len(parts) > 1 and parts[1].strip() == "*"
            sha = parts[2].strip() if len(parts) > 2 else ""
            if name:
                out.append({"name": name, "current": head, "sha": sha})
            if len(out) >= max(1, int(limit)):
                break
        return out

    def list_remotes(self) -> list[dict[str, str]]:
        """List remotes (read-only, name + fetch/push URL)."""
        res = self._run("remote", "-v")
        out: list[dict[str, str]] = []
        for line in (res.output or "").splitlines():
            # name	url (fetch|push)
            m = re.match(r"^(\S+)\s+(\S+)\s+\((fetch|push)\)\s*$", line.strip())
            if not m:
                continue
            out.append({"name": m.group(1), "url": m.group(2), "kind": m.group(3)})
        return out

    def list_stashes(self, limit: int = 20) -> list[dict[str, str]]:
        """List stashes (read-only)."""
        lim = max(1, min(int(limit), 200))
        res = self._run("stash", "list", f"-n{lim}", "--format=%gd	%gs")
        out: list[dict[str, str]] = []
        for line in (res.output or "").splitlines():
            if not line.strip():
                continue
            ref, _, subject = line.partition("	")
            out.append({"ref": ref.strip(), "subject": subject.strip()})
        return out

    def generate_agent_branch_name(self, prompt: str = "", prefix: str = "agent") -> str:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", prompt.lower()).strip("-")[:30].strip("-")
        if slug:
            return f"{prefix}/{ts}-{slug}"
        return f"{prefix}/{ts}"

    def create_agent_branch(self, branch_name: str) -> GitResult:
        """Create and switch to a branch for agent changes."""
        return self._run("checkout", "-b", branch_name)

    def _validate_branch_ref(self, ref: str, *, label: str = "branch") -> str | None:
        r = (ref or "").strip()
        if not r:
            return f"{label} name is required"
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/-]{0,99}", r):
            return f"Unsafe {label} name: {r}"
        if ".." in r or r.endswith(".lock") or r.endswith("/") or "//" in r or "@{" in r:
            return f"Unsafe {label} name: {r}"
        return None

    def add_paths(self, paths: list[str]) -> GitResult:
        """Stage explicit repo paths (no shell globs, no '.' or '-A')."""
        clean: list[str] = []
        deny = {".env", ".env.local", ".envrc"}
        for p in paths or []:
            s = str(p).strip().replace("\\", "/")
            if not s:
                continue
            if s in {".", ".."} or s.startswith("-"):
                return GitResult(False, "", f"Refusing unsafe path: {s}")
            base = Path(s).name
            if base in deny or base.startswith(".env.") or s.endswith(".pem") or s.endswith(".key"):
                return GitResult(False, "", f"Refusing potentially secret path: {s}")
            # validate path stays in repo
            try:
                rp = (self.repo_path / s).resolve()
                root = self.repo_path.resolve()
                if rp != root and root not in rp.parents:
                    return GitResult(False, "", f"Path escapes repository root: {s}")
            except Exception:
                return GitResult(False, "", f"Invalid path: {s}")
            clean.append(s)
        if not clean:
            return GitResult(False, "", "No paths provided")
        return self._run("add", "--", *clean)

    def commit(self, message: str, *, allow_empty: bool = False, paths: list[str] | None = None,
               protected_branches: list[str] | None = None) -> GitResult:
        """Create a commit from staged (or explicitly provided) changes. No amend/no-verify/force."""
        if allow_empty:
            return GitResult(False, "", "Empty commits are not allowed")
        msg = (message or "").strip()
        if not msg:
            return GitResult(False, "", "Commit message is required")
        if msg.startswith("-"):
            return GitResult(False, "", "Commit message must not start with '-'")
        if len(msg) > 500:
            return GitResult(False, "", "Commit message too long (max 500 chars)")
        branch = self.current_branch()
        protected = set(protected_branches or ["main", "master"])
        if branch in protected or branch == "HEAD":
            return GitResult(False, "", f"Refusing commit on protected/detached branch: {branch}")
        if paths is not None:
            add_res = self.add_paths(paths)
            if not add_res.success:
                return add_res
        # ensure there is something staged
        staged = self._run("diff", "--cached", "--name-only")
        if not (staged.output or "").strip():
            return GitResult(False, "", "No staged changes to commit")
        return self._run("commit", "-m", msg)

    def switch_branch(self, name: str, *, create: bool = False, base_ref: str | None = None,
                      require_clean: bool = True, protected_branches: list[str] | None = None) -> GitResult:
        """Switch/create branch safely (no force, no path restore)."""
        err = self._validate_branch_ref(name, label="branch")
        if err:
            return GitResult(False, "", err)
        branch = (name or "").strip()
        if base_ref is not None:
            if not create:
                return GitResult(False, "", "base_ref is only allowed when create=True")
            err2 = self._validate_branch_ref(base_ref, label="base_ref")
            if err2:
                # allow commit SHAs / refs like origin/main? keep strict for now
                if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._/\-]{0,120}", base_ref.strip()) or ".." in base_ref:
                    return GitResult(False, "", err2)
        if require_clean and not self.is_clean():
            return GitResult(False, "", "Working tree is not clean; refusing branch switch/create")
        prev = self.current_branch()
        protected = set(protected_branches or [])
        # switching is allowed; creating with protected name is not
        if create and branch in protected:
            return GitResult(False, "", f"Refusing to create protected branch name: {branch}")
        if create:
            args = ["checkout", "-b", branch]
            if base_ref:
                args.append(base_ref.strip())
            res = self._run(*args)
        else:
            res = self._run("checkout", branch)
        if res.success:
            res.output = (res.output + f"\nprev_branch={prev}").strip()
        return res

    def ensure_agent_branch(self, prompt: str = "", branch_name: str | None = None) -> tuple[bool, str, str]:
        """Create or switch to an agent branch. Return success, branch, and error."""
        name = branch_name or self.generate_agent_branch_name(prompt)
        res = self.create_agent_branch(name)
        if res.success:
            return True, name, ""
        # If the branch already exists, try to switch to it.
        res2 = self._run("checkout", name)
        if res2.success:
            return True, name, ""
        err = res.error or res.output or res2.error or res2.output or "unknown error"
        return False, name, err

    def apply_patch(self, diff_text: str, check_only: bool = False) -> GitResult:
        """
        Apply a unified diff to the working tree.
        When check_only=True, run git apply --check without modifying files.
        Returns a clear error when context lines do not match so the agent can retry.
        """
        if not diff_text.endswith("\n"):
            diff_text += "\n"

        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".patch", delete=False) as tmp:
            tmp.write(diff_text)
            tmp_path = Path(tmp.name)

        try:
            # --recount fixes often-miscalculated hunk line counts from models.
            args = ["apply", "--recount", "--whitespace=nowarn"]
            if check_only:
                args.append("--check")
            args.append(str(tmp_path))
            res = self._run(*args)
            if res.success and not check_only:
                self._refresh_semantic_index_for_diff(diff_text)
            return res
        finally:
            tmp_path.unlink(missing_ok=True)

    def _refresh_semantic_index_for_diff(self, diff_text: str) -> None:
        """Best-effort: refresh semantic index entries for files touched by an applied diff."""
        try:
            from .semantic_index import SemanticIndex, default_index_path
            idx_path = default_index_path(self.repo_path)
            if not idx_path.exists():
                return
            paths: list[str] = []
            for line in (diff_text or "").splitlines():
                if line.startswith("+++ b/"):
                    p = line[6:].strip()
                    if p and p != "/dev/null":
                        paths.append(p)
                elif line.startswith("--- a/"):
                    p = line[6:].strip()
                    if p and p != "/dev/null":
                        paths.append(p)
            unique_paths = list(dict.fromkeys(paths))
            if unique_paths:
                SemanticIndex(self.repo_path, index_path=idx_path).refresh_files(unique_paths)
        except Exception:
            return

    def get_diff(self, *, include_untracked: bool = True) -> str:
        """Return current changes for display or review.

        Untracked files are included by default (as new-file diffs) because a
        plain ``git diff`` hides files the agent just created, which made an
        applied patch look empty.
        """
        res = self._run("diff")
        parts = [res.output] if res.output else []
        if include_untracked:
            parts.extend(self._untracked_diffs())
        return "\n".join(part for part in parts if part.strip())

    def _untracked_diffs(self) -> list[str]:
        """Render untracked, non-ignored files as new-file unified diffs."""
        listing = self._run("ls-files", "-z", "--others", "--exclude-standard", strip_output=False)
        if not listing.success or not listing.output:
            return []
        diffs: list[str] = []
        for relative in dict.fromkeys(listing.output.rstrip("\0").split("\0")):
            if not relative:
                continue
            target = self.repo_path / relative
            if not target.is_file() or target.is_symlink():
                continue
            res = self._run(
                "diff", "--no-index", "--src-prefix=a/", "--dst-prefix=b/",
                "--", "/dev/null", relative, strip_output=False,
            )
            text = res.output.rstrip("\n")
            if text:
                diffs.append(text)
        return diffs

    def rollback_uncommitted(self) -> GitResult:
        """Restore tracked files after validation fails.

        WARNING: restores ALL tracked uncommitted changes in the worktree.
        Prefer rollback_paths() for agent-scoped recovery.
        """
        return self._run("checkout", "--", ".")

    def _rollback_target(self, rel: str) -> Path:
        path = self.repo_path / rel
        parent = path.parent.resolve()
        if path.name in {"", ".."} or not parent.is_relative_to(self.repo_path):
            raise ValueError("path escapes repository root")
        # The final component can be a symlink that must be captured or removed as-is.
        return parent / path.name

    def snapshot_paths(self, paths: list[str]) -> dict[str, dict[str, object]]:
        """Capture file state for agent-scoped rollback.

        For each path, records whether it existed and its bytes/content marker.
        Paths are repo-relative.
        """
        snap: dict[str, dict[str, object]] = {}
        for rel in paths:
            try:
                p = self._rollback_target(rel)
                mode = p.lstat().st_mode
                if stat.S_ISLNK(mode):
                    entry: dict[str, object] = {"existed": True, "link": os.readlink(p)}
                elif stat.S_ISREG(mode):
                    entry = {"existed": True, "mode": stat.S_IMODE(mode)}
                    try:
                        entry["content"] = p.read_bytes()
                    except OSError:
                        entry["content"] = None
                else:
                    entry = {"existed": True}
            except FileNotFoundError:
                entry = {"existed": False}
            except (OSError, RuntimeError, ValueError):
                continue
            snap[rel] = entry
        return snap

    def rollback_paths(self, snapshot: dict[str, dict[str, object]]) -> GitResult:
        """Restore only paths captured in snapshot.

        - existed before: restore previous bytes
        - did not exist before: remove file if it exists now (agent-created)
        Returns success if all operations succeeded; collects errors in output.
        """
        errors: list[str] = []
        for rel, entry in snapshot.items():
            try:
                p = self._rollback_target(rel)
                if not entry.get("existed"):
                    p.unlink(missing_ok=True)
                    continue
                link = entry.get("link")
                if isinstance(link, str):
                    if not p.is_symlink() or os.readlink(p) != link:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        p.unlink(missing_ok=True)
                        p.symlink_to(link)
                    continue
                content = entry.get("content")
                if not isinstance(content, bytes):
                    errors.append(f"{rel}: missing snapshot content")
                    continue
                p.parent.mkdir(parents=True, exist_ok=True)
                if p.is_symlink():
                    p.unlink()
                p.write_bytes(content)
                mode = entry.get("mode")
                if isinstance(mode, int):
                    p.chmod(mode)
            except (OSError, RuntimeError, ValueError) as exc:
                errors.append(f"{rel}: restore failed: {exc}")
        if errors:
            return GitResult(success=False, output="", error="; ".join(errors))
        return GitResult(success=True, output="ok")

    def grep_symbol(self, symbol: str) -> str:
        """Find references to a function or variable throughout the project."""
        res = self._run("grep", "-n", symbol)
        return res.output if res.success else ""

    def grep_paths(self, symbol: str) -> list[str]:
        """Find tracked text files containing a literal symbol."""
        res = subprocess.run(
            ["git", "grep", "-I", "-l", "-z", "-F", "-e", symbol, "--"],
            cwd=self.repo_path,
            capture_output=True,
        )
        if res.returncode != 0:
            return []
        return [os.fsdecode(path) for path in res.stdout.split(b"\0") if path]

    def blame(self, rel_path: str, start: int | None = None, end: int | None = None) -> str:
        """Return git blame for a file or line range (best effort)."""
        args = ["blame", "--line-porcelain"]
        if start is not None and end is not None and start > 0 and end >= start:
            args.extend(["-L", f"{start},{end}"])
        args.extend(["--", rel_path])
        res = self._run(*args)
        if res.success:
            return res.output
        # Fallback to compact blame if porcelain not available/parsed elsewhere
        args = ["blame"]
        if start is not None and end is not None and start > 0 and end >= start:
            args.extend(["-L", f"{start},{end}"])
        args.extend(["--", rel_path])
        res = self._run(*args)
        return res.output if res.success else ""

    def log_search(self, pattern: str, max_count: int = 5) -> str:
        """Search commit diffs for a pattern (git log -S)."""
        if not pattern:
            return ""
        res = self._run(
            "log",
            f"-S{pattern}",
            "-n",
            str(max_count),
            "--date=short",
            "--pretty=format:%h %ad %s",
        )
        return res.output if res.success else ""

    def log_for_path(self, rel_path: str, max_count: int = 5) -> str:
        """Recent commits affecting a path."""
        res = self._run(
            "log",
            "-n",
            str(max_count),
            "--date=short",
            "--pretty=format:%h %ad %s",
            "--",
            rel_path,
        )
        return res.output if res.success else ""

    def show_commit(self, rev: str, max_chars: int = 4000) -> str:
        """Show commit summary/patch (truncated)."""
        res = self._run("show", "--date=short", "--format=fuller", "--unified=3", rev)
        if not res.success:
            return ""
        out = res.output
        if len(out) > max_chars:
            out = out[:max_chars] + "\n... (commit truncated)"
        return out
