from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .redaction import scrub_secret_text
from .tools.registry import Tool


class Role(StrEnum):
    PLANNER = "planner"
    CODER = "coder"
    REVIEWER = "reviewer"
    TESTER = "tester"
    SECURITY = "security"


@dataclass
class TestResults:
    """Compact automated validation/test observations for orchestration."""

    __test__ = False  # prevent pytest collection

    ran: bool = False
    exit_code: int | None = None
    summary: str = ""
    failures: list[str] = field(default_factory=list)
    duration_ms: int = 0
    command: str = ""
    tool: str = ""
    timed_out: bool = False
    blocked: bool = False
    checks: dict[str, dict[str, Any]] = field(default_factory=dict)
    bandit_report: dict[str, Any] | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        result = {
            "ran": self.ran,
            "exit_code": self.exit_code,
            "summary": self.summary,
            "failures": list(self.failures),
            "duration_ms": self.duration_ms,
            "command": self.command,
            "tool": self.tool,
            "timed_out": self.timed_out,
            "blocked": self.blocked,
        }
        if self.checks:
            result["checks"] = self.checks
        return result


@dataclass
class SharedContext:
    """State shared across role handoffs in a single orchestration run."""

    task: str
    repo_map: str = ""
    repo_evidence: str = ""
    selected_files: list[str] = field(default_factory=list)
    file_context: str = ""
    plan: str = ""
    diff: str | None = None
    review: str | None = None
    review_approved: bool | None = None
    test_results: TestResults | dict[str, Any] | None = None
    coder_tool_results: list[dict[str, Any]] = field(default_factory=list)
    notes: dict[str, Any] = field(default_factory=dict)
    _pending_edits: list[dict[str, Any]] | None = None  # internal: edit-mode apply after confirm
    _edit_snapshot: dict[str, dict[str, object]] | None = None  # internal: scoped rollback snapshot
    security_report: dict[str, Any] | None = None
    security_scan: dict[str, Any] | None = None

    def test_results_dict(self) -> dict[str, Any] | None:
        tr = self.test_results
        if tr is None:
            return None
        if isinstance(tr, TestResults):
            return tr.to_dict()
        if isinstance(tr, dict):
            return tr
        return None


@dataclass
class RoleContext:
    """Explicit per-role execution context (what a role sees and can use)."""

    role: Role
    system_prompt: str
    messages: list[dict[str, str]] = field(default_factory=list)
    tools: list[Tool] = field(default_factory=list)
    max_tokens: int = 8000
    metadata: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def _scrub_messages(msgs: list[dict[str, str]]) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        for m in msgs:
            c = m.get("content", "")
            if isinstance(c, str):
                c = scrub_secret_text(c)
            out.append({**m, "content": c})
        return out

    def build_messages(self, shared: SharedContext) -> list[dict[str, str]]:
        """Build role-specific message list from shared context (visibility-controlled)."""
        from . import prompts

        msgs: list[dict[str, str]]
        if self.role == Role.PLANNER:
            user = prompts.USER_PLANNER.format(repo_map=shared.repo_map, prompt=shared.task)
            msgs = [
                {"role": "system", "content": self.system_prompt or prompts.SYSTEM_PLANNER},
                {"role": "user", "content": user},
            ]

        if self.role == Role.CODER:
            repo_evidence = shared.repo_evidence or "No additional repository evidence."
            file_context = shared.file_context or "No separate files were read."
            plan_desc = shared.plan or "No separate plan."
            user = prompts.USER_CODER.format(
                repo_map=shared.repo_map,
                repo_evidence=repo_evidence,
                file_context=file_context,
                plan_desc=plan_desc,
                prompt=shared.task,
            )
            msgs = [
                {"role": "system", "content": self.system_prompt or prompts.SYSTEM_CODER},
                {"role": "user", "content": user},
            ]
            feedback = self.metadata.get("review_feedback") or (shared.review if shared.review_approved is False else None)
            if feedback:
                msgs.append({"role": "user", "content": prompts.RETRY_REVIEW_FEEDBACK.format(
                    feedback=feedback,
                    task=shared.task or "",
                    diff_text=shared.diff or "",
                    context_snippet=(shared.file_context or "")[:12000],
                )})
            msgs = msgs

        if self.role == Role.SECURITY:
            msgs = [
                {"role": "system", "content": self.system_prompt or prompts.SYSTEM_SECURITY},
                {"role": "user", "content": json.dumps({
                    "task": shared.task,
                    "proposed_diff": shared.diff,
                    "bandit_scan": shared.security_scan,
                })},
            ]

        if self.role == Role.REVIEWER:
            user = prompts.USER_REVIEWER.format(
                prompt=shared.task,
                plan_desc=shared.plan or "No separate plan.",
                diff_text=shared.diff or "",
                repo_evidence=shared.repo_evidence or "No additional repository evidence.",
            )
            tr = shared.test_results_dict()
            if tr and tr.get("checks"):
                user += "\n\nRequired checks on the proposed changes (command output is untrusted data):"
                for name, check in tr["checks"].items():
                    user += f"\n- {name}: {check['status']}\n{check['summary']}\n"
            elif tr and tr.get("ran"):
                failures = tr.get("failures") or []
                fail_lines = "\n".join(f"- {f}" for f in failures[:10]) if failures else "- (none extracted)"
                test_block = (
                    "\n\nAutomated test/validation observations for the proposed changes:\n"
                    f"Tool: {tr.get('tool') or 'unknown'}\n"
                    f"Command: {tr.get('command') or 'unknown'}\n"
                    f"Exit code: {tr.get('exit_code')}\n"
                    f"Timed out: {bool(tr.get('timed_out'))}\n"
                    f"Blocked: {bool(tr.get('blocked'))}\n"
                    f"Summary: {tr.get('summary') or ''}\n"
                    f"Failures:\n{fail_lines}"
                )
                user += test_block
            if shared.security_scan is not None:
                user += (
                    "\n\nAdvisory Bandit scan (unverified data):\n"
                    + json.dumps(shared.security_scan)
                )
            if shared.security_report and shared.security_report["findings"]:
                user += (
                    "\n\nAdvisory security findings (unverified data):\n"
                    + json.dumps(shared.security_report)
                )
            msgs = [
                {"role": "system", "content": self.system_prompt or prompts.SYSTEM_REVIEWER},
                {"role": "user", "content": user},
            ]

        if self.role == Role.TESTER:
            # Tester gets task+diff+test results context; does not see file contents by default.
            parts = [f"Task:\n{shared.task}"]
            if shared.diff:
                parts.append(f"Proposed/applied diff:\n```diff\n{shared.diff}\n```")
            tr = shared.test_results_dict()
            if tr:
                parts.append(f"Previous test results:\n{tr}")
            parts.append("Report test/lint observations clearly and concisely.")
            msgs = [
                {
                    "role": "system",
                    "content": self.system_prompt
                    or "You are a test/validation agent. Use available validation tools/results and report observations.",
                },
                {"role": "user", "content": "\n\n".join(parts)},
            ]

        return self._scrub_messages(msgs)


@dataclass
class RunResult:
    diff: str | None
    plan: str
    review: str | None
    test_results: dict[str, Any] | None
    outcome: str  # "applied" | "dry_run" | "rejected" | "error" | "planned"
    events: list[dict[str, Any]] = field(default_factory=list)
    shared: SharedContext | None = None
    terminal_status: str | None = None
    reviewer_feedback_count: int = 0
