import json
import re
from pathlib import Path
from dataclasses import dataclass
from typing import Generator

from .context import build_repo_map, read_files_for_context, select_files_for_task
from .git_ops import GitRepo
from .router import ModelRouter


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

    def _review_diff(self, prompt: str, plan_desc: str, diff_text: str):
        """Returns (approved, feedback). If no reviewer role is configured, approve."""
        if not self._has_role("reviewer"):
            return True, ""
        system = (
            "You are a code reviewer. Evaluate the proposed unified diff against the task and plan. "
            "Respond in exactly one of these formats:\n"
            "APPROVED: <brief reason>\n"
            "or\n"
            "CHANGES: <specific requested changes>"
        )
        user = (
            f"Task:\n{prompt}\n\n"
            f"Plan:\n{plan_desc}\n\n"
            f"Proposed diff:\n```diff\n{diff_text}\n```"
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

    def run_task(
        self,
        prompt: str,
        *,
        dry_run: bool = False,
        no_branch: bool = False,
    ) -> Generator[AgentEvent, None, None]:
        # 1. Tarkistetaan työhakemiston tila
        if not self.git.is_clean():
            yield AgentEvent("status", "Varoitus: Git-työhakemisto ei ole täysin puhdas.")
        yield AgentEvent("status", f"Nykyinen haara: {self.git.current_branch()}")

        yield AgentEvent("status", "Luodaan projektikartta (Repo Map)...")
        repo_map = build_repo_map(self.repo_path)
        yield AgentEvent(
            "status",
            f"Projektikartta valmis: {repo_map.file_count} tiedostoa (Python: {repo_map.python_file_count}).",
        )

        # 2. Planner
        planner_system = (
            "You are a software architect. Analyze the repository map and the user's task. "
            "Decide which files need to be read. "
            "Respond with valid JSON only in this exact format: "
            "{\"files_to_read\": [\"path/to/file.py\"], \"plan\": \"brief description\"}"
        )
        planner_user = f"Repository map:\n{repo_map.summary}\n\nTask: {prompt}"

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

        # 4. Coder produces a patch
        coder_system = (
            "You are a coding agent. Write the changes in unified diff format (git diff). "
            "Return the change only inside a single code block (```diff ... ```). "
            "Ensure the context lines match the provided files exactly."
        )
        coder_user = (
            f"Repository map:\n{repo_map.summary}\n\n"
            f"File contents:\n{file_context}\n\n"
            f"Plan: {plan_desc}\n\n"
            f"Task: {prompt}\n"
            "Return only the diff block."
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
                        coder_user += (
                            "\n\nThe previous response was not a valid unified diff. "
                            "Return only a ```diff``` code block containing ---/+++ and @@ headers."
                        )
                        continue
                    yield AgentEvent("error", msg)
                    return

                # Reviewer step (if role is configured)
                if self._has_role("reviewer"):
                    yield AgentEvent("status", "Reviewer is evaluating the diff...")
                    try:
                        approved, feedback = self._review_diff(prompt, plan_desc, diff_text)
                    except Exception as e:
                        approved, feedback = True, f"Reviewer skipped due to error: {e}"
                    if feedback:
                        yield AgentEvent("status", f"Reviewer: {feedback[:500]}")
                    if not approved and attempt < max_retries - 1 and not reviewed_once:
                        reviewed_once = True
                        yield AgentEvent("status", "Reviewer requested changes; requesting a revised diff...")
                        coder_user += (
                            "\n\nReview feedback:\n"
                            f"{feedback}\n\n"
                            "Produce a corrected unified diff that addresses the feedback."
                        )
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
                    coder_user += (
                        "\n\nThe previous patch failed with error:\n"
                        f"{res.error}\n\n"
                        "Here is a snippet of the read context (may help align lines):\n"
                        f"{context_snippet}\n\n"
                        "Fix the diff so it matches the current file contents exactly."
                    )
                else:
                    yield AgentEvent("error", f"Patch failed permanently: {res.error}")
                    return
            except Exception as e:
                yield AgentEvent("error", f"Error during coding run: {e}")
                return
