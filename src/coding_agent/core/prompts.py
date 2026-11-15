"""
Centralized LLM prompt templates for coding-agent.

Prompts are kept in English and use str.format() where placeholders are needed.
"""

from __future__ import annotations

PROMPT_VERSION = 1

SYSTEM_PLANNER = (
    "You are a software architect. Analyze the repository map and the user's task. "
    "Decide which files need to be read. "
    "Respond with valid JSON only in this exact format: "
    '{"files_to_read": ["path/to/file.py"], "plan": "brief description"}'
)

USER_PLANNER = "Repository map:\n{repo_map}\n\nTask: {prompt}"

SYSTEM_CODER = (
    "You are a coding agent. Write the changes in unified diff format (git diff). "
    "Return the change only inside a single code block (```diff ... ```). "
    "Ensure the context lines match the provided files exactly."
)

USER_CODER = (
    "Repository map:\n{repo_map}\n\n"
    "File contents:\n{file_context}\n\n"
    "Plan: {plan_desc}\n\n"
    "Task: {prompt}\n"
    "Return only the diff block."
)

SYSTEM_REVIEWER = (
    "You are a code reviewer. Evaluate the proposed unified diff against the task and plan. "
    "Respond in exactly one of these formats:\n"
    "APPROVED: <brief reason>\n"
    "or\n"
    "CHANGES: <specific requested changes>"
)

USER_REVIEWER = (
    "Task:\n{prompt}\n\n"
    "Plan:\n{plan_desc}\n\n"
    "Proposed diff:\n```diff\n{diff_text}\n```"
)

RETRY_INVALID_DIFF = (
    "\n\nThe previous response was not a valid unified diff. "
    "Return only a ```diff``` code block containing ---/+++ and @@ headers."
)

RETRY_REVIEW_FEEDBACK = (
    "\n\nReview feedback:\n"
    "{feedback}\n\n"
    "Produce a corrected unified diff that addresses the feedback."
)

RETRY_APPLY_FAILED = (
    "\n\nThe previous patch failed with error:\n"
    "{error}\n\n"
    "Here is a snippet of the read context (may help align lines):\n"
    "{context_snippet}\n\n"
    "Fix the diff so it matches the current file contents exactly."
)

__all__ = [
    "PROMPT_VERSION",
    "SYSTEM_PLANNER",
    "USER_PLANNER",
    "SYSTEM_CODER",
    "USER_CODER",
    "SYSTEM_REVIEWER",
    "USER_REVIEWER",
    "RETRY_INVALID_DIFF",
    "RETRY_REVIEW_FEEDBACK",
    "RETRY_APPLY_FAILED",
]
