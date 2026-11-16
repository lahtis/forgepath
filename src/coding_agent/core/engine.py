import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Generator

from . import prompts
from .context import build_repo_map, extract_task_keywords, read_files_for_context, select_files_for_task
from .code_intel import analyze_file_symbols, format_symbol_summary
from .git_ops import GitRepo
from .observability import end_request, start_request
from .router import ModelRouter
from .tools import Tool
from .tools.builtin import create_builtin_tools


@dataclass
class AgentEvent:
    type: str  # "status", "plan", "patch", "success", "error"
    message: str
    data: str = ""


class CodingAgentEngine:
    def __init__(self, repo_path: Path, router: ModelRouter):
        self.repo_path = repo_path.resolve()
        self.git = GitRepo(self.repo_path)
        self.router = router

    @staticmethod
    def _extract_diff(content: str) -> str:
        text = content.strip()
        if "```diff" in text:
            parts = text.split("```diff", 1)[1].split("```", 1)
            return parts[0].strip() if parts else ""
        if "```" in text:
            parts = text.split("```", 1)[1].split("```", 1)
            return parts[0].strip() if parts else ""
        return text

    @staticmethod
    def _looks_like_unified_diff(diff_text: str) -> bool:
        if not diff_text.strip():
            return False
        patterns = [r"^diff --git ", r"^--- ", r"^\+\+\+ ", r"^@@ "]
        return any(re.search(p, diff_text, re.MULTILINE) for p in patterns)

    @staticmethod
    def _context_snippet(file_context: str, max_chars: int = 3000) -> str:
        if len(file_context) <= max_chars:
            return file_context
        return file_context[:max_chars] + "\n... (context truncated)"

    def _has_role(self, role: str) -> bool:
        chains = getattr(self.router, "role_chains", None) or {}
        return role in chains

    def _review_diff(self, prompt: str, plan_desc: str, diff_text: str, repo_evidence: str = ""):
        """Returns (approved, feedback). If no reviewer role is configured, approve."""
        if not self._has_role("reviewer"):
            return True, ""
        system = prompts.SYSTEM_REVIEWER
        user = prompts.USER_REVIEWER.format(
            prompt=prompt,
            plan_desc=plan_desc,
            diff_text=diff_text,
            repo_evidence=repo_evidence or "No additional repository evidence.",
        )
        resp = self.router.complete("reviewer", system, user)
        content = (resp.content or "").strip()
        upper = content.upper()
        if upper.startswith("APPROVED"):
            return True, content
        if upper.startswith("CHANGES"):
            return False, content
        # Unclear response: approve but keep the note
        return True, content

    def _build_repo_evidence(self, prompt: str, selected_files: list[str], max_chars: int = 6000) -> str:
        """Collect lightweight repo evidence: git history and Python AST symbol summaries."""
        sections: list[str] = []
        total = 0

        def add(title: str, body: str) -> None:
            nonlocal total
            body = (body or "").strip()
            if not body:
                return
            block = f"## {title}\n{body}\n"
            if total + len(block) > max_chars:
                remaining = max_chars - total
                if remaining <= 0:
                    return
                block = block[:remaining] + "\n... (evidence truncated)\n"
                sections.append(block)
                total = max_chars
                return
            sections.append(block)
            total += len(block)

        # Git history by selected files
        for rel in selected_files[:6]:
            if total >= max_chars:
                break
            try:
                hist = self.git.log_for_path(rel, max_count=3)
            except Exception:
                hist = ""
            if hist:
                add(f"Recent commits for {rel}", hist)

        # Git history by task keywords (log -S)
        keywords = extract_task_keywords(prompt, max_keywords=4)
        for kw in keywords:
            if total >= max_chars:
                break
            try:
                hits = self.git.log_search(kw, max_count=3)
            except Exception:
                hits = ""
            if hits:
                add(f"Commits matching '{kw}' (git log -S)", hits)

        # AST symbol summaries for selected Python files
        for rel in selected_files[:8]:
            if total >= max_chars:
                break
            path = (self.repo_path / rel)
            if path.suffix != ".py":
                continue
            try:
                symbols, err = analyze_file_symbols(path)
            except Exception:
                symbols, err = [], "analysis-error"
            if err and err != "not-python":
                add(f"Symbols for {rel}", f"(unavailable: {err})")
            elif symbols:
                add(f"Symbols for {rel}", format_symbol_summary(symbols))

        evidence = "\n".join(sections).strip()
        if not evidence:
            return "No additional repository evidence available (source priority: repository files/context first)."
        header = "Source notes: prefer repository files and provided context; git history/symbols are supporting evidence.\n\n"
        return (header + evidence)[:max_chars]

    @staticmethod
    def _parse_tool_action(text: str):
        raw = (text or "").strip()
        if raw.startswith("```"):
            # try to extract json block
            if "```json" in raw:
                raw = raw.split("```json", 1)[1].split("```", 1)[0].strip()
            else:
                raw = raw.split("```", 1)[1].split("```", 1)[0].strip()
        try:
            obj = json.loads(raw)
        except Exception:
            return None, raw
        if isinstance(obj, dict) and ("tool" in obj or "final" in obj):
            return obj, raw
        return None, raw

    def _build_tool_registry(self, dry_run: bool = False):
        reg = create_builtin_tools(self.repo_path, self.git)
        if dry_run:
            # Disable mutating/executing tools in dry-run tool loop
            for name in ["write_file", "edit_file", "run_shell", "run_tests", "run_linter", "lsp_apply_workspace_edit"]:
                if reg.get(name):
                    # replace with guard
                    def _blocked(name=name, **kwargs):
                        raise RuntimeError(f"Tool '{name}' is disabled in --dry-run mode")
                    reg.register(Tool.from_func(_blocked, name=name, description=f"Disabled in dry-run: {name}", risk="high", idempotent=True))
        return reg

    def run_tool_loop(
        self,
        prompt: str,
        *,
        dry_run: bool = False,
        no_branch: bool = False,
        max_steps: int = 12,
    ) -> Generator[AgentEvent, None, None]:
        trace_started = False
        try:
            from .observability import get_current_trace
            if get_current_trace() is None:
                start_request()
                trace_started = True
        except Exception:
            trace_started = False
        try:
            yield from self._run_tool_loop_impl(prompt, dry_run=dry_run, no_branch=no_branch, max_steps=max_steps)
        finally:
            if trace_started:
                try:
                    end_request()
                except Exception:
                    pass

    def _run_tool_loop_impl(
        self,
        prompt: str,
        *,
        dry_run: bool = False,
        no_branch: bool = False,
        max_steps: int = 12,
    ) -> Generator[AgentEvent, None, None]:
        if not self.git.is_clean():
            yield AgentEvent("status", "Warning: Git working tree is not clean.")
        yield AgentEvent("status", f"Current branch: {self.git.current_branch()}")
        yield AgentEvent("status", "Building repository map...")
        repo_map = build_repo_map(self.repo_path)
        yield AgentEvent("status", f"Repository map ready: {repo_map.file_count} files (Python: {repo_map.python_file_count}).")
        try:
            repo_evidence = self._build_repo_evidence(prompt, [], max_chars=4000)
        except Exception:
            repo_evidence = "No additional repository evidence available."
        if dry_run:
            yield AgentEvent("status", "Tool loop dry-run: mutating/execution tools are disabled.")

        # In normal mode, create/switch branch before mutating actions can happen
        if not dry_run and not no_branch:
            ok, branch, err = self.git.ensure_agent_branch(prompt)
            if ok:
                yield AgentEvent("status", f"Using agent branch: {branch}")
            else:
                yield AgentEvent("error", f"Failed to create/switch to agent branch: {err}")
                return

        reg = self._build_tool_registry(dry_run=dry_run)
        tool_specs_json = json.dumps(reg.specs(), ensure_ascii=False)
        system = prompts.SYSTEM_TOOL_LOOP
        user = prompts.USER_TOOL_LOOP.format(
            prompt=prompt,
            repo_map=repo_map.summary,
            repo_evidence=repo_evidence,
            tool_specs=tool_specs_json,
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        scratchpad: list[str] = []
        _tool_observations: list[dict[str, Any]] = []
        yield AgentEvent("status", f"Starting tool loop (max {max_steps} steps)...")
        for step in range(1, max_steps + 1):
            if scratchpad and step > 1 and (step == 2 or step % 3 == 0):
                # periodic compact scratchpad as a user message to preserve key observations within budget
                compact = "Scratchpad (recent observations, compact):\n- " + "\n- ".join(scratchpad[-8:])
                messages.append({"role": "user", "content": compact[:4000]})
            yield AgentEvent("status", f"Tool loop step {step}/{max_steps}: requesting model action...")
            try:
                resp = self.router.complete_messages("coder", messages, temperature=0.1)
            except Exception as e:
                yield AgentEvent("error", f"Tool loop model call failed: {e}")
                return
            action, raw = self._parse_tool_action(resp.content)
            messages.append({"role": "assistant", "content": resp.content})
            if not action:
                # Ask model to correct format once in-flow
                messages.append({
                    "role": "user",
                    "content": "Invalid response format. Reply with JSON only: {\"tool\":...,\"args\":{...}} or {\"final\":\"...\"}.",
                })
                continue
            if "final" in action:
                final_msg = str(action.get("final", "")).strip() or "Done."
                diff = ""
                try:
                    diff = self.git.get_diff()
                except Exception:
                    diff = ""
                if diff.strip():
                    yield AgentEvent("patch", "Tool loop completed with working tree changes.", diff)
                yield AgentEvent("success", final_msg)
                return
            tool_name = str(action.get("tool", ""))
            args = action.get("args") or {}
            if not isinstance(args, dict):
                args = {}
            tool = reg.get(tool_name)
            if not tool:
                result = {"error": f"Unknown tool: {tool_name}"}
            else:
                yield AgentEvent("status", f"Running tool: {tool_name}")
                try:
                    result = tool.run(**args)
                except Exception as e:
                    result = {"error": str(e)}
            try:
                from .tools.result import summarize_tool_result
                # tighter per-result budget as steps grow to protect overall context
                per_result_limit = 12000 if step <= 4 else 8000 if step <= 8 else 6000
                result_text, result_meta = summarize_tool_result(tool_name, result, max_chars=per_result_limit)
            except Exception:
                try:
                    result_text = json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else str(result)
                except Exception:
                    result_text = str(result)
                if len(result_text) > 8000:
                    result_text = result_text[:8000] + "\n... (tool result truncated)"
                result_meta = {"truncated": True}
            meta_bits = []
            for k in ("source_priority", "freshness", "status", "backend", "reliability", "confidence", "stale_risk", "truncated"):
                if k in result_meta and result_meta[k] not in (None, "", False):
                    meta_bits.append(f"{k}={result_meta[k]}")
            meta_line = f"[tool_meta {' '.join(meta_bits)}]\n" if meta_bits else ""
            # relevance-aware scratchpad entry (compact)
            obs = f"{tool_name}: " + (", ".join(meta_bits[:5]) if meta_bits else "ok")
            if isinstance(result, dict) and result.get("error"):
                obs = f"{tool_name}: error={str(result.get('error'))[:120]}"
            if result_meta.get("stale_risk") == "high":
                obs += " [stale_risk=high]"
            scratchpad.append(obs[:220])
            if len(scratchpad) > 20:
                scratchpad[:] = scratchpad[-20:]
            # cross-tool staleness/conflict handling
            try:
                from .tools.result import detect_context_conflicts, extract_observation
                observation = extract_observation(result_meta, result)
                if observation:
                    _tool_observations.append(observation)
                    if len(_tool_observations) > 40:
                        _tool_observations[:] = _tool_observations[-40:]
                    conflicts = detect_context_conflicts(_tool_observations)
                    if conflicts:
                        warn_text = "Context reliability warnings/conflicts (automatic):\n- " + "\n- ".join(conflicts[:5])
                        messages.append({"role": "user", "content": warn_text[:3000]})
                        scratchpad.append(("conflict: " + conflicts[0])[:220])
                        if len(scratchpad) > 20:
                            scratchpad[:] = scratchpad[-20:]
            except Exception:
                pass
            messages.append({"role": "user", "content": f"Tool result ({tool_name}):\n{meta_line}{result_text}"})

        # Max steps reached
        diff = ""
        try:
            diff = self.git.get_diff()
        except Exception:
            diff = ""
        if diff.strip():
            yield AgentEvent("patch", "Tool loop reached max steps with pending changes.", diff)
        yield AgentEvent("error", f"Tool loop reached max steps ({max_steps}) without final response.")

    def run_task(
        self,
        prompt: str,
        *,
        dry_run: bool = False,
        no_branch: bool = False,
        tool_loop: bool = False,
    ) -> Generator[AgentEvent, None, None]:
        trace_started = False
        try:
            start_request()
            trace_started = True
        except Exception:
            trace_started = False
        try:
            if tool_loop:
                yield from self._run_tool_loop_impl(prompt, dry_run=dry_run, no_branch=no_branch)
                return
            yield from self._run_diff_task(prompt, dry_run=dry_run, no_branch=no_branch)
        finally:
            if trace_started:
                try:
                    end_request()
                except Exception:
                    pass

    def _run_diff_task(
        self,
        prompt: str,
        *,
        dry_run: bool = False,
        no_branch: bool = False,
    ) -> Generator[AgentEvent, None, None]:

        # 1. Check working tree state
        if not self.git.is_clean():
            yield AgentEvent("status", "Warning: Git working tree is not clean.")
        yield AgentEvent("status", f"Current branch: {self.git.current_branch()}")

        yield AgentEvent("status", "Building repository map...")
        repo_map = build_repo_map(self.repo_path)
        yield AgentEvent(
            "status",
            f"Repository map ready: {repo_map.file_count} files (Python: {repo_map.python_file_count}).",
        )

        # 2. Planner
        planner_system = prompts.SYSTEM_PLANNER
        planner_user = prompts.USER_PLANNER.format(repo_map=repo_map.summary, prompt=prompt)

        yield AgentEvent("status", "Planner is analyzing the task...")
        resp = None
        try:
            resp = self.router.complete("planner", planner_system, planner_user)
            cleaned = resp.content.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            plan_data = json.loads(cleaned.strip())
            raw_files = plan_data.get("files_to_read", [])
            files_to_read = [str(x) for x in raw_files if isinstance(x, str)] if isinstance(raw_files, list) else []
            plan_desc = str(plan_data.get("plan", "No description"))
            yield AgentEvent("plan", plan_desc)
        except Exception as e:
            yield AgentEvent("status", f"Failed to parse/fetch plan ({e}); continuing without a file list.")
            files_to_read = []
            plan_desc = resp.content if resp is not None else "No separate plan."
            if plan_desc and plan_desc != "No separate plan.":
                yield AgentEvent("plan", plan_desc)

        # 3. Select and read files for context
        selected_files = select_files_for_task(
            self.repo_path,
            prompt,
            files_to_read,
            self.git,
            max_files=12,
        )
        yield AgentEvent(
            "status",
            f"Reading files into context ({len(selected_files)}): {selected_files if selected_files else 'no selected files'}",
        )
        file_context = (
            read_files_for_context(
                self.repo_path,
                selected_files,
                max_files=12,
                max_chars_per_file=20_000,
                max_total_chars=80_000,
            )
            if selected_files
            else "No separate files were read."
        )
        context_snippet = self._context_snippet(file_context)
        try:
            repo_evidence = self._build_repo_evidence(prompt, selected_files)
        except Exception:
            repo_evidence = "No additional repository evidence available (evidence collection failed)."

        # 4. Coder produces a patch
        coder_system = prompts.SYSTEM_CODER
        coder_user = prompts.USER_CODER.format(
            repo_map=repo_map.summary,
            repo_evidence=repo_evidence,
            file_context=file_context,
            plan_desc=plan_desc,
            prompt=prompt,
        )

        yield AgentEvent("status", "Coder is writing changes...")

        max_retries = 3
        reviewed_once = False
        for attempt in range(max_retries):
            try:
                coder_resp = self.router.complete("coder", coder_system, coder_user)
                diff_text = self._extract_diff(coder_resp.content)

                if not self._looks_like_unified_diff(diff_text):
                    msg = "The model response did not look like a valid unified diff."
                    if attempt < max_retries - 1:
                        yield AgentEvent("status", f"{msg} Retrying {attempt + 2}/{max_retries}...")
                        coder_user += prompts.RETRY_INVALID_DIFF
                        continue
                    yield AgentEvent("error", msg)
                    return

                # Reviewer step (if role is configured)
                if self._has_role("reviewer"):
                    yield AgentEvent("status", "Reviewer is evaluating the diff...")
                    try:
                        approved, feedback = self._review_diff(prompt, plan_desc, diff_text, repo_evidence)
                    except Exception as e:
                        approved, feedback = True, f"Reviewer skipped due to error: {e}"
                    if feedback:
                        yield AgentEvent("status", f"Reviewer: {feedback[:500]}")
                    if not approved and attempt < max_retries - 1 and not reviewed_once:
                        reviewed_once = True
                        yield AgentEvent("status", "Reviewer requested changes; requesting a revised diff...")
                        coder_user += prompts.RETRY_REVIEW_FEEDBACK.format(feedback=feedback)
                        continue

                if dry_run:
                    yield AgentEvent("patch", "Dry-run: proposed diff (not applied).", diff_text)
                    yield AgentEvent("success", "Dry run complete. No changes were applied.")
                    return

                if not no_branch and attempt == 0:
                    ok, branch, err = self.git.ensure_agent_branch(prompt)
                    if ok:
                        yield AgentEvent("status", f"Using agent branch: {branch}")
                    else:
                        yield AgentEvent("error", f"Failed to create/switch to agent branch: {err}")
                        return

                yield AgentEvent("status", "Running git apply...")
                res = self.git.apply_patch(diff_text)

                if res.success:
                    diff_output = self.git.get_diff()
                    yield AgentEvent("patch", "Changes applied successfully.", diff_output)
                    yield AgentEvent("success", "Task complete.")
                    return

                if attempt < max_retries - 1:
                    yield AgentEvent(
                        "status",
                        f"Patch failed ({res.error}); fixing, attempt {attempt + 2}/{max_retries}...",
                    )
                    coder_user += prompts.RETRY_APPLY_FAILED.format(
                        error=res.error,
                        context_snippet=context_snippet,
                    )
                else:
                    yield AgentEvent("error", f"Patch failed permanently: {res.error}")
                    return
            except Exception as e:
                yield AgentEvent("error", f"Error during coding run: {e}")
                return
