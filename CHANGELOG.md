# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) while in early development (`0.x`).

## [Unreleased]

### Added
- **Provider model validation/sync CLI:** `coding-agent providers check` queries provider `/v1/models`, normalizes model IDs (`models/<id>` == `<id>`), reports missing configured models, and can mark them in state_db; `providers sync` dry-runs by default and `--apply` updates `config.toml` with `.bak` backup (tomli-w rewrite; comments may be lost).
- **Trace report quota summary:** `coding-agent trace report` now includes per-provider `429/rate_limit` and `cooldown_events` in JSON and formatted output.
- **Compare run artifacts:** added `docs/compare-runs/1.10-1.13` with reports, audits, traces, and logs for diff vs edit regression tracking.
- **Universal LLM output guard:** `core/output_guard.py` provides model-agnostic checks (empty/truncated/refusal/invalid JSON/schema/empty result/too short) at the router choke point; `llm_output_guard` observability events record ok/error_type/failure_class/detail/role/provider/model/expected for every LLM response. `ChatResponse`/provider completion now carry `finish_reason`/`usage` when available.
- **J4 node pool (basic, opt-in):** `core/pool.py` (`Node`/`NodePool`, synchronous selection by priority/least-loaded/tags, capacity/active count, node-level health/cooldown/circuit-breaker with half-open probe), `[nodes.*]`/`[pool]` config parsing/writing, router integration (pool-first with fallback to role-specific/chain; trace `node`/`selection_path` including `node`/`node_fallback`), and `prefer_tags` propagation for pool selection when configured.
- **Security/execution safeguards (incremental):** centralized tool argument validation (`core/tools/validation.py`, `ToolRegistry.execute/validate`) with repo-path constraints and basic limits; prompt/tool-result data shielding (`retrieved_data`/data-not-instructions markers) to reduce prompt-injection risk.
- **Opt-in audit logging:** `core/audit.py` JSONL audit events for tool calls and git `branch`/`apply` actions with request IDs, `duration_ms`, `error_type`, and redacted argument summaries (no secrets, file contents, HTTP bodies, or full shell output). Configuration via `--audit-log`, `agent.audit_log`, or `CODING_AGENT_AUDIT_LOG`; write locking and best-effort failure handling.
- **Audit for failed patch checks:** orchestrated diff flow records `apply_check` audit events (`patch_check_failed`) per failed `git apply --check` attempt with error, attempt/fix attempt, and affected diff paths.
- **Orchestrated edit mode (opt-in):** `--edit-mode` (`--orchestrate`) generates targeted JSON edits for existing files instead of unified diffs, with chained in-memory validation/simulated dry-run previews, clean-working-tree requirement for apply, `--confirm` on simulated diff before mutation, transactional apply + rollback, and `edit_check`/`edit_apply` audit events.
- **Edit-check audit diagnostics:** `edit_check` audit events include truncated `failed_old_string` and `near_match_found` to diagnose anchoring failures from compare logs.
- **Interactive apply confirmation:** `--confirm` prompts before `git apply` in interactive mode (rejected with `--json` or non-TTY; dry-run skips prompt). Approved applies record audit `success`; user rejections skip apply and record audit `apply` `outcome="skipped"`.
- **Observability deepening:** enriched trace summaries and trace aggregation/reporting (`coding-agent trace report <trace.jsonl>`, `core/trace_report.py`) with latency/TTFT/token stats and selection/provider/node breakdowns; token usage aggregation across traces; best-effort TTFT measurement for current non-streaming calls (total-latency proxy, `ttft_kind=total_proxy`).
- **Prompt formatting regression tests:** `tests/test_prompts_format.py` validates all `.format()` prompt templates and placeholder sets to catch unescaped literal brace regressions (e.g. edit-mode prompt `KeyError`).
- **Exec runner abstraction + OCI runner (opt-in):** `ExecSpec`/`ExecRunner` with `LocalRunner` and `OciRunner` (`docker` default executable, `podman` supported). New `[tools.exec]` config: `runner`, `oci_executable`, `oci_image`, `oci_network`, `oci_read_only_root`, `oci_memory`, `oci_cpus`, `oci_pids_limit`, `oci_extra_args`. OCI mounts repo at `/work`, defaults to `--network none` and read-only rootfs, passes env allowlist via `-e`, and reports `runner` in tool/audit results.

### Changed
- **`run_shell` hardened (config gate + allowlist + env sanitization):** `run_shell` is registered only when `[tools.exec] enabled = true`. Default mode is `allowlist` (exact argv match, `shell=False`, env allowlist, timeout cap); `restricted-shell` is explicit opt-in. Env sanitization, policy/argv audit details, and docs/architecture/AGENTS updates included. Guardrails remain best-effort, not a security boundary; no sandbox isolation by default.
- **`run_shell` runner support:** `run_shell` can execute via configured runner (`local` default, `oci` opt-in). Local behavior preserved by default; OCI is opt-in hardening, not a complete security boundary.
- **Finnish documentation restructure:** user-facing Finnish docs reorganized under `docs/fi/` with topic-specific files and TOC; `docs/architecture.md` moved to `docs/fi/arkkitehtuuri.md` (old path kept as stub); root `README.md` reduced to a landing page linking to the FI docs.
- **Planning docs:** added `docs/suunnitelmat/provider-extra-body-ja-fallback.md` and BACKLOG entry for provider `extra_body`/vendor request options and content-failure fallback classification (grounded in `core/errors/*` and `openai_compat` review).
- **Provider failure visibility:** router emits clear `provider_down`/cooldown warnings and orchestrator surfaces them in status/error events with deduplicated provider-issue summaries; trace report/analyze.sh expose 429/rate_limit/cooldown/fallback metrics.
- **Edit coverage planning:** `_parse_coverage_plan` filters stopwords and accepts symbols present in task/plan extra context, allowing new symbols not yet in file content while reducing noisy coverage lists.
- **Documentation/backlog:** README, AGENTS, architecture, and backlog updated for pool/audit/confirm/security status, provider health/model sync, compare-run evidence, and current test baseline.

### Fixed
- **Orchestrated apply robustness:** `git_ops.apply_patch` supports `check_only` (`git apply --check`), and the orchestrator now verifies generated diffs and retries coder fixes with `RETRY_APPLY_FAILED` context before confirmation/apply (separate apply-fix budget), so `--confirm` is requested only for check-passing diffs.
- **Edit-mode prompt formatting:** escaped literal braces in edit prompt templates (`USER_CODER_EDIT`, `RETRY_EDIT_INVALID`) to prevent `str.format()` `KeyError` crashes during edit orchestration.
- **Edit JSON retry prompt:** `RETRY_EDIT_INVALID` now explicitly requires a single JSON object with top-level `edits` array and rejects plan/markdown/bare-array responses, targeting `missing_edits` failures.
- **Edit anchoring diagnostics:** improved `old_string_not_found` near-match hint to align non-empty lines, normalize quote style diagnostically, and show exact file lines; `RETRY_EDIT_FAILED` now explicitly instructs copy-paste from file/near-match; `edit_json_parse` audit includes truncated `raw_preview`.
- **Output guard validation_exhausted compatibility:** router now marks `validation_exhausted` for guard-based rejections too, so orchestrator edit-JSON retry flow still triggers.
- **Diff→edit fallback (2.4, opt-in behavior in diff orchestrator):** when diff `git apply --check` exhausts attempts with `patch_check_failed`/`empty_patch`/`apply_context_mismatch` on existing-file localized changes, orchestrator falls back once to edit mode (only when another outer attempt remains), rebuilds edit coder context, runs coverage planning, audits `orchestrate_fallback`, and records `fallback_used/fallback_reason/fallback_succeeded` in the final orchestrate event. Guards: no fallback for `/dev/null`/new-file/deletion diffs or last outer attempt; coverage symbols reset on planning failure. Compare runs 1.10-1.13: fallback triggered on 01/06 when applicable and succeeded in those cases; edit remained 5/5 pytest_ok in 1.10-1.13.
- **Edit retry prompt:** near-match diagnostic now emits `RECOMMENDED_OLD_STRING` and `RETRY_EDIT_FAILED` instructs the model to copy it verbatim when present.
- **Edit anchor auto-repair:** when `old_string_not_found` has a 100% normalized (non-empty line + quote) near-match and the exact file slice is unique, orchestrator auto-repairs the anchor and audits `edit_anchor_repair`.
- **Edit prepend anchor:** empty `old_string` is accepted as a prepend-at-file-start edit anchor (schema + simulation/validation), fixing top-of-file insertion failures.
- **Provider health quarantine:** permanent model/config errors (`NOT_FOUND`, `MODEL_NOT_FOUND`, `INVALID_REQUEST`) now trigger 24h circuit-breaker quarantine instead of immediate retry loops; auth errors remain non-long-cooldown.
- **Providers check UA/normalization:** added descriptive User-Agent for `/models` checks (Cloudflare 1010) and normalized `models/<id>` vs `<id>` to avoid false missing-model reports.
- **Compare analyze semantic check:** `agent-compare-tools/analyze.sh` now applies semantic diffs with `--recount --whitespace=nowarn` and normalizes difflib-style patches missing `diff --git` headers; fixed false 04/05 apply_check_fail reports.
- **Repo path containment:** `context.read_files_for_context`/`select_files_for_task` now use `Path.is_relative_to` instead of string prefix checks, closing sibling-directory escape (`/repo-sibling/...`). Added regression tests for sibling/`..`/symlink escapes in context and builtin read/write/edit/list_dir tools; hardened grep fallback and semantic search scanning to skip symlink-resolved paths outside repo root.
- **Scoped agent rollback:** added `GitRepo.snapshot_paths`/`rollback_paths` for agent-scoped recovery. Orchestrator edit/diff apply failures now restore only agent-touched paths (and remove agent-created untracked files) instead of `git checkout -- .`, preserving unrelated dirty tracked user changes. Edit-mode snapshots are captured at validation time to restore the validated baseline.

## [0.1.0] - 2026-11-15

Initial release of `coding-agent`, a local Git coding agent using OpenAI-compatible chat completion endpoints (e.g. Ollama and cloud providers).

### Added
- **Core workflow:** planner → context selection → coder (unified diff) → optional reviewer → `git apply`, with retry handling for invalid diffs, apply failures, and reviewer-requested changes.
- **Installable package & CLI:** `src/` layout, `pyproject.toml`, `coding-agent` entry point, and `python -m coding_agent.cli.main` support.
- **Configuration system (`config.toml`):** providers, role chains (`planner`, `coder`, optional `reviewer`), cooldowns, validation, and `--config` support.
  - **Config resolution (replace priority):** explicit `--config` → `./config.toml` → `<repo>/config.toml` → global XDG `~/.config/coding-agent/config.toml`.
  - **Config management commands:** `config path`, `config show` (effective config with secrets masked / env refs shown), `config validate`, `config init` (`--global|--repo|--path`, `--force`).
  - **Config model helpers:** `to_dict()`/`from_dict()` and TOML writing support (`tomli-w`, with fallback for simple templates).
- **Safe Git workflow:** repository checks, working tree/branch status reporting, automatic `agent/<timestamp>-...` branch creation by default, `--dry-run`, `--no-branch`, and diff save support (`--save-diff`).
- **Context & file selection:** Python-focused repo mapping (AST), lightweight summaries for other files, ignore/size safeguards, path safety checks, and planner/keyword/grep-assisted file selection with context limits.
- **Provider & routing layer:** OpenAI-compatible provider abstraction, role-based fallback chains, cooldown handling, and transient error retry behavior.
- **Reliability & security hardening:**
  - Safe HTTP utilities for internal/local vs external/public calls (`core/utils/`).
  - Normalized error parsing/integration (`core/errors/`) with provider-aware handling in the router.
  - Initial J4 resiliency/observability: improved circuit-breaker/cooldown behavior in router (exponential cooldown + max/jitter, half-open retry after expiry, error-type-aware handling), lightweight JSONL request tracing (`core/observability.py`, engine/router integration, `CODING_AGENT_TRACE_FILE`), basic trace redaction, optional usage capture in traces, and configurable per-run LLM call budget / cooldown limits in agent config.
- **Agent/automation support:** `AGENTS.md`, `--json` JSON Lines event output, verbose logging, and documented CLI exit codes (`0/2/3/4/130`).
- **Prompt management:** centralized LLM prompts and retry instructions in `core/prompts.py` (English prompts) used by the engine.
- **Documentation:** `README.md`, `docs/architecture.md`, and `BACKLOG.md` (project roadmap/status).
- **Testing & quality tooling:** unit/integration tests (`pytest`, `PYTHONPATH=src`), `ruff` configuration, and CI workflow (`.github/workflows/ci.yml`).
- **Tooling/loop and external info tools (J2/J3, opt-in):** experimental tool-loop path (`--tool-loop`, `agent.tool_loop`), builtin tool framework/registry, validation tools, and controlled package/docs/web lookup tools.
- **Information retrieval (section 1.1 continued):** local vector semantic index/search (SQLite + hashing embeddings, offline), `semantic_index_build` tool, optional tree-sitter chunking integration, and optional LSP workspace-symbol tool hook (`CODING_AGENT_LSP_COMMAND`).
- **Architecture/routing and context handling (section 2, continued):** explicit tool routing metadata in specs, standardized tool-result summarization with source-aware reliability/confidence/stale_risk metadata and automatic staleness/conflict handling, token-estimate-based context/result budgeting with relevance-prioritized persistent scratchpad memory in long tool-loop sessions, deeper optional LSP tools (definition/references/hover/diagnostics/code actions/rename + repo-scoped workspace-edit apply path), and additional best-effort checks (`run_typecheck`, `run_tsc`, `run_eslint`).
- **J5 orchestration (in progress):** `core/roles.py` and `core/orchestrator.py` add role-based context and a linear planner→coder→tester→reviewer diff orchestration skeleton with CLI `--orchestrate` (opt-in), including compact `TestResults` shared to reviewer. Added backward-compatible role-specific configuration (`roles.<name>`: `chain` plus `enabled`, `retry_on_changes`, optional `model`/`provider`/`prefer_tags`/`temperature`) and runtime application in router/orchestrator/engine (role-specific provider/model/temperature first, chain fallback on failure/cooldown with circuit-breaker/budget respected; trace `selection_path`/fallback events). Tester automation (initial): when enabled, orchestrated runs execute validation via `run_tests` (pytest, builtin exec path with timeout/safety handling), report compact observations to reviewer, and fail without reviewer on test failures (no auto-retry); timeouts/blocking/no-tests/unavailable runner handled as non-crashing observations. `prefer_tags` remains passive metadata for future pool selection.

### Notes
- Runtime dependencies include `platformdirs` and `tomli-w`; development extras include `pytest` and `ruff`.
- This is an early `0.x` release; CLI/config behavior may evolve, but current compatibility and exit/event semantics are documented.
