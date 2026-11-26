import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass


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

    def current_branch(self) -> str:
        res = self._run("rev-parse", "--abbrev-ref", "HEAD")
        return res.output if res.success else "HEAD"

    def generate_agent_branch_name(self, prompt: str = "", prefix: str = "agent") -> str:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", prompt.lower()).strip("-")[:30].strip("-")
        if slug:
            return f"{prefix}/{ts}-{slug}"
        return f"{prefix}/{ts}"

    def create_agent_branch(self, branch_name: str) -> GitResult:
        """Luo ja vaihtaa uuteen haaraan agentin muutoksia varten."""
        return self._run("checkout", "-b", branch_name)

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
            return res
        finally:
            tmp_path.unlink(missing_ok=True)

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

    def snapshot_paths(self, paths: list[str]) -> dict[str, dict[str, object]]:
        """Capture file state for agent-scoped rollback.

        For each path, records whether it existed and its bytes/content marker.
        Paths are repo-relative.
        """
        snap: dict[str, dict[str, object]] = {}
        root = self.repo_path
        for rel in paths:
            p = (root / rel).resolve()
            try:
                p.relative_to(root)
            except Exception:
                continue
            existed = p.exists() and p.is_file()
            entry: dict[str, object] = {"existed": existed}
            if existed:
                try:
                    entry["content"] = p.read_bytes()
                except Exception:
                    entry["content"] = None
            snap[rel] = entry
        return snap

    def rollback_paths(self, snapshot: dict[str, dict[str, object]]) -> GitResult:
        """Restore only paths captured in snapshot.

        - existed before: restore previous bytes
        - did not exist before: remove file if it exists now (agent-created)
        Returns success if all operations succeeded; collects errors in output.
        """
        errors: list[str] = []
        root = self.repo_path
        for rel, entry in snapshot.items():
            p = (root / rel).resolve()
            try:
                p.relative_to(root)
            except Exception:
                errors.append(f"{rel}: escapes repo root")
                continue
            existed = bool(entry.get("existed"))
            if existed:
                content = entry.get("content")
                if content is None:
                    errors.append(f"{rel}: missing snapshot content")
                    continue
                try:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    with open(p, "wb") as f:
                        f.write(content)  # type: ignore[arg-type]
                except Exception as e:
                    errors.append(f"{rel}: restore failed: {e}")
            else:
                # file did not exist before agent touched it
                if p.exists() or p.is_symlink():
                    try:
                        if p.is_dir() and not p.is_symlink():
                            errors.append(f"{rel}: expected file but found directory")
                        else:
                            p.unlink()
                    except Exception as e:
                        errors.append(f"{rel}: remove failed: {e}")
        if errors:
            return GitResult(success=False, output="", error="; ".join(errors))
        return GitResult(success=True, output="ok")

    def grep_symbol(self, symbol: str) -> str:
        """Etsii kaikki viittaukset funktioon tai muuttujaan koko projektista."""
        res = self._run("grep", "-n", symbol)
        return res.output if res.success else ""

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
