from __future__ import annotations

import json
from dataclasses import asdict
from typing import Any, Callable

from . import prompts
from .context import build_repo_map, read_files_for_context, select_files_for_task
from .roles import Role, RoleContext, RunResult, SharedContext
from .router import RoleHint


EventCallback = Callable[[str, str, str], None]  # (type, message, data)


def _emit(cb: EventCallback | None, typ: str, message: str, data: str = "") -> None:
    if cb:
        cb(typ, message, data)


def _parse_plan_json(content: str) -> tuple[list[str], str]:
    cleaned = (content or "").strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[7:]
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3]
    plan_data = json.loads(cleaned.strip())
    raw_files = plan_data.get("files_to_read", [])
    files_to_read = [str(x) for x in raw_files if isinstance(x, str)] if isinstance(raw_files, list) else []
    plan_desc = str(plan_data.get("plan", "No description"))
    return files_to_read, plan_desc


def _review_verdict(review_text: str) -> tuple[bool, str]:
    content = (review_text or "").strip()
    upper = content.upper()
    if upper.startswith("APPROVED"):
        return True, content
    if upper.startswith("CHANGES"):
        return False, content
    # Unclear: keep note but do not block by default
    return True, content


def _build_role_hint(engine, role: Role) -> RoleHint | None:
    cfg = getattr(engine, "config", None)
    if cfg is None or not hasattr(cfg, "role_config"):
        return None
    try:
        rs = cfg.role_config(role.value)
    except Exception:
        rs = None
    if rs is None:
        return None
    # Only pass hint when explicit runtime-relevant preferences exist
    if not (getattr(rs, "model", "") or getattr(rs, "provider", "") or getattr(rs, "temperature", None) is not None):
        return None
    return RoleHint(
        role=role.value,
        model=(getattr(rs, "model", "") or None),
        provider=(getattr(rs, "provider", "") or None),
        temperature=getattr(rs, "temperature", None),
    )


def orchestrate_diff_task(
    task: str,
    engine,
    *,
    dry_run: bool = False,
    no_branch: bool = False,
    enable_reviewer: bool | None = None,
    reviewer_retry: bool = True,
    enable_tester: bool = False,
    on_event: EventCallback | None = None,
) -> RunResult:
    """Linear multi-role orchestration over the existing diff workflow.

    Roles:
      - Planner: selects files and produces plan (no tools)
      - Coder: generates unified diff (tool-capable in future; currently diff generation path)
      - Reviewer: evaluates diff independently (no tool results, no file contents)
      - Tester (optional): runs validation observations (read-only/validation tools via engine helpers later)

    This is a concrete first-step skeleton integrated with current engine/router primitives.
    """
    git = engine.git
    router = engine.router
    repo_path = engine.repo_path

    shared = SharedContext(task=task)
    events: list[dict[str, Any]] = []

    def emit(typ: str, message: str, data: str = "") -> None:
        events.append({"type": typ, "message": message, "data": data})
        _emit(on_event, typ, message, data)

    try:
        if not git.is_clean():
            emit("status", "Warning: Git working tree is not clean.")
        emit("status", f"Current branch: {git.current_branch()}")

        emit("status", "Building repository map...")
        repo_map = build_repo_map(repo_path)
        shared.repo_map = repo_map.summary
        emit("status", f"Repository map ready: {repo_map.file_count} files (Python: {repo_map.python_file_count}).")

        # 1) Planner
        emit("status", "Planner is analyzing the task...")
        planner_ctx = RoleContext(role=Role.PLANNER, system_prompt=prompts.SYSTEM_PLANNER)
        planner_msgs = planner_ctx.build_messages(shared)
        files_to_read: list[str] = []
        try:
            resp = router.complete_messages("planner", planner_msgs, temperature=0.1, role_hint=_build_role_hint(engine, Role.PLANNER))
            files_to_read, plan_desc = _parse_plan_json(resp.content)
            shared.plan = plan_desc
            emit("plan", plan_desc)
        except Exception as e:
            shared.plan = f"Planner failed or returned unparseable output: {e}"
            emit("status", shared.plan)
            files_to_read = []

        # 2) Context selection (shared, but role visibility controlled later)
        selected_files = select_files_for_task(repo_path, task, files_to_read, git, max_files=12)
        shared.selected_files = selected_files
        emit("status", f"Reading files into context ({len(selected_files)}): {selected_files if selected_files else 'no selected files'}")
        shared.file_context = (
            read_files_for_context(repo_path, selected_files, max_files=12, max_chars_per_file=20_000, max_total_chars=80_000)
            if selected_files
            else "No separate files were read."
        )
        try:
            shared.repo_evidence = engine._build_repo_evidence(task, selected_files)
        except Exception:
            shared.repo_evidence = "No additional repository evidence available (evidence collection failed)."

        # 3) Coder (diff generation) with optional reviewer retry
        cfg = getattr(engine, "config", None)
        if enable_reviewer is None:
            enable_reviewer = engine._has_role("reviewer")
        if reviewer_retry and cfg is not None and hasattr(cfg, "reviewer_retry_enabled"):
            try:
                reviewer_retry = bool(cfg.reviewer_retry_enabled())
            except Exception:
                pass
        if enable_tester is False and cfg is not None and hasattr(cfg, "is_role_enabled"):
            try:
                enable_tester = bool(cfg.is_role_enabled("tester", default=False))
            except Exception:
                pass

        max_attempts = 3
        reviewed_retry_used = False
        diff_text = ""
        coder_ctx = RoleContext(role=Role.CODER, system_prompt=prompts.SYSTEM_CODER)
        coder_messages = coder_ctx.build_messages(shared)

        coder_hint = _build_role_hint(engine, Role.CODER)
        for attempt in range(1, max_attempts + 1):
            emit("status", "Coder is writing changes..." if attempt == 1 else f"Coder retry {attempt}/{max_attempts}...")
            try:
                coder_resp = router.complete_messages("coder", coder_messages, temperature=0.1, role_hint=coder_hint)
            except Exception as e:
                emit("error", f"Coder model call failed: {e}")
                return RunResult(diff=None, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

            diff_text = engine._extract_diff(coder_resp.content)
            if not engine._looks_like_unified_diff(diff_text):
                if attempt < max_attempts:
                    coder_messages.append({"role": "assistant", "content": coder_resp.content})
                    coder_messages.append({"role": "user", "content": prompts.RETRY_INVALID_DIFF})
                    emit("status", "Coder response was not a valid unified diff; retrying...")
                    continue
                emit("error", "The model response did not look like a valid unified diff.")
                return RunResult(diff=None, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

            shared.diff = diff_text

            # 4) Reviewer (independent: no file contents, no tool results)
            shared.review = None
            shared.review_approved = None
            if enable_reviewer:
                emit("status", "Reviewer is evaluating the diff...")
                reviewer_ctx = RoleContext(role=Role.REVIEWER, system_prompt=prompts.SYSTEM_REVIEWER)
                reviewer_msgs = reviewer_ctx.build_messages(shared)
                try:
                    review_resp = router.complete_messages("reviewer", reviewer_msgs, temperature=0.0, role_hint=_build_role_hint(engine, Role.REVIEWER))
                    approved, review_text = _review_verdict(review_resp.content)
                    shared.review = review_text
                    shared.review_approved = approved
                    emit("status", f"Reviewer: {review_text[:500]}")
                except Exception as e:
                    shared.review = f"Reviewer skipped due to error: {e}"
                    shared.review_approved = True
                    emit("status", shared.review)

                if shared.review_approved is False and reviewer_retry and not reviewed_retry_used and attempt < max_attempts:
                    reviewed_retry_used = True
                    coder_messages.append({"role": "assistant", "content": coder_resp.content})
                    coder_messages.append({"role": "user", "content": prompts.RETRY_REVIEW_FEEDBACK.format(feedback=shared.review or "Requested changes.")})
                    emit("status", "Reviewer requested changes; requesting a revised diff...")
                    continue

            break

        if not shared.diff or not engine._looks_like_unified_diff(shared.diff):
            emit("error", "No valid diff produced.")
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

        if shared.review_approved is False:
            emit("error", "Reviewer rejected the proposed diff.")
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="rejected", events=events, shared=shared)

        # 5) Optional tester hook (skeleton; validation execution path can be expanded later)
        if enable_tester:
            emit("status", "Tester role enabled but no automatic test orchestration is configured in this skeleton; skipping.")
            shared.test_results = {"status": "skipped", "note": "Tester skeleton enabled; integrate validation tools/flow as needed."}

        if dry_run:
            emit("patch", "Dry-run: proposed diff (not applied).", shared.diff)
            emit("success", "Dry run complete. No changes were applied.")
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="dry_run", events=events, shared=shared)

        if not no_branch:
            ok, branch, err = git.ensure_agent_branch(task)
            if ok:
                emit("status", f"Using agent branch: {branch}")
            else:
                emit("error", f"Failed to create/switch to agent branch: {err}")
                return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

        emit("status", "Running git apply...")
        res = git.apply_patch(shared.diff)
        if res.success:
            diff_output = git.get_diff()
            emit("patch", "Changes applied successfully.", diff_output)
            emit("success", "Task complete.")
            # keep proposed diff in result; data event contains working tree diff
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="applied", events=events, shared=shared)

        emit("error", f"Patch failed: {res.error}")
        return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

    except Exception as e:
        emit("error", f"Orchestration failed: {e}")
        return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)
