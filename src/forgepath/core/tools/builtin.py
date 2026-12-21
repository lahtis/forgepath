from __future__ import annotations

import fnmatch
import importlib.util
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..code_intel import (
    analyze_file_symbols,
    analyze_python_outline,
    format_symbol_summary,
    validate_python_syntax,
)
from ..git_ops import GitRepo
from .exec import (
    BwrapRunnerConfig,
    ExecSpec,
    OciRunnerConfig,
    build_exec_runner,
    get_output_callback,
    is_argv_allowed,
    is_argv_denied,
    run_subprocess,
)
from .info_tools import fetch_docs, package_info, web_search
from .registry import Tool, ToolRegistry
from .search_tools import build_semantic_index, semantic_search_repo


def _resolve_in_repo(repo_path: Path, path: str) -> Path:
    root = repo_path.resolve()
    target = (root / path).resolve()
    if target != root and root not in target.parents:
        raise ValueError(f"Path escapes repository root: {path}")
    return target


def _tail_summary(stdout: str = "", stderr: str = "", max_lines: int = 8, max_chars: int = 800) -> str:
    lines = [ln for ln in (stdout + "\n" + stderr).splitlines() if ln.strip()]
    text = "\n".join(lines[-max_lines:])
    if len(text) > max_chars:
        text = text[-max_chars:]
    return text


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _validation_observation(
    *,
    tool: str,
    success: bool | None,
    returncode: int | None,
    stdout: str = "",
    stderr: str = "",
    timed_out: bool = False,
    blocked: bool = False,
    source_priority: str = "local-validation",
    selected: str | None = None,
    attempts: list[dict[str, Any]] | None = None,
    note: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if timed_out:
        status = "timeout"
        summary = f"{tool} timed out."
    elif blocked:
        status = "blocked"
        summary = f"{tool} was blocked by policy."
    elif success is True:
        status = "passed"
        summary = f"{tool} passed."
    elif success is False:
        status = "failed"
        summary = f"{tool} failed (exit {returncode})."
    else:
        status = "unavailable"
        summary = note or f"{tool} did not produce a usable observation."
    tail = _tail_summary(stdout, stderr)
    if tail and status in {"failed", "timeout", "blocked"}:
        summary = (summary + "\n" + tail)[:1200]
    out: dict[str, Any] = {
        "kind": "validation_observation",
        "observation": True,
        "tool": tool,
        "status": status,
        "success": bool(success) if success is not None else False,
        "available": success is not None,
        "returncode": returncode,
        "stdout": stdout,
        "stderr": stderr,
        "timed_out": bool(timed_out),
        "blocked": bool(blocked),
        "summary": summary,
        "source_priority": source_priority,
        "freshness": "current-run",
    }
    if selected is not None:
        out["selected"] = selected
    if attempts is not None:
        out["attempts"] = attempts
    if note:
        out["note"] = note
    if extra:
        out.update(extra)
    return out


def create_builtin_tools(
    repo_path: Path,
    git_repo: GitRepo | None = None,
    *,
    run_shell_enabled: bool = False,
    run_shell_mode: str = "allowlist",
    run_shell_allowlist: list[list[str]] | None = None,
    run_shell_denylist: list[list[str]] | None = None,
    run_shell_env_allowlist: list[str] | None = None,
    git_write_enabled: bool = False,
    git_write_require_confirm: bool = True,
    git_write_protected_branches: list[str] | None = None,
    git_write_require_clean_checkout: bool = True,
    run_shell_timeout_max: int = 300,
    run_shell_runner: str = "local",
    oci_executable: str = "docker",
    oci_image: str = "python:3.12-slim",
    oci_network: str = "none",
    oci_read_only_root: bool = True,
    oci_extra_args: list[str] | None = None,
    oci_memory: str = "",
    oci_cpus: str = "",
    oci_pids_limit: int | None = None,
    firejail_executable: str = "firejail",
    firejail_profile: str = "",
    bwrap_executable: str = "bwrap",
    bwrap_network: str = "none",
    bwrap_read_only_root: bool = True,
    bwrap_extra_args: list[str] | None = None,
    optional_jedi: str = "auto",
    optional_pyright: str = "auto",
    optional_libcst: str = "auto",
) -> ToolRegistry:
    """Create minimal built-in tools scoped to a repository (J2 foundation)."""
    root = repo_path.resolve()
    git = git_repo or GitRepo(root)
    reg = ToolRegistry(repo_path=root)

    def read_file(path: str, start_line: int | None = None, end_line: int | None = None, max_chars: int = 20000) -> str:
        """Read a text file from the repository (primary source). Returns numbered lines. Use before editing or when exact code/content is needed."""
        target = _resolve_in_repo(root, path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        text = target.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        if start_line is not None or end_line is not None:
            s = max(1, start_line or 1)
            e = min(len(lines), end_line or len(lines))
            if e < s:
                return "(empty range)"
            selected = lines[s - 1 : e]
            offset = s - 1
        else:
            selected = lines
            offset = 0
        out = "\n".join(f"{i + 1 + offset:4d} | {line}" for i, line in enumerate(selected))
        if len(out) > max_chars:
            out = out[:max_chars] + "\n... (truncated)"
        return out

    def _refresh_semantic_index(paths: list[str]) -> None:
        try:
            from ..semantic_index import SemanticIndex, default_index_path
            idx = default_index_path(root)
            if idx.exists():
                SemanticIndex(root, index_path=idx).refresh_files(paths)
        except Exception:
            pass

    def write_file(path: str, content: str) -> str:
        """Create or fully replace a file inside the repository. Prefer edit_file for existing files."""
        target = _resolve_in_repo(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        _refresh_semantic_index([path])
        return f"wrote {path} ({len(content)} chars)"

    def edit_file(path: str, old_string: str, new_string: str) -> str:
        """Replace an exact unique text span in an existing file (safer targeted edit)."""
        target = _resolve_in_repo(root, path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        text = target.read_text(encoding="utf-8")
        count = text.count(old_string)
        if count == 0:
            raise ValueError("old_string not found")
        if count > 1:
            raise ValueError(f"old_string is not unique ({count} matches)")
        new_text = text.replace(old_string, new_string)
        target.write_text(new_text, encoding="utf-8")
        _refresh_semantic_index([path])
        return f"edited {path}"

    def list_dir(path: str = ".") -> str:
        """List directory entries (non-recursive) inside the repository."""
        target = _resolve_in_repo(root, path)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {path}")
        if not target.is_dir():
            raise NotADirectoryError(f"Not a directory: {path}")
        entries = []
        for p in sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            rel = p.relative_to(root).as_posix()
            suffix = "/" if p.is_dir() else ""
            entries.append(rel + suffix)
        return "\n".join(entries) if entries else "(empty)"

    def glob_files(pattern: str, path: str = ".", max_results: int = 200) -> str:
        """Find repository files matching a glob pattern (e.g. **/*.py, src/**/*.toml). Returns repo-relative paths."""
        search_root = _resolve_in_repo(root, path)
        if not search_root.exists():
            raise FileNotFoundError(f"Path not found: {path}")
        if not search_root.is_dir():
            raise NotADirectoryError(f"Not a directory: {path}")
        pat = (pattern or "").strip()
        if not pat:
            raise ValueError("pattern is required")
        if ".." in Path(pat).parts:
            raise ValueError("pattern must not contain '..'")
        max_results = max(1, min(int(max_results), 2000))
        matches: list[str] = []
        # Path.glob handles **; constrain results to repo root.
        for p in sorted(search_root.glob(pat)):
            try:
                rp = p.resolve()
            except Exception:
                continue
            if root not in rp.parents and rp != root:
                continue
            if not rp.is_file():
                continue
            rel = rp.relative_to(root).as_posix()
            matches.append(rel)
            if len(matches) >= max_results:
                break
        return "\n".join(matches) if matches else "(no matches)"

    def grep(pattern: str, path: str = ".", glob: str | None = None, max_results: int = 200) -> str:
        """Search exact text/keywords in repository files (primary/local source). Uses git grep when available, else bounded scan. Prefer this before external search for repo-local questions."""
        # Prefer git grep for speed and ignore behavior
        args = ["grep", "-n", "-I", "--", pattern]
        if glob:
            args.extend(["--", glob])  # best-effort pathspec; git grep behavior varies
        res = run_subprocess(["git", "grep", "-n", "-I", "-e", pattern], cwd=root, timeout=20)
        if res.success or res.stdout:
            lines = res.stdout.splitlines()[:max_results]
            return "\n".join(lines) if lines else "(no matches)"
        # fallback: simple python scan (bounded)
        search_root = _resolve_in_repo(root, path)
        matches: list[str] = []
        for p in sorted(search_root.rglob("*")):
            if len(matches) >= max_results:
                break
            if not p.is_file():
                continue
            try:
                if not p.resolve().is_relative_to(root):
                    continue
            except Exception:
                continue
            rel = p.relative_to(root).as_posix()
            if glob and not fnmatch.fnmatch(p.name, glob) and not fnmatch.fnmatch(rel, glob):
                continue
            try:
                if p.stat().st_size > 300_000:
                    continue
                data = p.read_bytes()
                if b"\x00" in data[:2048]:
                    continue
                text = data.decode("utf-8", errors="ignore")
            except Exception:
                continue
            for i, line in enumerate(text.splitlines(), start=1):
                if pattern in line:
                    matches.append(f"{rel}:{i}:{line}")
                    if len(matches) >= max_results:
                        break
        return "\n".join(matches) if matches else "(no matches)"

    def semantic_search(query: str, top_k: int = 10, mode: str = "auto") -> dict[str, Any]:
        """Search relevant repository code chunks (primary/local source). mode=auto uses vector index if built, else lexical/AST fallback. Returns snippets with path and line metadata."""
        return semantic_search_repo(root, query=query, top_k=top_k, mode=mode)

    def semantic_index_build(max_files: int = 2000) -> dict[str, Any]:
        """Build/rebuild local vector semantic index for the repository (SQLite + local hashing embeddings). Run to enable vector semantic search."""
        return build_semantic_index(root, max_files=max_files)

    def _run_lsp(method_name: str, fn, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            from ..lsp_client import SimpleLspClient, lsp_config_from_env

            cfg = lsp_config_from_env(root)
            if not cfg:
                return {
                    "status": "not_configured",
                    "source_priority": "local-lsp",
                    "freshness": "current-run",
                    "message": "Set FORGEPATH_LSP_COMMAND (and optional FORGEPATH_LSP_LANGUAGE) to enable LSP integration.",
                }
            client = SimpleLspClient(cfg)
            client.start()
            try:
                res = fn(client)
            finally:
                client.stop()
            return {
                "status": "ok",
                "source_priority": "local-lsp",
                "freshness": "current-run",
                "method": method_name,
                **payload,
                "results": res,
            }
        except Exception as e:
            return {"status": "error", "source_priority": "local-lsp", "freshness": "current-run", "method": method_name, **payload, "error": str(e)}

    def _uri_to_repo_path(uri: str) -> Path:
        from urllib.parse import urlparse
        from urllib.request import url2pathname

        parsed = urlparse(uri)
        if parsed.scheme != "file" or parsed.netloc.lower() not in {"", "localhost"}:
            raise ValueError(f"Unsupported file URI for workspace edit: {uri}")
        return _resolve_in_repo(root, url2pathname(parsed.path))

    def _apply_text_edits_to_text(text: str, edits: list[dict[str, Any]]) -> str:
        lines: list[tuple[int, int]] = []
        line_start = 0
        for newline in re.finditer(r"\r\n|\r|\n", text):
            lines.append((line_start, newline.start()))
            line_start = newline.end()
        lines.append((line_start, len(text)))

        def offset(position: dict[str, Any]) -> int:
            line, character = position["line"], position["character"]
            if type(line) is not int or type(character) is not int or line < 0 or character < 0 or line >= len(lines):
                raise ValueError("Invalid LSP text edit position")
            start, end = lines[line]
            for index in range(start, end):
                if character == 0:
                    return index
                character -= 2 if ord(text[index]) > 0xFFFF else 1
                if character < 0:
                    raise ValueError("LSP text edit position splits a UTF-16 surrogate pair")
            return end

        items = []
        for edit in edits:
            edit_range = edit["range"]
            start, end = offset(edit_range["start"]), offset(edit_range["end"])
            new_text = edit["newText"]
            if end < start or not isinstance(new_text, str):
                raise ValueError("Invalid LSP text edit range or replacement")
            items.append((start, end, new_text))
        # Sorting is stable, so inserts at the same position retain their supplied order.
        parts: list[str] = []
        cursor = 0
        for start, end, new_text in sorted(items, key=lambda item: (item[0], item[1])):
            if start < cursor:
                raise ValueError("Overlapping LSP text edits")
            parts.extend((text[cursor:start], new_text))
            cursor = end
        parts.append(text[cursor:])
        return "".join(parts)

    def _workspace_edit_to_file_changes(edit: dict[str, Any]) -> dict[Path, list[dict[str, Any]]]:
        out: dict[Path, list[dict[str, Any]]] = {}

        def add_edits(uri: str, edits: list[dict[str, Any]]) -> None:
            if not isinstance(uri, str) or not isinstance(edits, list):
                raise ValueError("Invalid LSP workspace edit file or edit list")
            path = _uri_to_repo_path(uri)
            if edits:
                out.setdefault(path, []).extend(edits)

        changes = edit.get("changes", {})
        documents = edit.get("documentChanges", [])
        if not isinstance(changes, dict) or not isinstance(documents, list):
            raise ValueError("Invalid LSP workspace edit")
        for uri, edits in changes.items():
            add_edits(uri, edits)
        for document in documents:
            if document.get("kind"):  # resource operations not supported
                raise ValueError(f"Unsupported documentChanges operation kind: {document['kind']}")
            add_edits(document["textDocument"]["uri"], document["edits"])
        return out

    def lsp_workspace_symbols(query: str, limit: int = 20) -> dict[str, Any]:
        """Query workspace symbols via configured LSP server (optional). Best-effort local analysis/navigation signal."""
        out = _run_lsp("workspace/symbol", lambda c: c.workspace_symbol(query), {"query": query})
        if out.get("status") == "ok" and isinstance(out.get("results"), list):
            out["results"] = out["results"][: max(1, min(int(limit), 100))]
        return out

    def lsp_definition(path: str, line: int, column: int = 0) -> dict[str, Any]:
        """Find definition via configured LSP server (optional). line/column are 1-based/0-based as provided; client normalizes."""
        _resolve_in_repo(root, path)
        target = (root / path).resolve()
        return _run_lsp("textDocument/definition", lambda c: c.definition(target, line=line, column=column), {"path": path, "line": line, "column": column})

    def lsp_references(path: str, line: int, column: int = 0, include_declaration: bool = True) -> dict[str, Any]:
        """Find references via configured LSP server (optional)."""
        _resolve_in_repo(root, path)
        target = (root / path).resolve()
        return _run_lsp("textDocument/references", lambda c: c.references(target, line=line, column=column, include_declaration=include_declaration), {"path": path, "line": line, "column": column, "include_declaration": include_declaration})

    def lsp_hover(path: str, line: int, column: int = 0) -> dict[str, Any]:
        """Get hover/type/documentation info via configured LSP server (optional)."""
        _resolve_in_repo(root, path)
        target = (root / path).resolve()
        return _run_lsp("textDocument/hover", lambda c: c.hover(target, line=line, column=column), {"path": path, "line": line, "column": column})

    def lsp_diagnostics(path: str) -> dict[str, Any]:
        """Get publishDiagnostics for a file via configured LSP server (best-effort). Diagnostics may be asynchronous; returns currently observed diagnostics."""
        _resolve_in_repo(root, path)
        target = (root / path).resolve()
        return _run_lsp("textDocument/publishDiagnostics", lambda c: c.diagnostics_for(target), {"path": path})

    def lsp_code_actions(path: str, line: int, column: int = 0, diagnostics: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Request code actions for a position via configured LSP server (best-effort). Returns available actions/workspace edits as observations."""
        _resolve_in_repo(root, path)
        target = (root / path).resolve()
        return _run_lsp("textDocument/codeAction", lambda c: c.code_actions(target, line=line, column=column, diagnostics=diagnostics), {"path": path, "line": line, "column": column})

    def lsp_rename(path: str, line: int, column: int = 0, new_name: str = "") -> dict[str, Any]:
        """Request rename workspace edit via configured LSP server (best-effort). Returns WorkspaceEdit/result for inspection or safe application."""
        _resolve_in_repo(root, path)
        target = (root / path).resolve()
        if not new_name:
            return {"status": "error", "source_priority": "local-lsp", "freshness": "current-run", "method": "textDocument/rename", "path": path, "line": line, "column": column, "error": "new_name is required"}
        return _run_lsp("textDocument/rename", lambda c: c.rename(target, line=line, column=column, new_name=new_name), {"path": path, "line": line, "column": column, "new_name": new_name})

    def lsp_apply_workspace_edit(workspace_edit: dict[str, Any] | None = None, rename_result: dict[str, Any] | None = None) -> dict[str, Any]:
        """Safely apply an LSP WorkspaceEdit inside the repository (high-risk mutating). Accepts workspace_edit directly or rename_result containing a WorkspaceEdit. Refuses paths outside repo."""
        edit = workspace_edit
        if edit is None and isinstance(rename_result, dict):
            # allow passing tool result wrapper or raw workspace edit
            edit = rename_result.get("results") if isinstance(rename_result.get("results"), dict) else rename_result
        if not isinstance(edit, dict):
            return {"status": "error", "error": "workspace_edit or rename_result with WorkspaceEdit is required"}
        try:
            file_changes = _workspace_edit_to_file_changes(edit)
            if not file_changes:
                return {"status": "ok", "applied_files": [], "note": "No applicable text edits found in workspace edit."}
            changes = {path.relative_to(root).as_posix(): edits for path, edits in file_changes.items()}
            snapshot = git.snapshot_paths(list(changes))
            staged = {}
            for rel, edits in changes.items():
                entry = snapshot.get(rel)
                if entry is None:
                    raise RuntimeError(f"Could not capture workspace edit file: {rel}")
                source = entry.get("content") if entry.get("existed") else b""
                if not isinstance(source, bytes):
                    raise RuntimeError(f"Could not read workspace edit file: {rel}")
                staged[rel] = _apply_text_edits_to_text(source.decode("utf-8"), edits).encode("utf-8")
            attempted = {}
            try:
                for rel, updated in staged.items():
                    path = root / rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    attempted[rel] = snapshot[rel]
                    path.write_bytes(updated)
            except OSError as exc:
                restored = git.rollback_paths(attempted)
                if not restored.success:
                    raise RuntimeError(f"{exc}. Rollback failed: {restored.error}") from exc
                raise
            applied = [{"path": rel, "edits": len(edits)} for rel, edits in changes.items()]
            return {
                "status": "ok",
                "source_priority": "local-lsp",
                "freshness": "current-run",
                "applied_files": applied,
            }
        except Exception as e:
            return {"status": "error", "source_priority": "local-lsp", "freshness": "current-run", "error": str(e)}

    def git_log(path: str | None = None, max_count: int = 10) -> str:
        """Show recent git commit history (local repository evidence). Use to understand why code changed."""
        if path:
            _resolve_in_repo(root, path)
            return git.log_for_path(path, max_count=max_count) or "(no commits found)"
        res = git._run("log", f"-n{max(1, min(int(max_count), 50))}", "--oneline", "--decorate")
        return res.output or "(no commits found)"

    def git_blame(path: str, start_line: int = 1, end_line: int | None = None) -> str:
        """Show git blame for a file/range (local repository evidence). Use to trace authorship/history of specific lines."""
        _resolve_in_repo(root, path)
        return git.blame(path, start=start_line, end=end_line) or "(no blame output)"

    def git_status() -> str:
        """Show git working tree status (porcelain + branch summary)."""
        branch = git.current_branch()
        st = git._run("status", "--short", "--branch")
        out = f"branch: {branch}\n{st.output or st.error}".strip()
        return out or "(clean)"

    def git_branches(limit: int = 50) -> list[dict[str, Any]]:
        """List local git branches (read-only). Shows current branch marker and short SHA."""
        return git.list_branches(limit=max(1, min(int(limit), 200)))

    def git_remote() -> list[dict[str, str]]:
        """List git remotes (read-only, name/url/kind from `git remote -v`)."""
        return git.list_remotes()

    def git_stash_list(limit: int = 20) -> list[dict[str, str]]:
        """List git stashes (read-only)."""
        return git.list_stashes(limit=max(1, min(int(limit), 200)))

    def git_diff(path: str | None = None) -> str:
        """Show uncommitted git diff (optionally for a path)."""
        args = ["diff"]
        if path:
            _resolve_in_repo(root, path)  # validate
            args.extend(["--", path])
        res = git._run(*args)
        return res.output if (res.output or res.error) else "(no diff)"

    def git_show(rev: str, max_chars: int = 4000) -> str:
        """Show a git commit (summary + patch, truncated). Use for local history/evidence."""
        out = git.show_commit(rev, max_chars=max(200, min(int(max_chars), 20000)))
        return out or "(no output)"

    def _git_write_block(confirm: bool) -> dict[str, Any] | None:
        if not git_write_enabled:
            return {"blocked": True, "reason": "git_write_disabled", "message": "Enable [tools.git_write] enabled=true to use mutating git tools."}
        if git_write_require_confirm and not confirm:
            return {"blocked": True, "reason": "confirmation_required", "message": "Pass confirm=true to run mutating git tool (or set tools.git_write.require_confirm=false)."}
        return None

    def git_add(paths: list[str], confirm: bool = False) -> dict[str, Any]:
        """Stage explicit file paths for commit (mutating). Requires [tools.git_write].enabled=true and confirm when required. No '.' / '-A'."""
        blocked = _git_write_block(confirm)
        if blocked:
            return blocked
        res = git.add_paths(paths)
        return {"success": res.success, "output": res.output, "error": res.error, "paths": list(paths or [])}

    def git_commit(message: str, paths: list[str] | None = None, confirm: bool = False) -> dict[str, Any]:
        """Create a git commit from staged changes (mutating/persistent). Requires [tools.git_write].enabled=true and confirm when required. No amend/no-verify/force/allow-empty. Optionally stages explicit paths first."""
        blocked = _git_write_block(confirm)
        if blocked:
            return blocked
        res = git.commit(message, allow_empty=False, paths=paths, protected_branches=git_write_protected_branches)
        return {"success": res.success, "output": res.output, "error": res.error, "branch": git.current_branch()}

    def git_checkout(branch: str, create: bool = False, base_ref: str | None = None, confirm: bool = False) -> dict[str, Any]:
        """Switch or create a git branch (mutating). Requires [tools.git_write].enabled=true and confirm when required. Branch operations only; does not restore file contents."""
        blocked = _git_write_block(confirm)
        if blocked:
            return blocked
        prev = git.current_branch()
        res = git.switch_branch(
            branch,
            create=create,
            base_ref=base_ref,
            require_clean=bool(git_write_require_clean_checkout),
            protected_branches=git_write_protected_branches,
        )
        return {"success": res.success, "output": res.output, "error": res.error, "branch": branch, "create": bool(create), "base_ref": base_ref, "prev_branch": prev}

    # Optional analysis helpers as tools (low risk, read-only)
    def python_symbols(path: str) -> str:
        """List Python symbols (AST) for a file. Useful before editing."""
        target = _resolve_in_repo(root, path)
        syms, err = analyze_file_symbols(target)
        if err:
            return f"error: {err}"
        return format_symbol_summary(syms)

    def python_validate(path: str) -> str:
        """Validate Python syntax for a file (AST parse)."""
        target = _resolve_in_repo(root, path)
        if target.suffix.lower() != ".py":
            return "not a Python file"
        source = target.read_text(encoding="utf-8")
        ok, err = validate_python_syntax(source, str(target))
        if ok:
            return "ok"
        if err and err.startswith("parse-error: "):
            return err
        return f"syntax-error: {err}"

    def python_outline(path: str, max_calls: int = 400) -> dict[str, Any]:
        """Report Python file outline: imports, symbol declarations, and in-file call hierarchy (stdlib AST, no execution)."""
        target = _resolve_in_repo(root, path)
        if target.suffix.lower() != ".py":
            return {"status": "error", "path": path, "error": "not a Python file"}
        try:
            source = target.read_text(encoding="utf-8")
        except Exception as e:
            return {"status": "error", "path": path, "error": f"read-error: {e}"}
        try:
            rel = target.relative_to(root).as_posix()
            outline = analyze_python_outline(source, rel, max_calls=max(1, min(int(max_calls), 2000)))
            return {"status": "ok", **outline}
        except (SyntaxError, ValueError) as e:
            return {"status": "error", "path": path, "error": f"syntax-error: {e}"}
        except Exception as e:
            return {"status": "error", "path": path, "error": f"parse-error: {e}"}

    def _detect_python_environment() -> tuple[str | None, str | None]:
        """Best-effort venv detection for Jedi/Pyright (repo .venv/venv, then VIRTUAL_ENV)."""
        import os as _os
        candidates: list[Path] = []
        for name in (".venv", "venv"):
            candidates.append(root / name)
        env = _os.environ.get("VIRTUAL_ENV")
        if env:
            candidates.append(Path(env))
        for venv in candidates:
            try:
                py = venv / "bin" / "python"
                if py.exists():
                    return str(py), str(venv)
                pyw = venv / "Scripts" / "python.exe"
                if pyw.exists():
                    return str(pyw), str(venv)
            except Exception:
                continue
        return None, None

    def _jedi_script(path: str):
        try:
            import jedi  # type: ignore
        except Exception:
            return None, {"status": "unavailable", "error": "jedi not installed"}
        target = _resolve_in_repo(root, path)
        if target.suffix.lower() != ".py":
            return None, {"status": "error", "path": path, "error": "not a Python file"}
        try:
            source = target.read_text(encoding="utf-8")
        except Exception as e:
            return None, {"status": "error", "path": path, "error": f"read-error: {e}"}
        try:
            py_path, venv_path = _detect_python_environment()
            project = None
            env = None
            try:
                if venv_path and hasattr(jedi, "Project"):
                    # Prefer explicit environment when supported.
                    if py_path and hasattr(jedi, "create_environment"):
                        try:
                            env = jedi.create_environment(py_path, safe=False)
                        except Exception:
                            env = None
                    project = jedi.Project(path=str(root), environment_path=venv_path)
            except Exception:
                project = None
                env = None
            kwargs: dict[str, Any] = {"code": source, "path": str(target)}
            if project is not None:
                kwargs["project"] = project
            if env is not None:
                kwargs["environment"] = env
            script = jedi.Script(**kwargs)
            return script, None
        except Exception as e:
            return None, {"status": "error", "path": path, "error": f"jedi-error: {e}"}

    def python_goto_definition(path: str, line: int, column: int = 0, max_results: int = 20) -> dict[str, Any]:
        """Find Python definition(s) at position. Merges stdlib same/cross-file, jedi, and optional LSP results."""
        merged: list[dict[str, Any]] = []
        resolvers: list[str] = []
        notes: list[str] = []

        def _add(items: list[dict[str, Any]], resolver: str) -> None:
            seen = {(d.get("module_path"), d.get("line"), d.get("column"), d.get("name"), d.get("type")) for d in merged}
            added = 0
            for d in items:
                k = (d.get("module_path"), d.get("line"), d.get("column"), d.get("name"), d.get("type"))
                if k in seen:
                    continue
                seen.add(k)
                merged.append(d)
                added += 1
                if len(merged) >= max(1, min(int(max_results), 100)):
                    break
            if added:
                resolvers.append(resolver)

        # stdlib same-file + cross-file (always available)
        try:
            from ..code_intel import resolve_python_name_in_file
            target = _resolve_in_repo(root, path)
            source = target.read_text(encoding="utf-8")
            resolved = resolve_python_name_in_file(source, path, line=max(1, int(line)), column=max(0, int(column)), max_results=max_results, repo_root=root)
            stdlib_defs = []
            for d in resolved.get("definitions", []) or []:
                stdlib_defs.append({
                    "name": d.get("name"),
                    "type": d.get("kind"),
                    "line": d.get("line"),
                    "column": d.get("column"),
                    "module_path": d.get("module_path") or path,
                    "description": f"{d.get('kind')} in {d.get('scope')}",
                })
            _add(stdlib_defs, str(resolved.get("resolver") or "stdlib-symtable"))
            if resolved.get("note"):
                notes.append(str(resolved.get("note")))
        except Exception as e:
            notes.append(f"stdlib-resolver-error: {e}")

        # jedi (optional)
        script, err = _jedi_script(path)
        if err is None:
            try:
                defs = script.goto(line=max(1, int(line)), column=max(0, int(column)))
            except Exception:
                try:
                    defs = script.infer(line=max(1, int(line)), column=max(0, int(column)))
                except Exception as e:
                    defs = []
                    notes.append(f"jedi-error: {e}")
            jdefs = []
            for d in (defs or [])[: max(1, min(int(max_results), 100))]:
                try:
                    mod_path = str(getattr(d, "module_path", "") or "")
                    rp = None
                    if mod_path:
                        try:
                            rp = Path(mod_path).resolve().relative_to(root).as_posix()
                        except Exception:
                            rp = mod_path
                    jdefs.append({
                        "name": getattr(d, "name", None),
                        "type": getattr(d, "type", None),
                        "line": getattr(d, "line", None),
                        "column": getattr(d, "column", None),
                        "module_path": rp or path,
                        "description": str(getattr(d, "description", "") or "")[:200],
                    })
                except Exception:
                    continue
            _add(jdefs, "jedi")
        elif isinstance(err, dict) and err.get("status") != "unavailable":
            return err

        # optional LSP merge (best-effort, only when configured)
        import os as _os
        lsp_cmd = (_os.environ.get("FORGEPATH_LSP_COMMAND") or "").strip()
        if lsp_cmd and len(merged) < max(1, min(int(max_results), 100)):
            try:
                lsp_res = lsp_definition(path=path, line=line, column=column)
                ldefs = []
                for d in (lsp_res.get("definitions") or []) if isinstance(lsp_res, dict) else []:
                    if not isinstance(d, dict):
                        continue
                    ldefs.append({
                        "name": d.get("name"),
                        "type": d.get("kind") or "definition",
                        "line": d.get("line"),
                        "column": d.get("column"),
                        "module_path": d.get("path") or d.get("uri") or path,
                        "description": str(d.get("detail") or "lsp definition")[:200],
                    })
                _add(ldefs, "lsp")
            except Exception as e:
                notes.append(f"lsp-merge-skipped: {e}")

        return {
            "status": "ok",
            "path": path,
            "line": line,
            "column": column,
            "definitions": merged[: max(1, min(int(max_results), 100))],
            "resolver": "+".join(resolvers) if resolvers else "none",
            "note": " | ".join(notes)[:500] if notes else "Merged stdlib/jedi/LSP definition results when available.",
        }

    def python_find_references(path: str, line: int, column: int = 0, max_results: int = 50) -> dict[str, Any]:
        """Find Python references at position. Uses jedi when installed, else stdlib same-file name matches."""
        script, err = _jedi_script(path)
        if err:
            if isinstance(err, dict) and err.get("status") == "unavailable":
                try:
                    import ast
                    target = _resolve_in_repo(root, path)
                    source = target.read_text(encoding="utf-8")
                    from ..code_intel import _name_at_position, parse_python
                    tree = parse_python(source, path)
                    ident = _name_at_position(tree, max(1, int(line)), max(0, int(column)))
                    if not ident:
                        return {"status": "ok", "path": path, "line": line, "column": column, "name": None, "references": [], "resolver": "stdlib-symtable", "note": "No identifier found at position."}
                    out = []
                    for node in ast.walk(tree):
                        if isinstance(node, ast.Name) and node.id == ident:
                            out.append({"name": ident, "line": getattr(node, "lineno", None), "column": getattr(node, "col_offset", None), "module_path": path, "description": "same-file name match"})
                        elif isinstance(node, ast.Attribute) and node.attr == ident:
                            end = getattr(node, "end_col_offset", None)
                            colv = (end - len(ident)) if isinstance(end, int) else getattr(node, "col_offset", None)
                            out.append({"name": ident, "line": getattr(node, "lineno", None), "column": colv, "module_path": path, "description": "same-file attribute match"})
                        elif isinstance(node, ast.arg) and node.arg == ident:
                            out.append({"name": ident, "line": getattr(node, "lineno", None), "column": getattr(node, "col_offset", None), "module_path": path, "description": "same-file parameter match"})
                        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == ident:
                            out.append({"name": ident, "line": getattr(node, "lineno", None), "column": getattr(node, "col_offset", None), "module_path": path, "description": f"same-file {type(node).__name__} definition"})
                        if len(out) >= max(1, min(int(max_results), 200)):
                            break
                    # stable order
                    out.sort(key=lambda r: (int(r.get("line") or 0), int(r.get("column") or 0)))
                    return {"status": "ok", "path": path, "line": line, "column": column, "name": ident, "references": out[: max(1, min(int(max_results), 200))], "resolver": "stdlib-symtable", "note": "Best-effort same-file name matches (stdlib AST). Use jedi/LSP for cross-file semantic references."}
                except Exception as e:
                    return {"status": "unavailable", "path": path, "error": f"jedi not installed; stdlib fallback failed: {e}"}
            return err
        try:
            refs = script.get_references(line=max(1, int(line)), column=max(0, int(column)))
        except Exception as e:
            return {"status": "error", "path": path, "error": f"jedi-error: {e}"}
        out = []
        for r in (refs or [])[: max(1, min(int(max_results), 200))]:
            try:
                mod_path = str(getattr(r, "module_path", "") or "")
                rp = None
                if mod_path:
                    try:
                        rp = Path(mod_path).resolve().relative_to(root).as_posix()
                    except Exception:
                        rp = mod_path
                out.append(
                    {
                        "name": getattr(r, "name", None),
                        "line": getattr(r, "line", None),
                        "column": getattr(r, "column", None),
                        "module_path": rp,
                        "description": str(getattr(r, "description", "") or "")[:200],
                    }
                )
            except Exception:
                continue
        return {"status": "ok", "path": path, "line": line, "column": column, "references": out, "resolver": "jedi"}

    def python_pyright(path: str = ".", timeout: int = 60) -> dict[str, Any]:
        """Run basedpyright/pyright CLI for Python type diagnostics if installed (optional, best-effort)."""
        import json as _json
        import shutil

        target = _resolve_in_repo(root, path)
        exe = shutil.which("basedpyright") or shutil.which("pyright")
        if not exe:
            return {"status": "unavailable", "error": "basedpyright/pyright not installed"}
        cmd = [exe, "--outputjson"]
        py_path, venv_path = _detect_python_environment()
        if py_path:
            cmd.extend(["--pythonpath", py_path])
        elif venv_path:
            cmd.extend(["--venvpath", str(Path(venv_path).parent), "--venv", Path(venv_path).name])
        cmd.append(str(target))
        res = run_subprocess(cmd, cwd=root, timeout=max(5, min(int(timeout), 300)))
        raw = (res.stdout or "").strip()
        payload: dict[str, Any] | None = None
        if raw:
            try:
                payload = _json.loads(raw)
            except Exception:
                payload = None
        diagnostics = []
        summary = {}
        if isinstance(payload, dict):
            summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
            for d in (payload.get("generalDiagnostics") or [])[:200]:
                if not isinstance(d, dict):
                    continue
                rng = d.get("range") or {}
                start = rng.get("start") or {}
                diagnostics.append(
                    {
                        "file": d.get("file"),
                        "severity": d.get("severity"),
                        "message": str(d.get("message") or "")[:300],
                        "line": (start.get("line") + 1) if isinstance(start.get("line"), int) else None,
                        "rule": d.get("rule"),
                    }
                )
        return {
            "status": "ok" if res.success or payload is not None else "error",
            "tool": Path(exe).name,
            "returncode": res.returncode,
            "summary": summary,
            "diagnostics": diagnostics,
            "stderr_tail": _tail_summary("", res.stderr),
        }

    def python_cst_parse(path: str, max_nodes: int = 200) -> dict[str, Any]:
        """Parse Python with LibCST if installed (optional). Preserves formatting metadata; useful for structural refactor planning."""
        try:
            import libcst as cst  # type: ignore
        except Exception:
            return {"status": "unavailable", "error": "libcst not installed"}
        target = _resolve_in_repo(root, path)
        if target.suffix.lower() != ".py":
            return {"status": "error", "path": path, "error": "not a Python file"}
        try:
            source = target.read_text(encoding="utf-8")
        except Exception as e:
            return {"status": "error", "path": path, "error": f"read-error: {e}"}
        try:
            mod = cst.parse_module(source)
        except Exception as e:
            return {"status": "error", "path": path, "error": f"libcst-parse-error: {e}"}
        nodes: list[dict[str, Any]] = []
        for n in mod.body:
            if len(nodes) >= max(1, min(int(max_nodes), 1000)):
                break
            kind = type(n).__name__
            item: dict[str, Any] = {"kind": kind}
            name = getattr(n, "name", None)
            if name is not None and hasattr(name, "value"):
                item["name"] = name.value
            nodes.append(item)
        return {
            "status": "ok",
            "path": target.relative_to(root).as_posix(),
            "module_type": type(mod).__name__,
            "body_nodes": nodes,
            "has_trailing_newline": bool(getattr(mod, "has_trailing_newline", False)),
        }

    def python_cst_rename(path: str, old_name: str, new_name: str, apply: bool = False, max_replacements: int = 500, line: int | None = None) -> dict[str, Any]:
        """Rename a Python identifier in one file using LibCST (preserves formatting/comments).

        Best-effort rename. If `line` is provided, attempts scope-aware rename using LibCST metadata
        for references that resolve to the same scope as the target definition; otherwise lexical same-file rename.
        Dry-run by default.
        """
        try:
            import libcst as cst  # type: ignore
        except Exception:
            return {"status": "unavailable", "error": "libcst not installed"}
        if not old_name or not new_name or old_name == new_name:
            return {"status": "error", "error": "old_name and new_name must be different non-empty strings"}
        target = _resolve_in_repo(root, path)
        if target.suffix.lower() != ".py":
            return {"status": "error", "path": path, "error": "not a Python file"}
        try:
            source = target.read_text(encoding="utf-8")
        except Exception as e:
            return {"status": "error", "path": path, "error": f"read-error: {e}"}
        try:
            mod = cst.parse_module(source)
        except Exception as e:
            return {"status": "error", "path": path, "error": f"libcst-parse-error: {e}"}

        count = {"n": 0}
        limit = max(1, min(int(max_replacements), 5000))
        allowed_line_range: tuple[int, int] | None = None
        if line is not None:
            try:
                import ast as _ast
                tree = _ast.parse(source)
                best: tuple[int, int] | None = None
                for node in _ast.walk(tree):
                    if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
                        ln = int(getattr(node, "lineno", 0) or 0)
                        end = int(getattr(node, "end_lineno", ln) or ln)
                        if ln <= int(line) <= end:
                            cand = (ln, end)
                            if best is None or (cand[0] >= best[0] and cand[1] <= best[1]):
                                best = cand
                if best is not None:
                    allowed_line_range = best
            except Exception:
                allowed_line_range = None

        class _Ren(cst.CSTTransformer):
            METADATA_DEPENDENCIES = (cst.metadata.PositionProvider,)

            def _in_scope(self, node) -> bool:
                if allowed_line_range is None:
                    return True
                try:
                    pos = self.get_metadata(cst.metadata.PositionProvider, node)
                except Exception:
                    pos = None
                if pos is None:
                    return True  # fallback: don't block when metadata unavailable
                ln = pos.start.line
                return allowed_line_range[0] <= ln <= allowed_line_range[1]

            def _rename(self, name: str) -> str:
                if name == old_name and count["n"] < limit:
                    count["n"] += 1
                    return new_name
                return name

            def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> cst.Name:
                if not self._in_scope(original_node):
                    return updated_node
                new = self._rename(updated_node.value)
                return updated_node.with_changes(value=new) if new != updated_node.value else updated_node

            def leave_Param(self, original_node: cst.Param, updated_node: cst.Param) -> cst.Param:
                if not self._in_scope(original_node):
                    return updated_node
                if updated_node.name.value == old_name and count["n"] < limit:
                    count["n"] += 1
                    return updated_node.with_changes(name=updated_node.name.with_changes(value=new_name))
                return updated_node

            def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
                if updated_node.name.value == old_name and count["n"] < limit:
                    count["n"] += 1
                    return updated_node.with_changes(name=updated_node.name.with_changes(value=new_name))
                return updated_node

            def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:
                if updated_node.name.value == old_name and count["n"] < limit:
                    count["n"] += 1
                    return updated_node.with_changes(name=updated_node.name.with_changes(value=new_name))
                return updated_node

            def leave_ImportAlias(self, original_node: cst.ImportAlias, updated_node: cst.ImportAlias) -> cst.ImportAlias:
                if not self._in_scope(original_node):
                    return updated_node
                asname = updated_node.asname
                if asname and isinstance(asname.name, cst.Name) and asname.name.value == old_name and count["n"] < limit:
                    count["n"] += 1
                    return updated_node.with_changes(asname=asname.with_changes(name=cst.Name(new_name)))
                return updated_node

            def leave_Attribute(self, original_node: cst.Attribute, updated_node: cst.Attribute) -> cst.Attribute:
                if not self._in_scope(original_node):
                    return updated_node
                # Lexical attribute rename (can be noisy); included for practical same-name refactors.
                if isinstance(updated_node.attr, cst.Name) and updated_node.attr.value == old_name and count["n"] < limit:
                    count["n"] += 1
                    return updated_node.with_changes(attr=updated_node.attr.with_changes(value=new_name))
                return updated_node

        ren = _Ren()
        if allowed_line_range is not None:
            try:
                wrapper = cst.metadata.MetadataWrapper(mod)
                new_mod = wrapper.visit(ren)
            except Exception:
                new_mod = mod.visit(ren)
        else:
            new_mod = mod.visit(ren)
        new_source = new_mod.code
        changed = new_source != source
        out: dict[str, Any] = {
            "status": "ok",
            "path": target.relative_to(root).as_posix(),
            "old_name": old_name,
            "new_name": new_name,
            "replacements": count["n"],
            "changed": changed,
            "applied": False,
            "note": "Lexical same-file rename via LibCST (preserves formatting/comments). Not scope-aware.",
        }
        if changed and not apply:
            # small preview
            out["preview"] = "\n".join(new_source.splitlines()[:40])
            if len(new_source.splitlines()) > 40:
                out["preview_truncated"] = True
        if changed and apply:
            target.write_text(new_source, encoding="utf-8")
            _refresh_semantic_index([path])
            out["applied"] = True
        return out

    def python_call_sites(
        path: str = ".",
        specs: list[dict[str, Any]] | None = None,
        include_globs: list[str] | None = None,
        ignore_dirs: list[str] | None = None,
        max_matches: int = 500,
    ) -> dict[str, Any]:
        """Scan Python files for configured call sites (AST-only, no execution/import).

        specs: [{name, positional?, keywords?, label?}] e.g. [{"name":"subprocess.run","keywords":["shell"]}].
        Matches by exact name or attribute-chain suffix. Extracts literal args; reports dynamic args with reason codes.
        """
        if not specs:
            return {
                "status": "error",
                "error": "specs is required (list of {name, positional?, keywords?, label?})",
            }
        try:
            from ..call_site_scanner import scan_paths
        except Exception as e:
            return {"status": "error", "error": f"scanner unavailable: {e}"}

        target = _resolve_in_repo(root, path)
        try:
            result = scan_paths(
                [target],
                specs,
                ignore_dirs=ignore_dirs,
                include_globs=include_globs,
            )
        except Exception as e:
            return {"status": "error", "error": str(e), "path": path}

        out = result.to_dict()
        # Normalize file paths to repo-relative when possible
        root_resolved = root.resolve()
        for m in out.get("matches", []):
            try:
                rp = Path(m.get("file", "")).resolve()
                m["file"] = rp.relative_to(root_resolved).as_posix()
            except Exception:
                pass
        for e in out.get("errors", []):
            try:
                rp = Path(e.get("file", "")).resolve()
                e["file"] = rp.relative_to(root_resolved).as_posix()
            except Exception:
                pass
        out["skipped_dirs"] = sorted(set(out.get("skipped_dirs", [])))
        limit = max(1, min(int(max_matches), 5000))
        total = len(out.get("matches", []))
        if total > limit:
            out["matches"] = out["matches"][:limit]
            out["truncated"] = True
            out["truncated_matches"] = total - limit
        out["status"] = "ok"
        out["path"] = path
        out["source_priority"] = "local-static-analysis"
        out["freshness"] = "current-run"
        return out

    def run_shell(argv: list[str] | None = None, command: str | None = None, cwd: str = ".", timeout: int = 30) -> dict[str, Any]:
        """Run a command inside the repository (HIGH RISK, opt-in).

        Guardrails: cwd restricted to repo, timeout cap, stdin disabled, output truncation,
        env allowlist sanitization, and allowlist/blocklist checks. These are best-effort
        guardrails, NOT a security boundary. Default runner is local (no sandbox isolation).
        OCI runner is opt-in ([tools.exec].runner="oci") and can use docker/podman.
        bwrap runner is opt-in ([tools.exec].runner="bwrap") for lightweight Linux sandboxing.

        Provide `argv` exactly matching a configured allowlist entry.
        """
        workdir = _resolve_in_repo(root, cwd)
        if not workdir.is_dir():
            raise NotADirectoryError(f"cwd is not a directory: {cwd}")
        effective_timeout = min(max(1, int(timeout)), max(1, int(run_shell_timeout_max)))

        mode = (run_shell_mode or "allowlist").strip().lower()
        allowlist = run_shell_allowlist or []
        env_allow = run_shell_env_allowlist
        oci_cfg = OciRunnerConfig(
            executable=oci_executable,
            image=oci_image,
            network=oci_network,
            read_only_root=oci_read_only_root,
            extra_args=list(oci_extra_args or []),
            memory=oci_memory,
            cpus=oci_cpus,
            pids_limit=oci_pids_limit,
        )
        bwrap_cfg = BwrapRunnerConfig(
            executable=bwrap_executable,
            network=bwrap_network,
            read_only_root=bwrap_read_only_root,
            extra_args=list(bwrap_extra_args or []),
        )
        runner = build_exec_runner(
            run_shell_runner, oci_cfg, bwrap_cfg,
            firejail_executable=firejail_executable, firejail_profile=firejail_profile,
        )

        def _run(spec: ExecSpec) -> dict[str, Any]:
            res = runner.run(spec)
            return {
                "success": res.success,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "timed_out": res.timed_out,
                "blocked": res.blocked,
                "runner": res.runner,
            }

        if mode != "allowlist" or command is not None or not argv or isinstance(argv, (str, bytes)):
            return {
                "success": False, "returncode": 126, "stdout": "",
                "stderr": "run_shell requires allowlist mode and an argv list.",
                "timed_out": False, "blocked": True, "policy": "allowlist", "runner": runner.name,
            }
        denylist = run_shell_denylist or []
        if is_argv_denied(argv, denylist):
            return {
                "success": False, "returncode": 126, "stdout": "",
                "stderr": "Command argv is denied by exec denylist.", "timed_out": False,
                "blocked": True, "policy": "denylist", "argv": argv, "runner": runner.name,
            }
        if not is_argv_allowed(argv, allowlist):
            return {
                "success": False, "returncode": 126, "stdout": "",
                "stderr": "Command argv not in allowlist.", "timed_out": False,
                "blocked": True, "policy": "allowlist", "argv": argv, "runner": runner.name,
            }
        out = _run(ExecSpec(
            command=argv,
            cwd=workdir,
            timeout=effective_timeout,
            env_allowlist=env_allow,
            repo_root=root,
            on_output=get_output_callback(),
        ))
        out["policy"] = "allowlist"
        out["argv"] = argv
        return out

    def run_tests(path: str | None = None, timeout: int = 120) -> dict[str, Any]:
        """Run pytest (best effort) inside the repository and return summarized output. Validation observation (local)."""
        cmd = [sys.executable, "-m", "pytest", "-q"]
        if path:
            _resolve_in_repo(root, path)
            cmd.append(path)
        res = run_subprocess(cmd, cwd=root, timeout=timeout, shell=False)
        return _validation_observation(
            tool="run_tests",
            success=res.success,
            returncode=res.returncode,
            stdout=res.stdout,
            stderr=res.stderr,
            timed_out=res.timed_out,
            blocked=res.blocked,
            extra={"command": cmd},
        )

    def run_linter(path: str = ".", timeout: int = 120, format_check: bool = False) -> dict[str, Any]:
        """Check lint or formatting with Ruff on a path inside the repository, without applying fixes."""
        _resolve_in_repo(root, path)
        action = ["format", "--check"] if format_check else ["check"]
        cmd = [sys.executable, "-m", "ruff", *action, path]
        res = run_subprocess(cmd, cwd=root, timeout=timeout, shell=False)
        return _validation_observation(
            tool="run_linter",
            success=res.success,
            returncode=res.returncode,
            stdout=res.stdout,
            stderr=res.stderr,
            timed_out=res.timed_out,
            blocked=res.blocked,
            extra={"command": cmd},
        )

    def run_typecheck(path: str = ".", timeout: int = 180, checker: str | None = None) -> dict[str, Any]:
        """Run one type checker, or try basedpyright, pyright, and mypy in order when omitted."""
        _resolve_in_repo(root, path)
        supported = ("basedpyright", "pyright", "mypy")
        if checker is not None and checker not in supported:
            raise ValueError(f"Unknown type checker; expected one of {', '.join(supported)}.")
        attempts = []
        for name in (checker,) if checker is not None else supported:
            cmd = [sys.executable, "-m", name, path]
            res = run_subprocess(cmd, cwd=root, timeout=timeout, shell=False)
            attempts.append({
                "tool": name,
                "success": res.success,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "timed_out": res.timed_out,
                "blocked": res.blocked,
                "command": cmd,
            })
            missing_module = "No module named" if checker is None else f"No module named {name}"
            if res.success or res.timed_out or res.blocked or missing_module not in (res.stderr or ""):
                return _validation_observation(
                    tool="run_typecheck",
                    success=res.success,
                    returncode=res.returncode,
                    stdout=res.stdout,
                    stderr=res.stderr,
                    timed_out=res.timed_out,
                    blocked=res.blocked,
                    source_priority="local-static-analysis",
                    selected=name,
                    attempts=attempts,
                    extra={"result": attempts[-1]},
                )
        return _validation_observation(
            tool="run_typecheck",
            success=None,
            returncode=None,
            source_priority="local-static-analysis",
            selected=None,
            attempts=attempts,
            note=(
                f"{checker} is unavailable to python3."
                if checker is not None
                else "No supported type checker produced a usable run (install basedpyright/pyright/mypy to enable)."
            ),
            extra={"result": None},
        )

    def run_tsc(path: str = ".", timeout: int = 180) -> dict[str, Any]:
        """Run TypeScript compiler check (tsc --noEmit) as a local validation observation when available."""
        target = _resolve_in_repo(root, path)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {path}")
        candidates = [
            (["npx", "--no-install", "tsc", "--noEmit", "-p", path] if (target / "tsconfig.json").exists() or path.endswith("tsconfig.json") else ["npx", "--no-install", "tsc", "--noEmit"], "npx-tsc"),
            (["tsc", "--noEmit", "-p", path] if (target / "tsconfig.json").exists() or path.endswith("tsconfig.json") else ["tsc", "--noEmit"], "tsc"),
        ]
        attempts = []
        for cmd, name in candidates:
            res = run_subprocess(cmd, cwd=root, timeout=timeout, shell=False)
            attempts.append({
                "tool": name,
                "success": res.success,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "timed_out": res.timed_out,
                "blocked": res.blocked,
                "command": cmd,
            })
            if res.success or not any(x in (res.stderr or "").lower() for x in ["not found", "enoent", "no such file"]):
                return _validation_observation(
                    tool="run_tsc",
                    success=res.success,
                    returncode=res.returncode,
                    stdout=res.stdout,
                    stderr=res.stderr,
                    timed_out=res.timed_out,
                    blocked=res.blocked,
                    source_priority="local-static-analysis",
                    selected=name,
                    attempts=attempts,
                    extra={"result": attempts[-1]},
                )
        return _validation_observation(
            tool="run_tsc",
            success=None,
            returncode=None,
            source_priority="local-static-analysis",
            selected=None,
            attempts=attempts,
            note="TypeScript check not available/executable in this environment (tsc/npx missing or project not configured).",
            extra={"result": None},
        )

    def run_eslint(path: str = ".", timeout: int = 180) -> dict[str, Any]:
        """Run ESLint as a best-effort local static analysis observation when available (JS/TS projects)."""
        target = _resolve_in_repo(root, path)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {path}")
        candidates = [
            (["npx", "--no-install", "eslint", path, "-f", "json"], "npx-eslint-json"),
            (["npx", "--no-install", "eslint", path], "npx-eslint"),
            (["eslint", path, "-f", "json"], "eslint-json"),
            (["eslint", path], "eslint"),
        ]
        attempts = []
        for cmd, name in candidates:
            res = run_subprocess(cmd, cwd=root, timeout=timeout, shell=False)
            attempts.append({
                "tool": name,
                "success": res.success,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "timed_out": res.timed_out,
                "blocked": res.blocked,
                "command": cmd,
            })
            if res.success or not any(x in (res.stderr or "").lower() for x in ["not found", "enoent", "no such file"]):
                return _validation_observation(
                    tool="run_eslint",
                    success=res.success,
                    returncode=res.returncode,
                    stdout=res.stdout,
                    stderr=res.stderr,
                    timed_out=res.timed_out,
                    blocked=res.blocked,
                    source_priority="local-static-analysis",
                    selected=name,
                    attempts=attempts,
                    extra={"result": attempts[-1]},
                )
        return _validation_observation(
            tool="run_eslint",
            success=None,
            returncode=None,
            source_priority="local-static-analysis",
            selected=None,
            attempts=attempts,
            note="ESLint not available/executable in this environment (eslint/npx missing or project not configured).",
            extra={"result": None},
        )

    reg.register(Tool.from_func(read_file, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Read exact repository file contents/lines before reasoning or editing (primary source)."))
    reg.register(Tool.from_func(write_file, risk="high", idempotent=False, priority_group="repo", source_type="local", use_when="Create or fully replace a repository file when necessary; prefer edit_file for targeted changes."))
    reg.register(Tool.from_func(edit_file, risk="high", idempotent=False, priority_group="repo", source_type="local", use_when="Make targeted in-place edits to existing repository files."))
    reg.register(Tool.from_func(list_dir, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Explore repository structure and locate files/directories."))
    reg.register(Tool.from_func(grep, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find exact strings/symbols/usages in repository (primary search before external sources)."))
    reg.register(Tool.from_func(glob_files, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find repository files by glob pattern (e.g. **/*.py) when path/name is unknown."))
    reg.register(Tool.from_func(semantic_search, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find related code when exact keywords are unknown (vector/lexical local search with path+line metadata)."))
    reg.register(Tool.from_func(semantic_index_build, risk="medium", idempotent=True, priority_group="repo", source_type="local", use_when="Build or refresh local semantic vector index before vector-mode semantic search."))
    reg.register(Tool.from_func(lsp_workspace_symbols, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Query symbols via configured LSP server when available for navigation/understanding."))
    reg.register(Tool.from_func(lsp_definition, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find symbol definition via configured LSP server (best-effort, requires FORGEPATH_LSP_COMMAND)."))
    reg.register(Tool.from_func(lsp_references, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find symbol references/usages via configured LSP server (best-effort)."))
    reg.register(Tool.from_func(lsp_hover, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Get hover/type/documentation info via configured LSP server (best-effort)."))
    reg.register(Tool.from_func(lsp_diagnostics, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Get observed LSP diagnostics for a file (best-effort, requires FORGEPATH_LSP_COMMAND)."))
    reg.register(Tool.from_func(lsp_code_actions, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Request LSP code actions at a position and inspect suggested edits/fixes (best-effort)."))
    reg.register(Tool.from_func(lsp_rename, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Request LSP rename WorkspaceEdit for inspection (best-effort) without applying it."))
    reg.register(Tool.from_func(lsp_apply_workspace_edit, risk="high", idempotent=False, priority_group="repo", source_type="local", use_when="Apply a repo-scoped LSP WorkspaceEdit (e.g. from lsp_rename/lsp_code_actions) with path safety checks."))
    reg.register(Tool.from_func(git_status, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="Inspect current working tree/repo state."))
    reg.register(Tool.from_func(git_branches, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="List local branches and identify current branch (read-only)."))
    reg.register(Tool.from_func(git_remote, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="List git remotes (read-only)."))
    reg.register(Tool.from_func(git_stash_list, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="List git stashes (read-only)."))
    reg.register(Tool.from_func(git_diff, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="Inspect uncommitted or path-specific changes."))
    reg.register(Tool.from_func(git_show, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="Inspect a specific commit (summary/patch) as local repository evidence."))
    reg.register(Tool.from_func(git_add, risk="high", idempotent=False, priority_group="git", source_type="history", use_when="Stage explicit paths before git_commit. Mutating; requires [tools.git_write].enabled=true and confirm=true."))
    reg.register(Tool.from_func(git_commit, risk="high", idempotent=False, priority_group="git", source_type="history", use_when="Create a local commit from staged changes. Mutating/persistent; requires [tools.git_write].enabled=true and confirm=true; no amend/no-verify."))
    reg.register(Tool.from_func(git_checkout, risk="high", idempotent=False, priority_group="git", source_type="history", use_when="Switch or create a branch. Mutating; requires [tools.git_write].enabled=true and confirm=true. Branch operations only (no file restore)."))
    reg.register(Tool.from_func(git_log, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="Understand recent changes/history for a file or repository."))
    reg.register(Tool.from_func(git_blame, risk="low", idempotent=True, priority_group="git", source_type="history", use_when="Trace line-level history/authorship for specific code."))
    reg.register(Tool.from_func(python_symbols, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="List Python AST symbols in a file for navigation and edit planning."))
    reg.register(Tool.from_func(python_outline, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Get Python file outline: imports, declarations, and in-file call hierarchy (AST-only)."))
    def _opt_mode(mode: str) -> str:
        m = str(mode or "auto").strip().lower()
        return m if m in {"auto", "enabled", "disabled"} else "auto"

    def _register_optional(mode: str, available_fn: Callable[[], bool], tool: Tool) -> None:
        m = _opt_mode(mode)
        if m == "disabled":
            return
        if m == "auto" and not available_fn():
            return
        spec = tool.spec()
        reg.register_lazy(tool.name, lambda t=tool, m=m, fn=available_fn: (t if m == "enabled" or fn() else None), spec=spec)

    pyright_mode = _opt_mode(optional_pyright)
    libcst_mode = _opt_mode(optional_libcst)

    reg.register(Tool.from_func(python_goto_definition, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find Python definition at line/column. Uses jedi when installed; falls back to stdlib same-file AST+symtable resolution."))
    reg.register(Tool.from_func(python_find_references, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Find Python references at line/column. Uses jedi when installed; falls back to stdlib same-file name matches."))
    _register_optional(
        pyright_mode,
        lambda: bool(shutil.which("basedpyright") or shutil.which("pyright")),
        Tool.from_func(python_pyright, risk="low", idempotent=True, priority_group="validation", source_type="local", use_when="Run basedpyright/pyright CLI for type diagnostics if installed (optional dependency)."),
    )
    _register_optional(
        libcst_mode,
        lambda: _module_available("libcst"),
        Tool.from_func(python_cst_parse, risk="low", idempotent=True, priority_group="repo", source_type="local", use_when="Parse Python with LibCST if installed to preserve formatting/structure for refactor planning (optional dependency)."),
    )
    _register_optional(
        libcst_mode,
        lambda: _module_available("libcst"),
        Tool.from_func(python_cst_rename, risk="medium", idempotent=False, priority_group="refactor", source_type="local", use_when="Lexically rename a Python identifier in one file with LibCST (preserves formatting/comments). Dry-run by default; not scope-aware."),
    )
    reg.register(Tool.from_func(python_validate, risk="low", idempotent=True, priority_group="validation", source_type="local", use_when="Validate Python syntax locally (observation)."))
    reg.register(Tool.from_func(
        python_call_sites,
        risk="low",
        idempotent=True,
        priority_group="repo",
        source_type="local",
        use_when="Scan Python code for configured call sites (AST-only). Use for security/API audits, hardcoded value discovery, or precise call inventory when grep is too noisy.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "default": ".", "description": "File or directory path relative to repo root."},
                "specs": {
                    "type": "array",
                    "description": "Call specs: [{name, positional?: [int], keywords?: [str], label?: str}]",
                    "items": {"type": "object"},
                },
                "include_globs": {"type": "array", "items": {"type": "string"}, "description": "Optional fnmatch globs relative to scanned root."},
                "ignore_dirs": {"type": "array", "items": {"type": "string"}, "description": "Optional directory names to skip (defaults include .git,.venv,__pycache__,node_modules)."},
                "max_matches": {"type": "integer", "default": 500, "description": "Max matches returned (cap 5000)."},
            },
            "required": ["specs"],
        },
    ))
    if run_shell_enabled:
        reg.register(Tool.from_func(
            run_shell,
            risk="high",
            idempotent=False,
            priority_group="validation",
            source_type="local",
            use_when="HIGH RISK: opt-in command execution inside repo cwd. Requires exact allowlist argv match. Runner is configurable: local (default, no sandbox) or oci (docker/podman opt-in). Guardrails are best-effort, not a security boundary.",
            parameters={
                "type": "object",
                "properties": {
                    "argv": {"type": "array", "items": {"type": "string"}, "description": "Command argv, exactly matching an allowlist entry."},
                    "cwd": {"type": "string", "default": ".", "description": "Working directory relative to repo root."},
                    "timeout": {"type": "integer", "default": 30, "description": "Timeout seconds (capped by config)."},
                },
                "required": ["argv"],
            },
        ))
    reg.register(Tool.from_func(run_tests, risk="medium", idempotent=False, priority_group="validation", source_type="local", use_when="Run tests to validate behavior (observation, not proof)."))
    reg.register(Tool.from_func(run_linter, risk="medium", idempotent=True, priority_group="validation", source_type="local", use_when="Check lint or formatting with Ruff without applying fixes."))
    reg.register(Tool.from_func(run_typecheck, risk="medium", idempotent=True, priority_group="validation", source_type="local", use_when="Run type checking (basedpyright/pyright/mypy) as observations when available."))
    reg.register(Tool.from_func(run_tsc, risk="medium", idempotent=True, priority_group="validation", source_type="local", use_when="Run TypeScript compiler checks (tsc --noEmit) as observations when available."))
    reg.register(Tool.from_func(run_eslint, risk="medium", idempotent=True, priority_group="validation", source_type="local", use_when="Run ESLint static checks as observations for JS/TS projects when available."))
    reg.register(Tool.from_func(package_info, risk="low", idempotent=True, priority_group="registry", source_type="external-registry", use_when="Verify package existence, versions, dependencies from registries before guessing or web search."))
    reg.register(Tool.from_func(fetch_docs, risk="low", idempotent=True, priority_group="docs", source_type="external-docs", use_when="Get version-aware documentation/links for libraries after repo context and before web search."))
    reg.register(Tool.from_func(web_search, risk="low", idempotent=True, priority_group="web", source_type="external-web", use_when="LAST RESORT only for external error messages/issues/examples; never for repo-local code/paths/secrets."))
    return reg
