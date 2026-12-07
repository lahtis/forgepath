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

    def is_clean(self) -> bool:
        """Tarkistaa, onko työhakemisto puhdas ennen agentin ajoa."""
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
        """Luo ja vaihtaa uuteen haaraan agentin muutoksia varten."""
        return self._run("checkout", "-b", branch_name)

    def add_paths(self, paths: list[str]) -> GitResult:
        """Stage explicit repo paths (no shell globs)."""
        clean: list[str] = []
        for p in paths or []:
            s = str(p).strip()
            if not s:
                continue
            if s.startswith("-") or s in {".", ".."}:
                return GitResult(False, "", f"Refusing unsafe path: {s}")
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

    def commit(self, message: str, *, allow_empty: bool = False) -> GitResult:
        """Create a commit from staged changes. No amend/no-verify/force flags."""
        msg = (message or "").strip()
        if not msg:
            return GitResult(False, "", "Commit message is required")
        if "\n" in msg and len(msg) > 5000:
            return GitResult(False, "", "Commit message too large")
        args = ["commit", "-m", msg]
        if allow_empty:
            args.append("--allow-empty")
        return self._run(*args)

    def switch_branch(self, name: str, *, create: bool = False) -> GitResult:
        """Switch/create branch safely (no force, no path restore)."""
        branch = (name or "").strip()
        if not branch:
            return GitResult(False, "", "Branch name is required")
        if branch.startswith("-") or any(c.isspace() for c in branch) or ".." in branch or "@" in branch and branch == "@":
            return GitResult(False, "", f"Unsafe branch name: {branch}")
        if create:
            return self._run("checkout", "-b", branch)
        return self._run("checkout", branch)

    def ensure_agent_branch(self, prompt: str = "", branch_name: str | None = None) -> tuple[bool, str, str]:
        """Luo/switchaa agenttihaaraan. Palauttaa (ok, haara, virhe)."""
        name = branch_name or self.generate_agent_branch_name(prompt)
        res = self.create_agent_branch(name)
        if res.success:
            return True, name, ""
        # Jos haara on jo olemassa, yritä vaihtaa siihen
        res2 = self._run("checkout", name)
        if res2.success:
            return True, name, ""
        err = res.error or res.output or res2.error or res2.output or "tuntematon virhe"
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
            # de-dupe
            seen = set(); uniq = []
            for p in paths:
                if p in seen: continue
                seen.add(p); uniq.append(p)
            if uniq:
                SemanticIndex(self.repo_path, index_path=idx_path).refresh_files(uniq)
        except Exception:
            return

    def get_diff(self) -> str:
        """Palauttaa nykyiset muutokset näyttöä tai katselmointia varten."""
        res = self._run("diff")
        return res.output

    def rollback_uncommitted(self) -> GitResult:
        """Peruu kaikki tallentamattomat muutokset jos testi tai kääntäjä hylkää ne.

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
        """Etsii kaikki viittaukset funktioon tai muuttujaan koko projektista."""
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
