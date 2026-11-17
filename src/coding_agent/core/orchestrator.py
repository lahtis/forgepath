from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

from . import prompts
from .context import build_repo_map, read_files_for_context, select_files_for_task
from .roles import Role, RoleContext, RunResult, SharedContext, TestResults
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
    prefer_tags = list(getattr(rs, "prefer_tags", []) or [])
    # Pass hint when explicit runtime-relevant preferences exist (including prefer_tags for pool selection)
    if not (getattr(rs, "model", "") or getattr(rs, "provider", "") or getattr(rs, "temperature", None) is not None or prefer_tags):
        return None
    return RoleHint(
        role=role.value,
        model=(getattr(rs, "model", "") or None),
        provider=(getattr(rs, "provider", "") or None),
        temperature=getattr(rs, "temperature", None),
        prefer_tags=prefer_tags or None,
    )


def _extract_test_failures(stdout: str, stderr: str, max_items: int = 8) -> list[str]:
    text = "\n".join([stdout or "", stderr or ""])
    lines = [ln.rstrip() for ln in text.splitlines()]
    picks: list[str] = []
    seen = set()
    patterns = [
        r"^FAILED\s+",
        r"^ERROR\s+",
        r"^E\s{3,}",
        r"AssertionError",
        r"^\S+:\d+:",
        r"^=+ FAILURES =+$",
    ]
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if any(re.search(p, s) for p in patterns):
            key = s[:200]
            if key in seen:
                continue
            seen.add(key)
            picks.append(s[:300])
        if len(picks) >= max_items:
            break
    if not picks:
        # fallback: last non-empty lines
        tail = [ln.strip()[:300] for ln in lines if ln.strip()][-max_items:]
        picks = tail
    return picks[:max_items]


def _extract_diff_paths(diff_text: str) -> list[str]:
    """Extract target file paths from +++ b/<path> lines, excluding /dev/null."""
    paths: list[str] = []
    seen: set[str] = set()
    for line in (diff_text or "").splitlines():
        if line.startswith('+++ "b/'):
            p = line[7:].rstrip()
            if p.endswith('"'):
                p = p[:-1]
        elif line.startswith("+++ b/"):
            p = line[6:].strip()
        else:
            continue
        if p and p != "/dev/null" and p not in seen:
            seen.add(p)
            paths.append(p)
    return paths


def _build_apply_context(engine, diff_text: str, fallback: str = "", max_chars: int = 8000) -> str:
    """Build context snippet for RETRY_APPLY_FAILED: prefer current contents of diff target files."""
    paths = _extract_diff_paths(diff_text)
    if paths:
        try:
            content = read_files_for_context(
                engine.repo_path,
                paths,
                max_files=5,
                max_chars_per_file=2000,
                max_total_chars=max_chars,
            )
            if content and str(content).strip():
                return str(content)
        except Exception:
            pass
    if fallback and str(fallback).strip():
        try:
            if hasattr(engine, "_context_snippet"):
                return engine._context_snippet(str(fallback), max_chars=max_chars)
        except Exception:
            pass
        return str(fallback)[:max_chars]
    return "(no context available)"


def _run_tester(engine, emit: EventCallback | None = None) -> TestResults:
    start = time.perf_counter()
    try:
        # Prefer builtin validation tools (reuse exec/timeouts/truncation)
        from .tools.builtin import create_builtin_tools

        git = getattr(engine, "git", None)
        repo_path = getattr(engine, "repo_path", None)
        reg = create_builtin_tools(repo_path, git_repo=git)
        tool = reg.get("run_tests")
        if tool is None:
            duration_ms = int((time.perf_counter() - start) * 1000)
            return TestResults(
                ran=False,
                exit_code=None,
                summary="Tester unavailable: run_tests tool not registered.",
                failures=[],
                duration_ms=duration_ms,
                command="run_tests",
                tool="run_tests",
            )
        if emit:
            emit("status", "Tester is running automated validation (run_tests)...", "")
        out = tool.run()  # default pytest -q in repo
        duration_ms = int((time.perf_counter() - start) * 1000)
        if not isinstance(out, dict):
            return TestResults(
                ran=True,
                exit_code=1,
                summary=str(out)[:500],
                failures=[],
                duration_ms=duration_ms,
                command="python3 -m pytest -q",
                tool="run_tests",
            )
        stdout = str(out.get("stdout", "") or "")
        stderr = str(out.get("stderr", "") or "")
        success = bool(out.get("success"))
        returncode = out.get("returncode")
        timed_out = bool(out.get("timed_out"))
        blocked = bool(out.get("blocked"))
        failures = _extract_test_failures(stdout, stderr)
        if timed_out:
            summary = "Tests timed out."
        elif blocked:
            summary = "Test command blocked by safety policy."
        elif success:
            summary = "Tests passed."
        elif returncode == 5:
            # pytest: no tests collected
            summary = "No tests collected (pytest exit code 5)."
            failures = []
            success = True
        elif returncode == 127 or "No module named pytest" in (stderr + stdout):
            summary = "Test runner unavailable (pytest not installed or command missing)."
            failures = []
        else:
            summary = "Tests failed."
        # include short tail context in summary for reviewer
        tail = "\n".join([ln for ln in (stdout + "\n" + stderr).splitlines() if ln.strip()][-8:])
        if tail:
            summary = (summary + "\n" + tail)[:1200]
        tr = TestResults(
            ran=True,
            exit_code=int(returncode) if isinstance(returncode, int) else None,
            summary=summary,
            failures=failures if not success else [],
            duration_ms=duration_ms,
            command="python3 -m pytest -q",
            tool="run_tests",
            timed_out=timed_out,
            blocked=blocked,
        )
        # Normalize: treat "no tests collected"/runner unavailable as non-failing observations
        if returncode in (5, 127) or "not installed" in summary or "unavailable" in summary.lower():
            tr.exit_code = int(returncode) if isinstance(returncode, int) else tr.exit_code
        return tr
    except Exception as e:
        duration_ms = int((time.perf_counter() - start) * 1000)
        return TestResults(
            ran=False,
            exit_code=None,
            summary=f"Tester execution error: {e}",
            failures=[],
            duration_ms=duration_ms,
            command="run_tests",
            tool="run_tests",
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
    confirm: bool = False,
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
        apply_fix_attempts = 3
        reviewed_retry_used = False
        diff_text = ""
        coder_ctx = RoleContext(role=Role.CODER, system_prompt=prompts.SYSTEM_CODER)
        coder_messages = coder_ctx.build_messages(shared)

        coder_hint = _build_role_hint(engine, Role.CODER)
        for attempt in range(1, max_attempts + 1):
            # Produce a unified diff that also passes `git apply --check` (separate apply-fix budget).
            coder_resp = None
            applicable_diff: str | None = None
            for fix_attempt in range(1, apply_fix_attempts + 1):
                if fix_attempt == 1:
                    emit("status", "Coder is writing changes..." if attempt == 1 else f"Coder retry {attempt}/{max_attempts}...")
                else:
                    emit("status", f"Coder apply-fix retry {fix_attempt}/{apply_fix_attempts}...")
                try:
                    coder_resp = router.complete_messages("coder", coder_messages, temperature=0.1, role_hint=coder_hint)
                except Exception as e:
                    emit("error", f"Coder model call failed: {e}")
                    return RunResult(diff=None, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

                diff_text = engine._extract_diff(coder_resp.content)
                if not engine._looks_like_unified_diff(diff_text):
                    if fix_attempt < apply_fix_attempts:
                        coder_messages.append({"role": "assistant", "content": coder_resp.content})
                        coder_messages.append({"role": "user", "content": prompts.RETRY_INVALID_DIFF})
                        emit("status", "Coder response was not a valid unified diff; retrying...")
                        continue
                    emit("error", "The model response did not look like a valid unified diff.")
                    return RunResult(diff=None, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

                check = git.apply_patch(diff_text, check_only=True)
                if check.success:
                    applicable_diff = diff_text
                    break

                try:
                    if getattr(engine, "_audit", None):
                        engine._audit(
                            "apply_check",
                            "error",
                            tool="git_apply",
                            args_summary="{diff_bytes=%d}" % len(diff_text.encode("utf-8", errors="ignore")),
                            details={
                                "error": str(check.error or check.output or "")[:300],
                                "attempt": attempt,
                                "fix_attempt": fix_attempt,
                                "max_fix_attempts": apply_fix_attempts,
                                "diff_paths": _extract_diff_paths(diff_text)[:10],
                                "orchestrated": True,
                            },
                            error_type="patch_check_failed",
                        )
                except Exception:
                    pass

                if fix_attempt < apply_fix_attempts:
                    context_snippet = _build_apply_context(engine, diff_text, fallback=shared.file_context or "")
                    coder_messages.append({"role": "assistant", "content": coder_resp.content})
                    coder_messages.append({
                        "role": "user",
                        "content": prompts.RETRY_APPLY_FAILED.format(
                            error=check.error or check.output or "patch does not apply",
                            context_snippet=context_snippet,
                        ),
                    })
                    emit("status", f"Patch check failed ({(check.error or check.output or '')[:120]}); asking coder to fix...")
                    continue

                emit("error", f"Patch does not apply after {apply_fix_attempts} attempts: {check.error or check.output or 'unknown error'}")
                return RunResult(diff=diff_text, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

            if not applicable_diff or coder_resp is None:
                emit("error", "No valid, applicable diff produced.")
                return RunResult(diff=diff_text, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

            shared.diff = applicable_diff
            diff_text = applicable_diff
            shared.test_results = None
            shared.review = None
            shared.review_approved = None

            # 4) Tester (optional, before reviewer so reviewer can consider observations)
            tests_failed = False
            if enable_tester:
                shared.test_results = _run_tester(engine, emit=emit)
                tr = shared.test_results
                non_failing_codes = {0, None, 5}  # 5=no tests collected
                summary_l = (tr.summary or "").lower()
                runner_unavailable = (not tr.ran) or tr.exit_code == 127 or "unavailable" in summary_l or "not installed" in summary_l
                tests_failed = bool(
                    tr.ran
                    and not runner_unavailable
                    and (tr.exit_code not in non_failing_codes or tr.timed_out or tr.blocked or "tests failed" in summary_l)
                )
                if not tr.ran or runner_unavailable:
                    emit("status", f"Tester observation: {tr.summary}")
                elif tests_failed:
                    emit("status", f"Tester reported failures (exit={tr.exit_code}).")
                else:
                    emit("status", f"Tester observation: {tr.summary.splitlines()[0] if tr.summary else 'ok'}")

            # 5) Reviewer (independent: no file contents, no tool results; can see compact test observations)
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
            else:
                # No reviewer: report test failures to user, no automatic retry (yet)
                if tests_failed:
                    trd = shared.test_results.to_dict() if isinstance(shared.test_results, TestResults) else (shared.test_results or {})
                    emit("error", f"Automated tests failed (no reviewer configured). {trd.get('summary','')}".strip())
                    return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="error", events=events, shared=shared)

            break

        if not shared.diff or not engine._looks_like_unified_diff(shared.diff):
            emit("error", "No valid diff produced.")
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)

        if shared.review_approved is False:
            emit("error", "Reviewer rejected the proposed diff.")
            trd = shared.test_results.to_dict() if isinstance(shared.test_results, TestResults) else shared.test_results
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="rejected", events=events, shared=shared)

        trd = shared.test_results.to_dict() if isinstance(shared.test_results, TestResults) else shared.test_results

        if dry_run:
            emit("patch", "Dry-run: proposed diff (not applied).", shared.diff)
            emit("success", "Dry run complete. No changes were applied.")
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="dry_run", events=events, shared=shared)

        if not no_branch:
            import time as _time
            _t0 = _time.monotonic()
            ok, branch, err = git.ensure_agent_branch(task)
            _dur = int((_time.monotonic() - _t0) * 1000)
            if ok:
                try:
                    if getattr(engine, "_audit", None):
                        engine._audit("branch", "success", tool="git_checkout", args_summary=f"{{branch={branch!r}}}", details={"branch": branch, "orchestrated": True}, duration_ms=_dur)
                except Exception:
                    pass
                emit("status", f"Using agent branch: {branch}")
            else:
                try:
                    if getattr(engine, "_audit", None):
                        engine._audit("branch", "error", tool="git_checkout", args_summary=f"{{branch={branch!r}}}", details={"branch": branch, "error": str(err)[:300], "orchestrated": True}, error_type="git_error", duration_ms=_dur)
                except Exception:
                    pass
                emit("error", f"Failed to create/switch to agent branch: {err}")
                return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="error", events=events, shared=shared)

        if confirm and not dry_run:
            approved = False
            try:
                if hasattr(engine, "_confirm_apply"):
                    approved = bool(engine._confirm_apply(shared.diff))
            except Exception:
                approved = False
            if not approved:
                try:
                    if getattr(engine, "_audit", None):
                        engine._audit("apply", "skipped", tool="git_apply", args_summary="{diff_bytes=%d}" % len(shared.diff.encode('utf-8', errors='ignore')), details={"reason": "user_rejected", "orchestrated": True}, error_type="user_rejected")
                except Exception:
                    pass
                emit("error", "Diff rejected by user.")
                return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="rejected", events=events, shared=shared)

        emit("status", "Running git apply...")
        import time as _time
        _t0 = _time.monotonic()
        res = git.apply_patch(shared.diff)
        _dur = int((_time.monotonic() - _t0) * 1000)
        if res.success:
            try:
                if getattr(engine, "_audit", None):
                    engine._audit("apply", "success", tool="git_apply", args_summary="{diff_bytes=%d}" % len(shared.diff.encode('utf-8', errors='ignore')), details={"orchestrated": True}, duration_ms=_dur)
            except Exception:
                pass
            diff_output = git.get_diff()
            emit("patch", "Changes applied successfully.", diff_output)
            emit("success", "Task complete.")
            # keep proposed diff in result; data event contains working tree diff
            return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="applied", events=events, shared=shared)

        try:
            if getattr(engine, "_audit", None):
                engine._audit("apply", "error", tool="git_apply", args_summary="{diff_bytes=%d}" % len(shared.diff.encode('utf-8', errors='ignore')), details={"error": str(res.error)[:300], "orchestrated": True}, error_type="git_apply_failed", duration_ms=_dur)
        except Exception:
            pass
        emit("error", f"Patch failed: {res.error}")
        return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=trd, outcome="error", events=events, shared=shared)

    except Exception as e:
        emit("error", f"Orchestration failed: {e}")
        return RunResult(diff=shared.diff, plan=shared.plan, review=shared.review, test_results=shared.test_results, outcome="error", events=events, shared=shared)
