# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) while in early development (`0.x`).

## [Unreleased]
- Remove unused imports and narrow a TOML highlighting helper’s visibility to eliminate egui compiler warnings.
- Add a live GTK4 regression test for Gemini plan execution, generated run configuration, and the applied diff in Run History.
- Preserve the Gemini OpenAI-compatible base URL in GTK4 planning chat and load dotted API keys from the environment or Forgepath’s .env file.
- Use the shared API key lookup for GTK4 catalog requests and preserve dots in credential values.
- Verify and fix GTK4 cloud capability tag imports from Models.dev, OpenRouter, Gemini, and Hugging Face.
- Apply the GTK4 cloud model refresh dialog’s price-tier filters to catalog metadata and price updates.
- Align the user and developer documentation with the CLI, API budgets, model catalog routing, error rules, and GTK4 configuration.
- Add `api_key_optional` for providers/nodes so a configured `api_key_env` can be used when present but does not block keyless access when missing (no missing-key skip/quota-budget side effects for optional keys); mark GrexLabs router as optional-key; expose the toggle in the GTK4 router draft editor.
- Remove the obsolete core config path field from GTK4 project/program settings UI.
- Fix GrexLabs/Hanzo/PlugSky draft error-rule templates to use supported rule conditions and match shared cooldown policy conventions, restoring error-rule validation and pytest.
- Support `attempts_status_any` in error-rule conditions (with attempt-status extraction from provider error payloads) so GrexLabs 503 "all upstreams unavailable" responses with downstream 429 attempts can be classified as rate-limited.
- Isolate Python symbol-analysis tests from the shared on-disk symbol cache to prevent false `ast.parse` call-count failures.
- Allow cloud providers to appear in the project backup-connection picker unless they are already in that backup list or are a local-instance engine base, instead of hiding them by mode/role assignment.
- Store project backup providers per role (`role_backup_services`) so the same provider can be a backup for multiple roles without being reassigned; generation merges per-role backups into role chains and avoids consecutive duplicates.
- Add a refresh-options dialog in GTK4 cloud model selection help (free/paid/unknown/tags/prices) and wire tag/price refresh actions.
- Fix `gonkabroker`/`nscale` error-rule lint regressions (remove shadowed 429 code/policy entries).
- Route tester failures and missing-test observations (pytest exit code 5) back to the coder as fix feedback, then rerun the test loop.
- Do not treat reviewer execution errors as approval: reviewer failures now block/reject apply instead of letting the task be marked complete.
- Fix ruff lint failures in core config/router/state_db (import order and loop-variable binding in API budget settlement).
- Add an opt-in trial for help-DB-aware routing: when `agent.model_help_db` and `agent.model_help_routing` are set, the router reads model tags from `help.sql` (supports `~` paths) and applies a small soft ranking bonus/penalty (no hard override of explicit selections).
- Preserve unknown core-config sections in GTK4 project settings and merge them into generated runtime config, so Python-supported settings (including `model_help_db`/`model_help_routing`) can live in the same project config file.
- Unify router error-rule references: remove duplicate inline `[errors]` blocks from router TOMLs, point providers to their matching `error-rules` templates, and replace machine-specific absolute template paths with portable repo-relative paths.
- Fix lint/policy mismatches in new `gonkabroker` and `nscale` error-rule templates and update audited 499 routing expectations for newly added request-cancelled templates.
- Update GTK4 router graph to load referenced error-rule templates (relative/`~` paths) when inline `[errors]` is absent and to visualize rule-based templates.
- Save checked cloud models per project and use the selected provider model lists for switching during runs.
- Refresh cloud model metadata only from the picker’s Refresh button and use stored SQLite data on open and navigation.
- Share missing tags and roles between base models and `:free` or `-free` variants while keeping route price tags separate.
- Switch GTK4 model pages using cached SQLite-backed results and keep the current provider when background data arrives.
- Show the paid tag only when pricing data identifies a paid route for the exact provider and model.
- Keep free tags scoped to the exact provider model route, including separate OpenRouter free variants.
- Build cloud model row widgets on demand as GTK4 scrolls instead of constructing a full provider page on navigation.
- Fill missing cloud model tags from matching model IDs across providers while keeping pricing tags provider-specific.
- Shorten the Finnish cloud model free-tier tag label to “Ilmainen”.
- Tag cloud model identifiers ending in a separate free suffix and include them in the free model filter.
- Add separate free, paid-only, and unknown API route filters to the GTK4 cloud model picker. Free and paid-only selections are mutually exclusive. The free filter hides paid prices while retaining route tags. Free-only rows use the tag without a redundant route label.
- Import tags for newly added cloud models without invalidating the other models’ tag cache.
- Reuse translated model tag search labels and cache successful catalog tag refreshes in SQLite.
- Cache cloud model filter results across page changes in GTK4.
- Fix a GTK4 build error caused by the pricing and model tag views sharing a database path.
- Add Gemini API and Hugging Face Hub as sources for automatic cloud model tags in GTK4.
- Import cloud model capabilities from Models.dev and OpenRouter as searchable SQLite tags in GTK4.
- Clarify how the routing plan separates sourced model capabilities and prices from pool tag preferences.
- Support Firejail profiles and the gVisor runsc runtime for allowlisted shell commands.
- Document the planned per-service and per-model thinking and temperature controls, run overrides, and budget-aware adaptation.
- Add local JSON API budget reports and token allocation using the project routing database.
- Enforce opt-in project API budgets on primary and fallback routes with shared reservations, persistent usage, and optional monetary caps.
- Persist project API budget rules, paid token allocations and corrections, and free or paid usage in the routing state database.
- Document project and provider API budgets, token allocations, and persistent free-route usage tracking.
- Persist token-price changes and show percentage and direction columns in pricing history.
- Display model price history with old and new token prices in the pricing comparison view.
- Compare free and paid cloud API routes and preserve price changes in SQLite.
- Normalize cloud provider token-price rows and omit prices billed in unrelated units.
- Show pricing cache data on cloud model selection rows and separate Google model IDs that share pricing tables.
- Show paid model input and output prices per million tokens alongside cached free API routes in GTK4.
- List free OpenRouter, Groq, and Gemini API routes in GTK4 with a SQLite cache and background refresh.
- Record official model API pricing and free-tier sources for OpenRouter, Groq, and Google AI Studio.
- Plan separate free and paid model API prices before infrastructure price tracking.
- Document the plan for cloud model capabilities, free and paid tiers, project-based routing, and later sharing.
- Fix flaky GTK4 retry-history end-to-end test by waiting for the retry button to become sensitive before the second retry click.
- Fix GTK4 `chat_run_commands_offline` test to match the current model-window SpinButton UI (widget lookup and value API).
- Speed up GTK4 cloud model selection help by reusing list rows (setup/bind) instead of rebuilding row widgets on every bind, chunking large provider model lists into pages, and skipping unchanged row rebind work to reduce pagination lag.
- Remove the redundant “Ask AI about the models” button from the cloud model help dialog.
- Show a small loading window during cloud model help initial load, page changes, and metadata refresh apply so the UI reports progress while work completes.
- Fix duplicate `egui-tests` job definition in `.github/workflows/ci.yml`.
- Fix GTK4 run-config generation to read `lan_allowlist` and prompt-guard settings from saved UI settings (project value wins, global fallback), and persist `lan_allowlist` in project UI settings so it is applied to generated runtime config.
- Make the account-quota breaker run-scoped: after `insufficient_quota`/`QUOTA_EXCEEDED` the same provider account is skipped for the rest of the run, while only the failed model keeps its normal cooldown. Other same-account models are not persisted as account-down across runs; the next run makes one detection attempt and can block the rest of that account for that run.
- Make `agent.max_quota_attempts_per_account` (default `1`) the configurable per-account quota-attempt limit (GTK4 project settings + config); document the run-scoped quota behavior.
- Fix config `state_db` round-trips to preserve an explicit disable (`state_db = false` / `off`) instead of falling back to the default state DB path and reloading persisted provider cooldown state.
- Fix false stale-model warnings by normalizing configured-vs-listed model names (accept `models/` prefix variants) in the CLI config check and router dynamic-first stale detection.
- Downgrade stale-model messages when a configured model is missing from `/models` but has already succeeded in a direct call in this run, and only emit the "using available model before first request" replacement message when a replacement is actually selected.
- Improve missing-model suggestions for versioned names (for example suggest a Gemini 3.x flash variant instead of no match).
- Fix GTK4 project settings compile error (temporary allowlist/denylist strings).
- Split GTK4 UI persistence: keep project-specific data in project settings files and store machine/program settings (core config path, routing DB, LAN allowlist, prompt guard, sandbox/git-write, OCI/bwrap, tool-loop/hot-reload/rate-limit/auto-sync defaults) in global GTK4 UI settings, with backward-compatible fallback from legacy project files.
- Prune stale model-limit/response-token overrides for providers not used by the selected project when opening/saving the GTK4 Model limits window.
- Make GTK4 chat view auto-scroll to the bottom reliably when new or streamed messages are appended.
- Extend core non-chat model name filtering (music/lyria/kokoro/banana/speech/sound/sfx) and drop obvious non-chat candidates before routing/quality selection to avoid noisy or unsuitable model attempts.
- Add a last-resort context compaction for oversized retry prompts (keep system + latest messages) before reporting context-budget exhaustion.
- Truncate review feedback and previous diff in edit-mode coder revision prompts to reduce context overflow risk.
- Filter non-chat model names (TTS/image/audio/embedding/guard/language variants) out of dynamic model switching candidates in the core router.
- Raise the built-in provider `max_ctx` default from 4096 to 8192 to avoid undersized automatic context budgets when no explicit model window is configured.
- Preserve the automatic input budget when adding an inherited role response reserve for any provider, including fallbacks.
- Treat a manual GTK4 model limit as an input budget and send the sum of input budget and response reserve as Ollama’s request context size.
- Add provider-, model-, and role-specific response token budgets with effective budget sources in routing traces.
- Prefilter obvious non-chat model names (safeguard/prompt-guard/TTS/embedding/audio/image/vision/translate/OCR/rerank/moderation and language variants) from GTK4 model picker and local model discovery.
- Move the GTK4 model limits opener from global settings to project settings (limits still save to global UI settings).
- Add a GTK4 model limits window for per-model context window overrides filtered by active project providers and roles.
- Centralize GTK4 combo/spin/dropdown construction so scroll-focus behavior applies across the UI from one place.
- Prevent unfocused GTK4 combo/spin controls from changing values on mouse wheel scroll.
- Use a numeric spin control for per-model context window overrides in GTK4 settings.
- Add an explicit local-engine flag to GTK4 router drafts and show `num_ctx` only when it is enabled.
- Show GTK4 router draft `num_ctx` only for Ollama/local providers and default it to 8192 when applicable.
- Use a numeric spin control for provider `num_ctx` in GTK4 router drafts (min/max/step values, empty when unset).
- Auto-add selected Node-mode providers to GTK4 project backup services during graph sync so role-assigned nodes are wired into routing automatically.
- Let the egui Blueprint editor open a TOML policy passed at launch.
- Simulate scripted provider failures, failovers, and rate-limit waits using the real router and a virtual clock.
- Add a shared, opt-in Blueprint simulation archive with deterministic replay and policy comparison.
- Add editable provider package imports and safe exports shared by the GTK4 and egui editors.
- Add an egui provider package report and build the rule palette and template forms from the shared catalog.
- Include parser profile details and separate validation and test outcomes in the provider package report.
- Add egui test run to the CI workflow.
- Fix provider error policy tests to expect the explicit 499 request-cancelled rule for `exaone` and `vaaya` templates.
- Split the egui editor module further into policy I/O, rules UI, testing, and app helper modules.
- Split the egui blueprint editor `main.rs` into `editor` and `simulation` modules.
- Finish the GTK4 `app.rs` split by moving actions and utility helpers into `app/actions.rs` and `app/util.rs`, leaving a thin coordinator module.
- Extract GTK4 error blueprint window from `app.rs` into `app/error_blueprint.rs`.
- Extract GTK4 chat/runner and MCP memory handling from `app.rs` into `app/chat.rs` and `app/mcp.rs`.
- Move the GTK4 default planning prompt into `app/prompts.rs` and reduce GTK height-for-width label measurement warnings in the composer/model picker.
- Split the largest GTK4 `app.rs` UI builders into `app/` modules (router drafts, project settings, settings page) as the first phase of the app.rs refactor plan.
- Add a Finnish plan for splitting the GTK4 `app.rs` into smaller responsibility-based modules.
- Move GTK4 `app.rs` test module into `src/forgepath/ui/gtk4/src/tests/` to match the UI test layout.
- Add `--fix` mode to `scripts/check_error_rules.py` for safe automatic correction of missing draft status.
- Add missing draft status to `routeway-error-rules.toml` to match the provider error-rule template standard.
- Add `scripts/check_error_rules.py` to validate provider error-rule TOML files against the project standard and report violations.


## [0.5.0] - 2026-12-17
- Make GTK4 cloud provider catalog default tier levels, countries, and regions editable via a defaults editor window; save and read the lists from the project data directory.
- Record the GTK4 verification of saved PG-3 web modes and filtered Ollama context in the prompt injection plan.
- Add opt-in filtering of individual web search results before they enter model context (PG-3).
- Document the planned opt-in filtering of flagged web search results (PG-3).
- Record PG-2 verification with Ollama and Prompt Guard 2 86M, including the final response echoing an instruction from a flagged search result.
- Add optional local Prompt Guard warnings for agent input, repository context, and tool results including retrieved web content (PG-2).
- Document the 22M and 86M Prompt Guard comparison on Finnish and mixed-language inputs for PG-2 planning.
- Document FPP inspection verification with Llama Prompt Guard 2 22M (PG-1).
- Add optional local prompt injection warnings to provider package inspection (PG-1).
- Document the optional prompt injection warning plan for FPP inspection and agent inputs, including retrieved web content.
- Add provider package parser/profile view API and `providers package-view --json` for editor integration (FPP-4 progress).
- Add cloud identity config-source support (`deployment_id`/`api_version`) and contract fixtures for OpenAI/Azure/Bedrock shapes (GFI-B9).
- Document local engine model identity support and add identity fixture/contract tests (GFI-B8).
- Add engine-specific model identity adapter layer (OpenAI-compatible default, Ollama/Azure/Bedrock profiles) (GFI-B7).
- Preserve configured model on provider endpoint candidates (`configured_model`) for dynamic-first routing (GFI-A5).
- Detect stale configured model before first request and switch to an available dynamic model when policy allows (GFI-A4).
- Fix builtin Python tool checks to use the current interpreter (`sys.executable`) instead of `python3`.
- Make model sync config apply CLI-only with timestamped backups in `~/.config/forgepath/backup/` (GFI-A3).
- Add model-identity engine extension plan and backlog items (GFI-B7..B9) for `routers/local/` and cloud providers.
- Document local engine model-identity support (Ollama digest + OpenAI-compatible response metadata) across `routers/local/` engines.
- Store model identity metadata (Ollama digest best-effort, response model/fingerprint, URL-derived deployment/api version) and reset/isolate model stats/quality when identity changes (GFI-B1).
- Add `agent.model_policy` (dynamic-first/static-only/off) and default `auto_sync_models` to `suggest`; dynamic model switching honors policy (GFI-A2).
- Prefer dynamic provider `/models` list in `model_switching` expansion, with static configured model list as fallback (GFI-A1).
- Add `model_quality` prompt-version filtering/migration (B5), Wilson upper-bound pruning with conservative shadow-first defaults (B4), and Monte Carlo/report/override safeguards (B6).
- Make digest/hash/fingerprint stat reset explicit in GFI-B1/GFI-B4 and plan task:85.
- Refine GFI-B backlog with concrete model_quality actions (Wilson upper bound, prompt_version migration/filter, Monte Carlo test, exploration reserve).
- Add GFI backlog plan for Bittinikkari/GTK4 editor + agent integration (dynamic-first routing, model capability tracking, TransactionEngine).
- Add shared FPP Python API and data-driven error-rule template catalog (`providers templates --json`).
- Add local FPP provider package management: pack, inspect, validate, test, install, list, export, remove, and rollback commands.
- Fix CLI errors command stray line and ruff import-order issues blocking CI.
- Normalize `naga-error-rules.toml` to match other provider error templates (draft status, standard auth/cancel/unknown policies, remove non-provider rules and inconsistent extra fields).
- docs: describe Forgepath Blueprint Editor and Simulation in the Finnish error-routing guide.
- egui: make TOML context-menu copy and cut actions apply to the selected text.
- egui: preserve TOML editor selection when using the right-click edit menu.
- egui: move unit tests into `src/forgepath/ui/egui/src/tests/`.
- egui: add TOML syntax highlighting and a right-click edit menu to the policy editor.
- egui: combine policy classification outputs into a single table node with per-row inputs and hit counters.
- egui: add list builder and checked-items example nodes with checkbox editing and wire-connected data flow.
- Resolve inherited provider error templates, separate parser profiles, and local overrides. Show setting origins with `forgepath errors resolve` and pin all template inputs when preparing a router configuration.
- Add typed provider error parser profiles, field predicates, embedded status detection, and bounded trace diagnostics while preserving dotted paths and existing rules.
- Add the Provider Package and Blueprint Editor development plan with dependency-tracked implementation tasks.
- Audit all bundled error templates for shadowed rules, provider-specific matches, cooldown behavior, and cancellation handling. Verify their policies with offline router tests.
- Correct Alibaba error rule precedence, cooldown and cancellation policies, and report partially shadowed code lists in the error-rule checker.
- Record follow-up work for Alibaba error rule precedence, cooldown policy, documentation, and script updates.
- Apply configured maximum cooldowns to BlockRun authentication and access failures, clarify HTTP 499 retry behavior, and document embedded status precedence.
- Add opt-in X-Error-Code fallback, dual-code matching, and bounded trace diagnostics for missed provider error text rules.
- Update the error parser proposal to describe implemented array field paths and link the remaining work to the backlog.
- Relocate the provider error templates and parser proposal to the package data directory and store the Cloudflare template there as a regular file.
- Move provider error templates and the parser proposal into `error-rules/openai-compatible/` and update packaging and documentation references.
- Add and verify explicit rules for the remaining documented Cloudflare Workers AI error codes, and add the supplied provider policy drafts to the repository.
- Distinguish Cloudflare's deprecated SDK (5019) and unsupported LoRA (5005) with separate rules under `METHOD_NOT_ALLOWED`.
- Distinguish Cloudflare Workers AI aborted requests (3008) from timeouts (3007), with fallback to the next model.
- Bundle a dedicated Cloudflare Workers AI error policy for daily quota, temporary capacity, and paid-plan errors.
- Classify Cloudflare Workers AI HTTP 429 with body code 3036 as daily quota exhaustion.
- Support numeric array indices in provider error field paths and read Cloudflare-style error codes from `errors.0.code` in the built-in OpenAI-compatible policy.
- Add a dependency-tracked work plan for backlog follow-ups and link overlapping entries to the same tasks.
- Track partial SSE output, early cancellation, and parallel tester checks as separate backlog tasks with dependencies and acceptance criteria.
- Move guidance on consulting local documentation and plans from the backlog to the agent instructions.
- Include matching local documentation and plans in diff evidence and consolidate the plans directory.
- Verify the two-phase diff evidence collection with an offline regression test.
- Document how agents open related backlog tasks as dependencies are completed.
- Split parallel diff preparation into dependency-tracked tasks and document the backlog convention.
- Clarify completed parallel Git lookups and the remaining dependencies in diff task preparation.
- Link the error editor comparison fixtures and track persistent simulation history separately for each editor.
- Add a dedicated plan for model-aware context collection, bounded repository maps, and offline fallback verification.
- Specify offline acceptance checks for model-aware context collection and repository map construction.
- Record the remaining work for model-aware context collection and bounded repository map construction.
- Include the shared SQLite RPM window reference in node attempt events.
- Document follow-up work for model context budgets, node routing, quota visibility, and offline verification.
- Enforce shared per-node RPM windows and report remaining slots and the next eligible time.
- Record pool node tags and configured RPM limits on model attempts and show them in GTK4 run history.
- Route fallback pool nodes after the role’s provider chain.
- Assign project pool nodes to roles and detach them through GTK4 Models and services.
- Record estimated input tokens and trimmed context sections for each model attempt.
- Record each Planner and Coder attempt’s effective context window and response reserve for run history.
- Configure Planner and Coder response reserves and model context windows from GTK4 AI basics.
- Fit Planner and Coder prompts to each attempted model’s context window and reserve tokens for the response.
- Configure Planner and Coder repository map limits and omit fully included source files from the Coder map.
- Bound the default diff planner’s repository map and prioritize task-related paths and Python symbols.
- Load recent project scratch notes at the start of tool-loop runs.
- Save significant tool-loop observations in project-local scratch notes excluded from Git.
- Quarantine a missing model on Ollama endpoints after a permanent model error (`NOT_FOUND`/`MODEL_REQUIRES_PAID_PLAN`) capped by `agent.max_cooldown_seconds`, and stop the Ollama cooldown carve-out from clearing that quarantine. A dead local model is now tried once per run instead of on every retry round.
- Model auto-sync: when no local `model_stats` evidence exists, the router `model_sync_suggestion` event now queries the provider `/models` listing (5 s timeout, 10 min cache) and suggests the closest related available model (e.g. `qwen2.5-coder:7b` for a missing `qwen2.5-coder:14b`). The startup config check and `providers suggest/check/sync` reuse the same family-aware matcher (`core/model_sync.py`).
- Include untracked new files in `GitRepo.get_diff` as new-file unified diffs, so a patch that only creates files no longer reports an empty diff after a successful apply; emit a status warning if an applied patch produces no working-tree diff.
- Lock the OpenAI-compatible error-rule 413/414 classification with a collected simulation-fixture snapshot test and document the `413 -> REQUEST_TOO_LONG` / `414 -> TEXT_TOO_LONG` split as an intentional policy decision (legacy parser default mapping differs for historical reasons).
- Refine model-specific token estimation with local calibration fixtures (`tests/fixtures/token_estimation_samples.json`) and tests that compare heuristic estimates to tokenizer-measured counts when a tokenizer is available. The heuristic now uses a conservative default for unknown models, a non-ASCII/Finnish density adjustment, and a 15% safety margin to avoid under-estimating context.
- Build Planner and Coder prompt material per model-attempt context budget (repo map, repo evidence, and file context sized to the candidate window) and accept a callable message builder in the router for per-candidate message construction. `read_files_for_context` can keep a keyword-focused tail window when truncating long files so essential end-of-file symbols survive small budgets. Added an offline acceptance test covering 128k primary and 4k fallback models over a 600-file repo with a path-order-late relevant file.
- Focus truncated file context on task-relevant source regions: when a file exceeds the per-model budget, `read_files_for_context` keeps a small header plus keyword-matching/containing symbol blocks (including the last match) instead of only the file head, preserving essential end-of-file symbols on small fallback models.
- Budget repair-loop feedback for diff tasks: engine retries rebuild coder messages with the model budget and cap invalid-diff/reviewer/apply feedback so the task and essential error details remain within small-model context windows. Orchestrator retry feedback messages are also length-capped.
- Record trimmed context paths and line ranges locally for run investigation without logging source code. File/repo-map trimming reports omitted paths and line ranges, and the engine persists them as scrubbed local JSONL records under `~/.cache/forgepath/context_trim/`.
- Show context window value source in trace diagnostics: router records effective window plus separate `model_setting`, `service_default` (provider max_ctx), `local_engine` (num_ctx), and `gtk4_override` fields so the origin of the context limit is visible. GTK4 UI overrides are bridged as `gtk4_model_context_windows` in provider config (separate from manual `model_context_windows`) and take precedence in router source selection.
- Add regression tests for node RPM key alignment: the same node shares its RPM window across models, the same endpoint with different node IDs keeps separate RPM windows, and shared SQLite state enforces the node RPM budget across router instances.
- Separate node RPM window release time from the next actual retry attempt in rate-limit diagnostics by reporting `node_next_attempt_at` alongside raw `node_rpm_next_at` when another quota/cooldown makes the real retry later.
- Make context file count configurable (`agent.max_context_files`, default 12) instead of hardcoded in engine; exposed in config defaults/validation and GTK4 AI basics settings.
- Add routing regression tests for missing limit-catalog provider handling, unknown provider references in role chains, pool node identity changes, and roles with no usable candidate.
- Add a local repeatable routing test covering separate Planner, Coder, and Tester role chains with dedicated fallback providers.
- Extend shared GTK4 local test material (`retry_history_test.rs`) with context-budget setting (`max_context_files`) and node RPM-limit assertion alongside existing plan-continuation flow.
- Fix GTK4 run-config generation to allow UI-only settings (e.g. `max_context_files`) when no existing project config file is present.
- Extend shared terminal monitor local trace fixture with model-chain/failover, context-window source, and node RPM next-attempt fields in the plan-retry test material.
- Clarify documentation that "terminaalimonitori" refers to Forgepath terminal trace monitor (`forgepath monitor`/`status`), also used for benchmark run monitoring.
- Update the model-context-budget plan/backlog status to record the remaining open work: `build_repo_map` still builds the full map before budget trimming.
- Add backlog items for default-path verification gate, parallel local prework/caching, run wall-clock budget + configurable retries, streaming, worktree-based isolation, golden-task CI regression, tree-sitter default, diff/prompt safety hardening, and root artifact cleanup.
- Add a lightweight post-apply verification gate to the default diff path (changed Python AST/syntax check, optional ruff on changed files, pytest for changed test targets) before reporting task completion. Failed verification rolls back uncommitted changes and requests a repair diff; `--no-verify` / `agent.verify_default=false` disables it.
- Parallelize local evidence git-history lookups (per-file and keyword log searches) in the default diff path.
- Add best-effort on-disk cache for repo-map summaries/facts and Python symbol analysis (hash-keyed under `~/.cache/forgepath/repo_cache/`) to avoid repeating expensive repo scans/parses across runs.
- Tighten diff/prompt safety boundaries: block applying diffs that touch sensitive paths (`.git/hooks`, CI workflow/config files) without `--confirm`, warn in dry-run; diff-path prompts retain explicit data-not-instructions boundaries for repo/evidence/file/diff content.
- Make Tree-sitter the default multilingual analysis path alongside Python AST: repo map and symbol analysis use Tree-sitter for supported non-Python languages when grammars are available, with lightweight fallback.
- Use git-worktree-based candidate isolation for orchestrator tester/check runs when the source worktree is clean (fallback to file copy when dirty). Independent required checks run in parallel in isolated worktree candidates while preserving result order; sequential-only checks remain supported (WORKTREE-2).
- Add configurable run wall-clock deadline (`agent.run_deadline_seconds`) and diff retry limit (`agent.max_retries`); the default diff path stops cleanly when the deadline is exceeded.
- Add MVP OpenAI-compatible SSE streaming support (`agent.stream_responses`) with TTFT capture in provider responses; router forwards the stream flag.
- Show partial LLM output during streaming (`delta` events) in CLI text/JSON output and GTK4 run view; diff is still applied only after the full response (SSE-2).
- Cancel in-flight SSE provider requests when the run is cancelled (including while waiting for the next event), without fallback or partial diff apply (SSE-3).
- Prompt for an optional rejection reason after interactive `--confirm` decline and record it as redacted `details.user_reason` in audit events (CLI-1).
- Define router hot-reload boundary (only between traced runs) and keep last valid config on invalid reload attempts (RELOAD-1).
- Document current `--confirm` diff preview limits and add backlog/plan for full diff viewing (CLI-2).
- Add a fixed local/mock golden-tasks regression test suite in CI (`tests/test_golden_tasks.py`) reporting apply rate, token totals, and duration for prompt/routing comparisons.
- Remove forgotten tracked root scratch artifacts (`config.router-test-*.toml`, `config_old.toml`, `totetutusbacklogready.md`).
- Bound `build_repo_map` summary accumulation during scan (`max_summary_chars`, default 2M chars) to avoid unbounded in-memory map strings on large repos while preserving file counts and Python graph facts.
- Document egui vs GTK4 error-rule editor comparison (graph editing, simulation history, live route display) in backlog notes.
- Split diff-path repo evidence collection into general (task-text keyword/notes, started early) and file-specific (per-file git log/symbols after final file selection) phases (DIFF-2).
- Run general diff-path evidence collection in parallel with repo-map build and include relevant `docs/`/`docs/suunnitelmat/` excerpts with source paths in repo evidence (DIFF-3/DIFF-4).
- Add DIFF-5 regression tests for overlapping file-log lookups and preserved evidence content/order when a single git lookup fails.
- Ignore local `.claude/`, `.opencode/`, `doc/`, and `uv.lock` artifacts in Git.
- Document the doctracker `call_graph_view` entity-ID format and wiki lookup workflow in `AGENTS.md`.
- Keep the router-template tier test on its own state database so repeated runs do not reuse global quota reservations.
- GTK4: Add a project setting for `agent.lan_allowlist` (allowed local model IPs) so private LAN Ollama endpoints can be allowed without manual config editing.
- GTK4: Expose core agent opt-in toggles in project settings (`tool_loop`, `hot_reload`, `rate_limits.enabled`, `auto_sync_models`) and write them to generated Forgepath config.
- GTK4: Add a Security tab in project settings for security-sensitive options (`run_shell`/exec, git_write, OCI/bwrap sandbox settings) written to generated Forgepath config.
- Show a separate fallback checkbox next to each enabled service mode in GTK4.
- Automatically connect Node-mode fallback services to their role routing graph.
- Give each role its own frame in the GTK4 enabled services view.
- Fold GTK4 fallback connection controls under separate cloud and local headings.
- Add inline local fallback setup to each role in the GTK4 Enabled view.
- Keep the Enabled view open while configuring local connections in GTK4.
- Fix filtering by service name in GTK4 fallback pickers.
- Use catalog display names for numbered connections across all local inference engines.
- Show numbered local connections in the fallback picker and allow marking an active service in the same role as a fallback.
- Make local connection setup discoverable from the GTK4 enabled services view.
- Make the GTK4 fallback service picker searchable.
- Group enabled GTK4 services by role and allow ordered fallback services.
- Use saved GTK4 routing graph links to build per-role provider chains.
- Route GTK4 project Coder, Reviewer, and Tester selections to their configured services.
- Derive the GTK4 Planner chain from enabled services and remove the separate Planner menus.
- Explain how GTK4 populates Planner service menus and how Node services are selected.
- Label the enabled-services filter consistently in GTK4.
- Explain when to fill in cloud provider account parameters in GTK4.
- Label cloud provider account parameters consistently in GTK4 and its documentation.
- Organize GTK4 documentation into topic guides linked from the README.
- Isolate the weighted quota test from user SQLite state and translate hard-coded source messages and comments to English.
- Allow custom routing SQLite paths in GTK4 project settings.
- Expose the routing state database setting in GTK4 project settings.
- Enable the SQLite state database by default (`agent.state_db="auto"`) so routing, quota, cooldown, and model-quality state can be compared across runs; set `agent.state_db=false` or an empty string to disable it.
- Save the latest GTK4 planning reply with the local /save plan chat command.
- Support top-level JSON model arrays in GTK4 provider catalog discovery.
- Label the terminal monitor retry button without a plan filename and verify the full local retry path.
- Follow shared SQLite cooldowns and retry open plan tasks from the terminal monitor.
- Verify that the GTK4 retry button follows shared SQLite cooldown changes in CI.
- Fix built-in provider error template loading on Python 3.11.

- Fix Python lint errors that blocked the CI test step.


## [0.5.0] 2026-12-13
- Run the offline GTK4 history retry test on Xvfb in CI.
- Add an offline GTK4 end-to-end test for successful and failed plan retries.
- Resume an open plan from GTK4 run history after the shared cooldown expires.
- Show when a shared cooldown has ended and the model can be retried.
- Refresh shared cooldown deadlines directly from SQLite in GTK4 run history.
- Show the recorded shared cooldown deadline and a live countdown in GTK4 run history.
- Persist shared quota cooldowns in SQLite across runs and restarts.
- Persist request and weighted token reservations in SQLite when a state database is configured.
- Add opt-in weighted token budgets and atomic request reservations to routing.
- Test same-provider model switching and cross-provider fallback offline, including GTK4 history labels.

- Show ordered model attempts, fallback errors, and skipped providers in GTK4 run history.

- Add a GTK4 run history window with model activity, stop reasons, and task artifacts.

- Record GTK4 plan tasks, applied patches, and pytest outcomes in a shared run history.
- Document the proposed GTK4 plan-run tracing and progress display.

- GTK4: Ask the planning chat to return concise, runnable Markdown checklists by default.

- GTK4: Require a successful pytest run before marking a plan test task complete.

- GTK4: Save numbered steps under an explicit Markdown Task Checklist as runnable plan tasks.

- GTK4: Show the current plan task and completed and remaining counts in chat.

- GTK4: Save each successful plan task immediately so rerunning a plan resumes its open tasks.
- GTK4: Run open tasks from a saved project plan in document order with `/run plan-2.md`.
- Normalize local provider catalog timeouts and error template references.

- Set the local router catalog verification status and date to the supplied values.
- Discover local provider definitions when filling router drafts.

- Restore unexpired minute and daily request quotas from SQLite for the same provider, endpoint, model, and API credential.

- Parse daily request quota headers separately from the shorter request window and honor both reset times in quota-aware routing.

- Support pay-as-you-go and combined free and pay-as-you-go provider classifications.

- Preserve the `trial` provider default tier when preparing a test configuration without an explicit account tier.
- egui: display expected and actual classifications below failed template tests.
- egui: verify that a failed template case displays Failed and the remaining cases still complete.
- egui: show the current template test and retain the pass or fail result next to each case after a batch run.
- egui: run all six template examples in sequence from Test cases and display each route before starting the next case.
- egui: keep rule boxes and wire geometry stable when displaying simulation results, with UI coverage for all six template routes.
- egui: include a small policy and simulation inputs for all six rule templates.
- egui: verify in-place saves of three inline rules through the Save policy button.
- egui: save validated policy drafts and graph layouts back to the open file, with protection against external edits.
- egui: place rule actions below their fields and remove the synthetic provider-code example from the bundled policy and test cases.
- egui: keep policy rules in editable node forms and remove the collapsed rule summary.
- egui: show a subdued next-step hint when building a new policy graph.
- egui: start a blank policy and add the Network source and rule nodes manually.
- egui: create a missing policy table when adding a rule and preserve an empty table after deleting its last classification.
- egui: remove and restore the Network source from Rule templates and make graph deletion controls consistent.
- egui: show a Delete button on rule drafts, saved rules, fallback, and classification nodes.
- egui: restore policy graph layout and open rule forms from a sidecar, snap moved nodes to a grid, and suppress wheel zoom while a dropdown is open.
- egui: keep the original rule form open after adding a rule and apply subsequent changes in place.
- egui: keep the rule template title after saving and show order and ID inside the node.
- egui: allow removing the fallback node and clarify when draft rules take effect in simulations.
- egui: edit existing rule conditions, provider scope, and classification directly in graph nodes.
- egui: delete selected rule nodes with Delete or the node context menu and update the TOML draft.
- egui: reopen the editable policy graph when selecting Rule templates during benchmark replay.
- egui: add editable Message contains, HTTP status set, and Provider code set rule templates.
- egui: keep benchmark event and result nodes visible throughout playback.
- egui: replay benchmark provider responses, cooldowns, and skips in an animated graph with stepping and playback speed controls.

- GTK4: rewrite `src/forgepath/ui/gtk4/AGENTS.md` for Rust/GTK4 workflow and clarify GTK4 settings storage and commit policy.

- GTK4: add a per-engine model catalog/download-import interface with a shared progress type (fraction, downloaded/total bytes, status text) for the Models progress bar.
- GTK4: improve Models view accessibility (screen-reader labels/descriptions, progress/status accessibility, and text-visible installed/not-installed states).
- Add accessibility as an explicit project goal in AGENTS.md.
- GTK4: show a colored provider readiness dot next to the engine icon on the front page while keeping readiness text visible.
- GTK4: show recent projects by folder name only, keeping the full path as tooltip.
- GTK4: add a small first sidebar conversation menu (right-click/options): rename and delete.
- GTK4: connect planning chat to the selected provider/model (Ollama/OpenAI-compatible chat) while keeping `/run` separate for coding work.
- GTK4: add a minimal first MCP slice (Streamable HTTP, tools/list discovery + settings/tool mapping, chat commands for memory search/save/read/ask/spaces/tools/help, optional space scoping, space ensure/create, clearer MCP error/ignoredFields handling, API key lookup from env or .env file, and opt-in auto memory context).
- Fix Ruff E702 lint errors in `scripts/fill_router_drafts.py` by splitting semicolon-chained statements onto separate lines.
- Fix `pyproject.toml` license metadata deprecation warning by using PEP 639 SPDX license metadata and requiring `setuptools>=77`.
- Include `skills` in the `all` optional dependency extra and set package author metadata in `pyproject.toml`.
- Allow `benchmarks/agent-compare-tools/compare-run.sh` to accept an output directory pre-reserved by `run-compare.sh` when it contains only `.heartbeat`.
- Document watchdog usage for long compare runs and note that `--monitor` requires an interactive TTY (not compatible with watchdog piping).
- Improve diff repair prompts for `empty_patch`/invalid diff responses and add coder guidance to preserve import order and avoid unnecessary imports.
- Add a Finnish model-observation note documenting a narrow Unsloth/Qwen4-35B-A3B-GGUF (UD-Q4_K_XL) agent-behavior test.
- Add a GTK4 planning note for optional notes-recall cues and scaffold profiles.
- Add a read-only Python notes-recall MVP (`core/notes_recall.py`) and config schema for `notes_recall`/`scaffold`.
- Wire notes recall into repository evidence behind `notes_recall.enabled` and `notes_recall.inject_into_planner`.
- Add GTK4 settings schema and a planning-chat notes-recall panel MVP (local read-only hints).
- Add scaffold profile planning/apply (create-missing-only) in Python core and GTK4 `/rakenne` command MVP.
- Add scaffold `.gitignore` planning/apply (create-if-missing, append-missing-lines-only) for Python/Rust profiles.
- Add a default-on Create `.gitignore` option to the GTK4 New Project window (uses selected scaffold profile).
- Add a GTK4 project-settings `.gitignore` editor (add/remove lines, save, reset to scaffold profile defaults).
- Add deterministic scaffold template generation for missing `AGENTS.md` and `docs/CONTEXT.md` files (Python core + GTK4 scaffold/new project flow).
- Wire provider `model_switching` (and optional `models` alternates) into Python router/config so same-provider model fallback works when enabled.
- Make GTK4 `/show plan` list saved plans from `docs/plans/` and accept the `plan <name>` form.
- Ignore Rust build output directories for GTK4 and egui UIs (`src/forgepath/ui/gtk4/target/`, `src/forgepath/ui/egui/target/`).
- Remove previously tracked `src/forgepath/ui/egui/target/` build artifacts from Git tracking (kept locally).
- GTK4: refresh the Ollama downloadable-model catalog from `https://ollama.com/api/tags`, cache it at `~/.cache/forgepath/ollama-models.toml` (seeded from the bundled default when missing), and reload it on refresh.
- GTK4: add a Hugging Face GGUF catalog source (cached at `~/.cache/forgepath/huggingface-gguf-models.toml`) and per-engine download/import paths (Ollama pull, Hugging Face file download, LocalAI import URI); vLLM/SGLang remain model-selection/startup configured.

- egui: document installation commands and runtime requirements in the README.

- egui: zoom the policy graph with the mouse wheel.

- egui: keep simulation status text below Network speed controls.

- egui: animate simulated policy routes with speed control and outcome-colored path markers.

- egui: color input and output pins, connect new rule drafts to the Network node, and add switchable simulation and live trace inputs.

- egui: add spacing between graph output pins and their labels.

- egui: create error rules by dropping templates into the graph and setting match conditions, classification, and priority inside the node.

- egui: prefer the global ForgePath configuration in the Providers tab when no path is selected.

- egui: list configured providers, models, roles, API modes, and error policy overrides in a Providers tab.

- egui: open policy TOML files through a native file picker.

- egui: report HTTP 2xx responses without error details as successful in the policy simulator.

- egui: add a Test cases tab with documented error rules and representative benchmark HTTP inputs.

- egui: allow copying individual simulations or the full session history with inputs and results.

- Add a standalone egui error-policy prototype with TOML editing, route visualization, simulation presets, and session history.

- GTK4: show a labeled removal action in the overflow menu for installed Ollama models.
- GTK4: expand and collapse installed models from the section heading.

- Benchmarks: add standalone `scripts/watchdog.py` and heartbeat updates in compare-run scripts for stall detection during unattended runs.

- GTK4: use a compact variants and GPU button on both installed and available Ollama model rows.

- GTK4: align installed and available model descriptions, move removal into a model menu, and show related model variants and GPU information.

- GTK4: show installed model tags separately and allow collapsing the Installed section.

- GTK4: add a searchable offline catalog of downloadable Ollama models, with installed variants and aliases filtered out.

- GTK4: add a Models window for the active provider with search, model selection, and Ollama download and removal actions.

- GTK4: detect and reuse existing local Ollama, vLLM, SGLang, LocalAI, and llama.cpp endpoints before installation.

- GTK4: use the same grouped setup form for local engine selection and cloud provider configuration.

- GTK4: list saved cloud providers alongside Ollama with selection, editing, and removal, and expose local Ollama name and endpoint settings.

- GTK4: close cloud provider setup on a successful save and retain the discovered catalog when reopening the profile.

- GTK4: reorder cloud fallback models by dragging their handles.

- GTK4: support an ordered list of cloud fallback models and migrate previously saved single fallback models.

- GTK4: select and remember primary and optional fallback models in cloud provider profiles.

- GTK4: allow changing the primary cloud provider catalog directory and include additional user router templates.

- GTK4: build cloud provider presets from router TOML files and refresh the public OpenRouter model catalog while retaining manually added models.

- GTK4: add a cloud provider form for connection, API compatibility, credential references, manual models, catalog preferences, and message sharing settings.

- GTK4: split Add Provider into guided local engine setup, connecting installed Ollama, and opening cloud provider profiles.

- GTK4: show the selected Ollama service and its readiness in the sidebar, and add an Add Provider action to the provider menu.

- GTK4: add a provider menu to the sidebar footer and allow hiding or restoring the locally installed Ollama provider.

- GTK4: add a searchable picker for installed Ollama chat models below the planning composer and remember the selected model.

- GTK4: move the attachment icon to the lower left of the planning composer, with Send on the right.

- GTK4: use a paperclip icon with a localized tooltip and accessible label for attaching text files.

- GTK4: move project creation and opening into the main menu and keep settings in that menu.

- GTK4: add project-specific planning chat history, a resizable and hideable sidebar, and user-selected UTF-8 text attachments.

- GTK4: keep runs cancellable after stdout closes, report process output errors, and deliver the final run event directly to the UI.

- Error rules: mapped Mistral HTTP 403 provider code `1910` to `MODEL_REQUIRES_PAID_PLAN` (quarantine) in the OpenAI-compatible template and cases.
- Compare-run summary: added overall pie-chart SVGs (`ok/fail/skip`) to the per-task model success report.
- GTK4 router drafts: added runtime-config export (`providers` + `router_templates` + `error_policy`) as a manually movable snippet.
- Router prepare: add `error_policy` to prepared provider endpoints when an error template is selected, allow filling missing `error_policy` on otherwise identical existing endpoints, and default GTK prepare roles to `planner,coder,reviewer,tester`.
- Error templates: add `builtin:mistral` alias (same OpenAI-compatible ruleset) and make it the default GTK selection.
- Scripts: add standalone `scripts/fill_router_drafts.py` to fill missing router draft fields and optionally discover models from provider `/models` endpoints.
- Router drafts: fill missing structural fields and discovered model metadata across `routers/*.toml`.

- Code intel: added stdlib same-file Python name resolution (`symtable` + AST) and used it as fallback for `python_goto_definition`/`python_find_references` when `jedi` is unavailable.
- Code intel: marked basedpyright/pyright CLI integration as done (`python_pyright`) and added optional LibCST lexical rename tool (`python_cst_rename`, formatting-preserving, dry-run default).
- Code intel: added best-effort cross-file stdlib name resolution, merged stdlib+jedi+LSP definition results in `python_goto_definition`, made `python_cst_rename` scope-aware via optional `line`, and calibrated semantic chunk budgets from observed chunk-size data.
- Semantic/indexing: made `semantic_index.build()` incremental (mtime-based refresh/removal of stale files), added `refresh_files()` hooks after `write_file`/`edit_file`/`python_cst_rename(apply)` and `git apply`, lazy incremental refresh before `semantic_search`, git-aware `.gitignore` file listing in semantic index and repo map, and a simple polling watcher (`python -m forgepath.core.semantic_index --watch`). Python nav/typecheck: detect repo `.venv`/`VIRTUAL_ENV` and pass it to Jedi/Pyright best-effort.
- Analysis core: added shared `core.analysis_core` facade and `forgepath analyze {symbols,outline,graph,quality} --json` CLI for agent/analyzer reuse.
- Context budgeting: added provider/model-aware token estimation (`core/token_estimation.py`, optional tiktoken) used by engine message-budget compaction; added `count_tokens()` with `disallowed_special=()` and offline-safe fallback.
- Tools: marked tool schema registration/export baseline done and added provider-schema export tests; added Maven Central ecosystem support to `package_info`.
- Tools: extended `package_info` with NuGet/RubyGems/Go basic registry adapters (with mocked tests).
- Exec policy: added configurable `tools.exec.denylist` (exact argv) enforced before allowlist in `run_shell`.
- Exec sandbox: added opt-in `tools.exec.sandbox_profile` (`off|ci|always`) + `sandbox_runner` (`bwrap|oci`) to promote local exec runner to sandbox in CI/always profiles.
- Tools: added safe read-only `git_branches` tool (local branch list with current marker).
- Tools: added safe read-only `git_remote` and `git_stash_list` tools.
- Tools: added gated mutating git tools `git_add`, `git_commit`, and `git_checkout` (branch-only) requiring `[tools.git_write].enabled=true` and confirm (configurable). Guards: no amend/no-verify/force/allow-empty/file-restore, protected-branch block, clean-checkout default, strict branch/ref validation, optional commit paths staging.

- Exec: added opt-in `bwrap` sandbox runner (`tools.exec.runner="bwrap"`) as a lightweight Linux alternative to OCI, with `BwrapRunner`/config fields, engine wiring, tests, and security/docs updates.

### Changed
- Preserve Mistral capacity and confirmed long quota classifications when an opt-in error template would overwrite them. Cover prefixed Workflow codes in the HTTP error parser tests.
- Fix repository Ruff findings and restore collection of a shadowed tool registry test. Preserve the deliberate import-order defect used by the benchmark.
- Document provider-specific error rules in TOML and distinguish them from adding a built-in error class.
- Import a selected provider template tier and its model-specific quota overrides into the request limit catalog. Accept provider templates verified against an account's limits.
- Allow a provider entry to opt in to a router template's error policy. Use the shared rule evaluator for HTTP and embedded JSON errors, apply the selected cooldown, and trace the policy and matched rule before fallback.
- Bundle the OpenAI-compatible error template in the Python package and GTK4 binary. Add TOML import and export for user templates and a checked-provider setup preview that creates a validated test configuration after confirmation.
- Use the same error-rule evaluator in the rule checker and GTK4 Blueprint through `forgepath errors simulate`. Show the matched rule, error code, and cooldown, including the configured fallback.
- Move the OpenAI-compatible error-rule template, graph export, and checker to `error-rules/openai-compatible/`. Mark the template and export as `openai_compatible` and update the GTK4 editor to open the new path.
- Archive smoke run 1.41 and verify that task 02 passes both modes without the earlier false coverage requirement.
- Add a Cooldowns tab to the terminal monitor with UTC start and end times and a live countdown. Keep cooldown and skip events out of Errors.
- Validate edit coverage identifiers against the Python AST or explicit task evidence, and pass ambiguous suggestions to the reviewer for consideration.
- Filter prose and Python keywords out of edit coverage plans before validating proposed edits.
- Archive smoke run 1.40 with timing, provider exhaustion, and the false coverage requirement for the Optional annotation task.
- Stop the benchmark when an orchestrated task runs out of model providers. Preserve partial logs and skip the final comparison report.
- Add a screenshot of the live benchmark monitor to the benchmark guide.
- Translate the remaining Finnish changelog entries into English and document the language requirement in `AGENTS.md`.

### Added
- **GTK4 Rust UI (MVP, phase 1-2):** Added `src/forgepath/ui/gtk4/` (Rust, separate from core) and the plan in `docs/kehitys/gtk4-rust-ui.md`. Testable core without mandatory GTK dependency: bilingual commands, task state machine, Forgepath JSONL event parser, runner command builder, recent-projects store, and append-only chat log with redaction. GUI (`gui` feature): sidebar/project selection, chat/composer, `/run` starts `forgepath --json --dry-run` in a background thread, streams JSONL events to the UI, `/cancel` cancels the run, Enter sends / Shift+Enter inserts a newline, and chat history loads on startup.
- **GTK4 settings and project bootstrap:** New Project window (path/name/Git init/config.toml), program settings at `~/.config/forgepath/ui/gtk4/settings.toml`, project UI settings at `~/.config/forgepath/ui/gtk4/projects/<slug>.toml` (core `config.toml` remains read-only), language selection (fi/en), and a `FileChooserDialog` folder picker.
- **GTK4 router draft editor (MVP):** Separate window for router drafts (`routers/` read-only + `~/.config/forgepath/ui/gtk4/routers/`), search/template/new actions, provider/research/tier fields, editable raw TOML, form↔TOML sync, validation, and save to UI drafts (no `config.toml` writes).
- **GTK4 graph editor (error/router drafts):** Generic `domain::graph` model + Cairo-based `GraphView` (nodes/ports/Bezier links), cursor-centered zoom/pan, node drag, connect/delete, node palette, error-rule simulation (orange route animation), inspector (rule id/code/when + policy cooldown/failure_class), and `rule -> code` save back to TOML.
- **Error-rule spec draft:** Added `docs/suunnitelmat/virhesäännöt/` (rules + cases + checker) for data-first error classification/policy.
- **Router draft inventory/normalization:** Added `docs/suunnitelmat/router-inventory.md` and normalized `routers/*.toml` minimal metadata (`schema_version=1`, `[research]`, no invented numeric values).


## [0.4.0] - 2026-12-07

### Added
- Add opt-in Ruff I001 import sorting and optional formatting for J5 edit candidates, with source excerpts for benchmark E402 diagnostics.
- Added explicitly selected TruffleHog filesystem secret scans with metadata-only output and credential verification disabled.
- Git secret audits report the Gitleaks version and check the Git scan and report-template options before scanning.
- Set the Forgepath core package version to `0.4.0`.
- Archive smoke runs 1.38 and 1.39 with 7/7 diff and 6/6 edit semantic passes, measured durations, and successful Ollama calls above the former 4096-token context limit.
- Accept an optional Ollama `num_ctx` setting in provider configuration and pass it to the native chat API.
- Recover and archive smoke compare run 1.37 with 7/7 diff and 6/6 edit semantic passes. Document five Ollama context truncations and refresh the per-task model charts.

### Changed
- Summarize the observed effect of Ollama context size on long responses in the configuration guide.
- Document the repository rule against hardcoding configurable values in source code.
- Show benchmark preparation immediately in the monitor and report when the launcher has no interactive terminal.
- Show in-progress provider model checks and model calls, with elapsed time, in the terminal monitor.
- Document the terminal monitor command for rerunning benchmark 1.35.

## [0.3.0] 2026-12-06

### Added
- Archive smoke compare run 1.35 with 7/7 diff and 6/6 edit semantic passes. Document 48 edit schema rejections before the prompt fix and refresh the per-task model charts.
- Add a live Errors tab to the terminal monitor with output validation reasons, transport errors, and benchmark task failures. Open it with `5` and select a row for details.
- Archive smoke compare run 1.34 and refresh per-task model charts. A missing Reviewer `code-review` skill aborted all 13 task runs before semantic acceptance.
- Attach the terminal monitor to a diff/edit benchmark with `benchmarks/run-compare.sh --monitor`. Follow task progress, model calls, and cooldowns across the run while preserving per-task trace files for analysis. The benchmark setup uses `forgepath[all]`, which includes terminal support.
- Show cooldown events and skips in terminal trace summaries. The monitor shows the provider, model, error codes, HTTP status, and cooldown end time with a live countdown that updates without new trace records. Exercise them with the synthetic trace demo.
- Add optional terminal trace views with `forgepath status` for snapshots and `forgepath monitor` for live metrics, recent model calls, and detailed provider, call, and event tabs. Install them with `forgepath[terminal]`.
- Add 21 TOML research profiles for locally hosted LLM servers and document their connection details.
- Add nine source-linked African and Oceanian provider research profiles, including two distinct SCX services.
- Document API key eligibility, free tiers, trials, and billing requirements for the 65 provider research profiles.
- Add 60 source-linked TOML research profiles under `routers/` as input examples for future provider import.
- Document 60 candidate hosted LLM API providers by region for the proposed provider profile catalog.
- Add `ruff-format` as a read-only required Tester check in orchestrated diff and edit runs.
- Connect to Streamable HTTP MCP endpoints on localhost and IPv4 or IPv6 loopback without routing through an HTTP proxy.
- Connect to allowlisted read-only remote MCP tools over Streamable HTTP, with JSON/SSE replies, session handling, and optional bearer or OAuth PKCE authentication. Use `forgepath mcp login`, `forgepath mcp tools`, and `--orchestrate --mcp-context FILE` to fetch explicit external context before planning.
- Add a Finnish feature overview covering the default Git workflow and optional capabilities.
- Document four complete TOML configurations for local use, Python orchestration with skills, hybrid model routing, and SQLite memory with MCP.
- Add a complete two-node pool example covering role tags, concurrency limits, local fallback, and trace verification.
- Document a mixed Groq and Ollama node pool, including cloud credentials, shared routing, local fallback, and retry limits for larger pools.
- Discover Agent Skills in the configured directory and inspect names, descriptions, paths, and role assignments with `forgepath skills list`. Discovery reads frontmatter, and orchestration loads instructions only for activated skills.
- Create the configured skill directory and any missing parent directories when listing skills or starting orchestration.
- Support a local SearXNG instance for the opt-in `web_search` tool via `FORGEPATH_SEARXNG_URL`. Fetch JSON results directly over loopback and retain existing query restrictions.

### Changed
- Export the MCP HTTP client and OAuth login helper from the MCP package and normalize stdio, HTTP, SSE, and OAuth operation failures to `McpClientError`.
- Ask coding and review agents to distinguish lint findings from test failures and preserve validation while fixing the underlying cause. Audit opt-in Ruff preprocessing separately and guard MCP tests against live HTTP requests and browser launches.
- Cover loopback MCP requests with and without bearer authentication under proxy settings, and check that missing configured tokens stop requests before connection.

### Fixed
- Always send the edit JSON schema to the coder, including on diff-to-edit fallback. Schema repair requests include a valid JSON example and the validation detail.
- Continue with the built-in role prompt when an optional skill is missing, has invalid metadata, or has no instructions. Warn about the skipped skill and retain other valid skills assigned to the role.
- Retry local model servers on subsequent routing requests after a short 5, 10, 20, and at most 30 second cooldown for connection failures. Bound previously persisted local connection cooldowns from the original failure time and use the short delay for local pool failures.
- Emit the first model sync suggestion immediately and apply the 300-second cooldown only to repeat suggestions.

## [0.2.0] - 2026-12-03

### Fixed
- Allow one J5 edit fallback after completed required checks fail and diff retries are exhausted. The edit candidate receives Tester feedback and must pass the same checks.
- Request JSON objects for edit responses from Ollama and providers that declare JSON mode support.
- Restrict Ruff preprocessing to Python files with changes in the candidate diff, including when a series of edits cancels out.
- Give the benchmark coder a concrete import-placement instruction when Ruff reports E402, F401, or I001.
- Supply literal source excerpts for multiple failed diff hunks and ask the model to rebuild the complete patch using current lines.
- Preserve comments, formatting and line endings when applying model changes with `providers sync --apply`.
- Preserve the Gitleaks executable path for symlinked installations and report an actionable error for Snap launchers.
- Call-site scanning now validates its required argument selector under optimized Python.
- Added per-file Git headers to multi-file edit previews so the tester can apply them. Failed test-copy preparation now logs Git diagnostics in run output and structured traces.
- Cleared 215 `ruff check src tests` errors (imports, typing modernization, UP/B/E/F lint fixes, and small safe refactors) while keeping the test suite green (`630 passed, 3 skipped`).
- **Redaction coverage pass (F2/242, partial):** scrubbed secrets in ErrorParser error messages/details (including response/exception payloads), SafeHTTPError messages/repr, trace emission strings, audit record args/details, CLI stderr/JSON event output, CLI JSON stdout output, logging filter output including `exc_info` tracebacks, and config/core warning/engine preview stderr paths. Scrubbed tool-loop tool results and RoleContext/orchestrator/engine model-context message content before model use, and added central message scrubbing in `ModelRouter.complete_messages` for router-bound prompt paths. Installed redaction filters on existing loggers/handlers, monkeypatched `Logger.addHandler`, and hardened `_RedactingFilter` removal for best-effort 3rd-party logging coverage. Added allow/deny channel/tool-arg/LLM-IO/provider-error regression tests, per-tool arg matrix, non-propagating logger, RoleContext/router scrub regression tests, all builtin tool sensitive-arg scrub coverage, and automatic guard tests for known redaction sinks, raw JSONL sinks, CLI stderr scrubbing, src stderr allowlist, CLI stdout JSON scrubbing, direct provider chat-call boundary, and core raw print() allowlist; updated security/observability docs.

### Changed
- Keep skill instructions within the role budget and retrieve task-matched excerpts from long text references. Skip binary references and bound local reads as well as prompt content.
- Removed the opt-in `restricted-shell` mode. Local and OCI exec runners use argument vectors and reject shell execution. Existing restricted-shell configs must migrate to exact argv allowlists.
- The benchmark viewer highlights edited files, shows their code diff and keeps the previous proposal visible while the next run is in progress. A task sidebar and animated route show where the active task is headed.
- The diff/edit benchmark viewer follows tasks and shows the dependency graph of applicable proposals, with task history available during the run.
- Documented the benchmark launcher, output layout, and the distinction between dry-run and semantic results.
- **Project renamed to Forgepath:** package/import `coding_agent` → `forgepath`, CLI `forgepath` (deprecated `coding-agent` alias kept), config dir `~/.config/forgepath/`, env vars `FORGEPATH_*` with legacy `CODING_AGENT_*` fallback. Historical compare-run artifacts left unchanged as evidence.
- **AGENTS.md versioning reminder:** agents should remind the programmer to consider a SemVer `0.x.y` bump when `Unreleased` has enough user-facing changes. Release dates belong in the CHANGELOG heading `## [x.y.z] - YYYY-MM-DD`, not in the version number; no silent auto-bump.

### Added
- Load local Agent Skills in J5 with `forgepath[skills]`. Configure skills per model role with optional task phrases. Active skills contribute their Markdown instructions and referenced text files to that role's prompt and report their activation reason.
- Document the [GTK4 settings panel plan](docs/suunnitelmat/gtk4.md) for provider tiers, quota files, and model quality settings.
- Record evaluated model quality separately for benchmark and live runs. Add opt-in quality ordering and data-gated pruning, a provider quality report, and an extended edit/diff benchmark with task-specific tests. Document how to filter live rows from the JSON report, refresh it from a UI, and run the extended benchmark with the global config file.
- Load optional provider quota catalogs from the global ForgePath configuration directory, with optional Codeberg refresh and a per-run `--limits-file` override. The router uses configured request budgets alongside live quota feedback.
- **Parallel execution plan (cloud/LAN, worktree isolation):** added backlog item and design plan for concurrent worker runs with per-task `git worktree` isolation, lock/handoff state, provider/LAN concurrency limits, and deterministic merge/review gates; linear orchestration remains default. [Plan](docs/suunnitelmat/moniajo-worktree.md)
- **Provider registry/probe plan + data skeleton (data-driven):** added design plan, backlog items, and a draft builtin `provider_registry` schema/data skeleton under `src/forgepath/data/` (supported Forgepath providers + unverified experimental candidates, `kind`-based, no provider-if model). Included package-data config for JSON registry files. [Plan](docs/suunnitelmat/provider-registry-probe.md)
- **Provider registry doc verification + generic probe engine (data-driven):** verified builtin registry candidates against official docs/web sources where available and expanded experimental candidates (OVH catalog/AI Endpoints, Featherless, Kluster, Parasail, Scaleway, Lambda, Friendli, Chutes, Avian, Tinfoil). Added `core.provider_registry` validation/loader and `core.provider_probe` kind handlers (`openai_compatible`, `local_openai_compatible`, `catalog_list`) using safe urllib wrappers with redacted reports and opt-in chat probe. Added `forgepath providers probe` CLI (builtin/file registry, read-only default, JSON/text output, `--max-bytes`, explicit `--export-limit-draft`). Added probe report schema and FI docs cross-references/examples; live read-only probe confirmed `ovhcloud-catalog` (33 models, 28 available) with larger response limit, while no API-keyed providers had env keys present in this environment. Tightened report schema (typed error/models/catalog/chat defs) and added CLI tests for registry-file/draft-export.
- **Parallel execution architecture.** Documented the roadmap from default linear execution through worktree isolation, locking, handoff, per-worker traces, a bounded worker pool, and deterministic merge and review gates. Updated the architecture diagram and linked the plan. [Architecture](docs/fi/arkkitehtuuri.md)
- **Architecture documentation.** Corrected the project name to Forgepath in the introduction to multi-model and multi-provider routing.
- **Compare run 1.33.** Added the report, metadata, Ruff baseline, and README in `docs/compare-runs/1.33/`. Refreshed the model success summaries and README with `update_model_success.py`. Git continues to ignore `baseline.bundle`, `diff/`, `edit/`, `gpu/`, and `logs/`.
- **Comparison report.** `benchmarks/agent-compare-tools/analyze.sh` now adds a Suite line when the metadata contains `suite=`.
- **Provider probe fix.** `providers probe` now reads `agent.lan_allowlist` to authorize local and LAN probes.
- **Backlog.** Added Hermes-inspired plans for skills management, session memory transparency, diagnostics with `doctor` and guided initialization, and clear security profiles.
- **GTK4 UI skeleton.** Added an opt-in Rust and GTK4 UI scaffold for Linux in `src/forgepath/ui/gtk4/`, including a Cargo manifest, a README, and modules for the sidebar, chat, composer, runner, and projects.
- Added metadata-only Gitleaks auditing for staged changes and local Git history, and direct Poetry lock-file input for pip-audit.
- Added `forgepath audit --requirements PATH` for explicitly pinned Python dependencies, using pip-audit and PyPI advisories without installing or resolving the project. Text and JSON reports distinguish findings and incomplete scans.
- Security reports structured Bandit findings and reuses the tester candidate scan when available. Model triage is optional and must reference scanner finding IDs.
- Added `roles.tester.bandit_min_severity` to configure the J5 Bandit gate with a minimum severity of low, medium, or high (default).
- Added Bandit text summaries, a minimum-severity filter, and an opt-in J5 check that blocks new high-severity findings relative to the copied working tree. Incomplete scans block the candidate.
- Added local Python security scanning with optional Bandit (`forgepath[security]`). `forgepath audit --repo PATH [--json]` scans ordinary directories and reports findings, clean or empty scans, and scan errors separately.
- Added a dedicated Ruff I001 repair task to the diff/edit benchmark. Both modes use the recorded Ruff baseline to reject new findings and verify that the repair task preserves the existing tests. Revised the Optional import task to use the imported type.
- **J5 required tester checks:** orchestrated diff runs can require pytest, Ruff, mypy, Pyright, and ESLint via `roles.tester.required_checks`. Each check runs on a separate temporary copy of the proposed change. The reviewer receives per-check results, and any failed or incomplete check blocks the candidate even if the reviewer approves. Completed checks with failures send diagnostics to the coder for revision within the existing attempt budget, and each revised candidate is checked again. The Finnish usage guide illustrates the repair loop with a failing pytest check. The repository includes an explicit `pyproject.toml` configuration with all five checks and a local Ollama provider.
- **Adaptive model routing backlog.** Added model lifecycles, confidence and sample size, multi-armed bandit exploration and exploitation, quota-aware experiments, and profiles by task class and role. The plan tracks coding quality and availability separately so HTTP 429 responses and quota errors do not lower coding quality scores.
- **Cohere error normalization (partial):** added `COHERE` provider error config with host/name detection, `REQUEST_CANCELLED` (499) code mapping/classification, and message-based mappings for Cohere 400/402/429/499 cases (including 400 subtypes for JSON/schema/RAG/context/auth-connector/not-ready); added regression tests and Finnish provider/error-routing documentation (including rate-limits link and TOC entry).
- **Centralized redaction core (F2 partial):** added `core/redaction.py` with shared sensitive-key detection, `extra_body` value redaction (key names preserved), secret-text scrubbing, and recursive mapping redaction. Wired into `audit.py`, `observability.py` trace/LLM-I/O redaction, and defensive `config.masked_config_dict`; added `tests/test_redaction.py`.
- **Tool-pack additions (backlog 5.1):** added builtin `glob_files(pattern, path='.', max_results=200)` and `git_show(rev, max_chars=4000)` tools, registered them in the default tool registry, and added tests/docs coverage.
- **Tool schema provider exports (backlog 5.2, partial):** added `Tool.to_openai()`, `to_anthropic()`, `to_gemini()`, `to_provider()` and `ToolRegistry.specs(provider_format=...)` for internal/OpenAI/Anthropic/Gemini tool schema export; added registry export tests.
- **AST chunking/symbol navigation refinement (backlog 5.5, partial):** `chunk_by_ast` now emits a module-context chunk (imports/module doc) and includes `decorators`/`signature` metadata for declaration chunks; semantic indexing embeds `qualname/kind/signature` context; `format_symbol_summary` shows line ranges and decorators.
- **Python outline and optional navigation/type paths (backlog 5.5, partial):** added `python_outline` (AST + symtable imports/symbols/call hierarchy/scopes) and optional best-effort tools `python_goto_definition`/`python_find_references` (jedi), `python_pyright` (basedpyright/pyright CLI), and `python_cst_parse` (LibCST) with graceful `unavailable` status when dependencies are missing. Refined semantic chunk splitting and normalized tree-sitter chunk metadata.
- **Optional tool lazy loading and CLI/config controls (backlog 5.7):** `ToolRegistry` supports lazy tool factories (`register_lazy`) with on-demand materialization/cache and specs-only metadata for lazy tools. Optional `jedi`/`pyright`/`libcst` tools are registered lazily based on `tools.optional.*` config (`auto|enabled|disabled`) and CLI overrides (`--enable/--disable-typecheck|jedi|libcst`, `--enable/--disable-optional-tool NAME`). Subprocess execution uses Popen line streaming with `on_output`/thread-local callback, kills subprocess on `KeyboardInterrupt`, and CLI emits subprocess output as `status` events in `--json` mode or stderr lines otherwise. Engine/tool-loop/orchestrator support cooperative cancellation (`cancel_event`); CLI first Ctrl+C requests clean stop, second forces interrupt. Config resolution also supports `pyproject.toml` `[tool.forgepath]` as a local config source (config.toml takes priority).
- **MCP config skeleton (phase 1):** parse and validate `[mcp]` config (enabled/loading strategy/limits/discovery/selection/servers) in `AgentConfig`; defaults disabled, no runtime MCP behavior yet. [MCP plan](docs/suunnitelmat/mcp-integraatio.md)
- **MCP stdio client skeleton (phase 2 start):** added `core/mcp/` interfaces and a minimal newline-delimited JSON-RPC stdio client supporting `initialize`, `tools/list`, and read-only-gated `tools/call` (`readOnlyHint` required).
- **MCP tool registry wiring (phase 2):** register allowed read-only MCP stdio tools into `ToolRegistry` when `[mcp].enabled`, strategy is not `disabled`, server is enabled/stdio with explicit `allowed_tools`, and tool has `readOnlyHint=true`. MCP failures are isolated; calls go through normal registry validation/audit.
- **MCP lazy loading semantics (phase 2+):** `eager` discovers/filters at registry build; `lazy/manual/hybrid` register allowlisted stubs without connecting at build and verify `readOnlyHint` on first call. Added in-memory + project-scoped persistent discovery cache (`.forgepath/mcp_discovery_cache.json`, `discovery_cache_ttl`), `max_active_servers`/`max_active_tools`/`max_tool_schema_tokens` enforcement, `McpConnectionManager` with idle-timeout cleanup, basic `notifications/tools/list_changed` invalidation for managed connections, and `hybrid` autoload eager registration for `autoload=true` servers.
- **Memory Manager first slice:** added `[memory]` config (default disabled), `MemoryProvider` interface, `NullMemoryProvider`, local project-isolated `SqliteMemoryProvider`, and `MemoryManager` with search/read, tightly scoped write requiring explicit `allow_write`, project isolation, fail-open on provider errors (not on permission denials), and audit logging.
- **Memory context/tool-loop wiring and lifecycle:** added read-only `memory_search` tool registration and conservative memory evidence injection into tool-loop prompts, with cloud-context guarding per model target/role chain. Added memory delete lifecycle, backup-restore coverage, `allow_write` config gate, and safe config hooks/fallback for future GBrain/MCP memory adapters.
- **Security review policy docs:** documented Security role as SAST + LLM triage (not LLM-only scanner), added small-model capability caution/deterministic-only guidance, and reinforced untrusted-by-default handling for generated code/model outputs/inputs in BACKLOG and Finnish docs.
- **Agent safety/model ops docs:** added Ollama agent-context guidance (`OLLAMA_CONTEXT_LENGTH` >=64K for agent use), small-model tool-loop caveats, and "model output untrusted; isolated branch/worktree, deterministic checks before merge, human merges" policy to BACKLOG and Finnish docs.
- **Optional user-specific dotenv loading:** hardened `.env` support for `~/.config/forgepath/.env` (or configured `agent.dotenv_path`) with `agent.load_dotenv` opt-in control, safe-path validation (user-specific, outside git repos), permission warnings, no-secret logging/error behavior, and reload that overrides only dotenv-managed keys.
- **UI layer separation plan:** documented core/CLI vs. swappable UI layer principle, stable contract targets (`--json`, trace/audit, config, future local API/daemon), and added backlog items for UI contract and separate UI clients.
- **Provider `extra_body` and fallback observability:** added opt-in provider `extra_body` in `ProviderConfig`/`ProviderEndpoint`/config parsing/to_dict; `openai_compat` merges vendor params without overriding `model/messages/stream`. Trace/audit/LLM-IO redact `extra_body` values (key names only). Extended `trace report` escalation/fallback aggregation with `failure_class`/`outcome`/`escalated_to`, and recorded router model failure stats with classified `failure_class` in opt-in `state_db.model_stats`. Added regression tests for config roundtrip/forbidden keys, payload merge, router cooldown vs quarantine vs content-failure, and existing orchestrator clean-context escalation coverage.
- **F1 Python call-site scanner (AST, stdlib):** added `core/call_site_scanner.py` for safe AST-based call-site scanning (no code execution/import), literal arg extraction for configured positional/keyword params, attribute-chain suffix matching, and dynamic-arg reason codes (`f_string`, `variable`, `concatenation`, `attribute`, `function_call`, `missing_argument`, etc.). Includes deterministic file/error reporting, directory skips, merge/conflict helpers, `code_intel.scan_python_call_sites`, and read-only builtin tool `python_call_sites`.
- **Validation tool observations:** normalized `run_tests`, `run_linter`, `run_typecheck`, `run_tsc`, and `run_eslint` outputs as agent validation observations (`kind=validation_observation`, `status`, `summary`, `available`, `observation`) while preserving backward-compatible result fields. Added optional `typecheck`, `validation`, and `all` extras in `pyproject.toml` and updated installation docs.
- Added a shell launcher that exports the Python graph and opens it in the 3D viewer automatically, including during a benchmark run with `--view-graph`. [Graph viewer](docs/graph-export.md#vienti-ja-katselu)
- Recorded three local Ollama repeats per context path for the ATL-v1 rename task, with fixed acceptance tests and trace evidence. [ATL-v1 report](docs/compare-runs/atl-v1/README.md)
- Added `forgepath graph export` and a standalone 3D viewer for Forgepath's version 1 dependency graph. [Graph export and viewer](docs/graph-export.md)
- Forgepath exports its Python dependency graph as deterministic, versioned JSON without requiring Atlas. [Export format](docs/graph-export.md)
- The optional `--atlas` context selector is available for benchmark comparisons with the native Python graph. [Comparison guide](docs/fi/kaytto.md#vertaa-python-graafia-ja-atlasia)
- A benchmark launcher reserves the next numbered output directory and runs comparison and analysis with one command.
- **Model auto-sync Phase A (suggest-only):** `forgepath providers suggest` and `providers check --suggest` show data-driven replacement candidates using `/models` availability, local `state_db.model_stats`, and provider health/quarantine signals. Suggestions include confidence/evidence and never write config. Added `agent.auto_sync_models` config (`off|suggest|apply`, default `off`) for future opt-in behavior.
- **Model auto-sync Phase B (task-class stats):** `state_db` records optional per-task-class aggregates in `model_stats_task_class` (same aggregate shape as `model_stats`), keyed by `(provider, model, task_class)`. `FORGEPATH_TASK_CLASS` tags recordings; `compare-run.sh` classifies benchmark tasks. `providers suggest/check --task-class` and `providers stats --task-class` expose task-class evidence.
- **Model auto-sync Phase D (safe apply):** `providers suggest/check --apply` can apply a data-driven 1:1 model replacement only when `agent.auto_sync_models=apply`, the configured model is missing/quarantined, the selected candidate is high-confidence/best_evidence/family_match with sufficient sample and no close ambiguous alternative, and the candidate is present in `/models`. Writes create `.bak`, use a comment-preserving TOML line patch, validate with `tomllib`, and record `config_model_sync` audit events. `--json`/CI writes require `--force-apply`.
- **Model auto-sync Phase E (router signal):** when `agent.auto_sync_models` is `suggest`/`apply`, the router emits a `model_sync_suggestion` trace event on permanent model failures (`PROVIDER_PERMANENT_MODEL`) with best-effort local evidence; no config write and no chain reorder. `trace report` aggregates suggestion totals/by_provider/by_reason.
- Provider configs can override the bounded model-list response size for `providers check` and `providers sync` using `models_response_max_bytes`.
- The source distribution ships the `demo-compare` diff/edit benchmark target and the `agent-compare-tools` comparison script, report generator, and six-task list.
- Native Python import and call graph for context selection in diff and edit workflows. It reuses the repository map's parsed trees, prioritizes call sites and related tests, and logs the relationship behind each added file.
- Mistral AI support in the shared chat adapter, including text chunks, provider error subcodes, separate quota windows, and opt-in quota-aware routing. Trace reports distinguish provider capacity errors, quota errors, and HTTP 429 responses. Added an opt-in live check and offline routing tests. [Mistral setup](docs/fi/providerit/mistral.md)
- Finnish Mistral AI setup guide covering Studio API keys, usage limits, and error diagnostics, plus an implementation plan for Mistral-specific error handling and quota-aware routing. [Setup guide](docs/fi/providerit/mistral.md) · [Implementation plan](docs/suunnitelmat/mistral-provider.md)
- Finnish setup and configuration guides for Gemini, GroqCloud, OpenRouter, SambaCloud, Ollama, llama.cpp, LocalAI, vLLM, and SGLang. The guides include model lookup, a shared connection check, and configuration for other OpenAI-compatible endpoints. [Provider guides](docs/fi/providerit/README.md)
- Quota tracking captures available headers on successful and failed responses and normalizes request and token limits. The optional SQLite state database stores observed quota windows and imported limits for configured providers. `forgepath providers quotas` can inspect and import limits. Opt-in quota-aware routing can defer exhausted endpoints and wait before retrying.
- **Provider error diagnostics:** traces include the provider's original error code, `Retry-After` in seconds, and the actual HTTP response status when a JSON error supplies a different status. Added a [Finnish guide to error codes and routing](docs/fi/virhekoodit-ja-reititys.md) with a checklist for adding provider error mappings.
- `forgepath providers check` queries provider model listings, normalizes model IDs (`models/<id>` == `<id>`), reports missing configured models, and can mark them in `state_db`. `providers sync` previews model updates by default and `--apply` saves a `.bak` backup before writing them to `config.toml`.
- **Trace report quota summary:** `forgepath trace report` now includes per-provider `429/rate_limit` and `cooldown_events` in JSON and formatted output.
- **Compare run artifacts:** added `docs/compare-runs/1.10-1.13` with reports, audits, traces, and logs for diff vs edit regression tracking.
- **Compare run evidence:** added `docs/compare-runs/1.19` (diff 6/6 pytest_ok, edit 5/5; task 03 diff passed semantically but recovered after 3 apply_check errors, no fallback).
- **Compare run evidence:** added `docs/compare-runs/1.20` (diff 6/6 pytest_ok, edit 4/5; task 03 diff passed cleanly with 0 apply_check errors; edit 06 reviewer_rejected+check_fail).
- **Compare run evidence:** added `docs/compare-runs/1.21` (diff 5/6 pytest_ok, edit 5/5; task 03 diff passed recovered after 3 apply_check errors; diff 06 check_fail after provider escalations ended in provider exhaustion/cooldown with no fallback).
- **Compare run evidence:** added `docs/compare-runs/1.22` (diff 5/6 pytest_ok, edit 5/5; diff fallback 2.4 succeeded on 03/04/06; diff 06 simulated_ok but pytest_fail because fallback patch modified tests and referenced `format_message` without import).
- **Compare run evidence:** added `docs/compare-runs/1.23` (diff 4/6 pytest_ok, edit 4/5; diff 04/06 ended `providers_unavailable` with fallback prevented by `non_localized_paths`; edit 04 simulated_ok but pytest_fail rc=1).
- Documented prioritized diff anchoring, edit validation, and benchmark follow-ups from run 1.23.
- **Compare-run model success summary:** `docs/compare-runs/update_model_success.py` now generates data-driven local/cloud split tables and stacked SVG bar charts from `results.md` sections 6/7, accounting explicitly for semantic failures (`ok/fail/skip`) and showing best/weakest models per task/mode.
- **Compare run evidence:** added `docs/compare-runs/1.24` (diff 5/6 pytest_ok, edit 3/5; diff 06 fallback succeeded with anchor repairs validating ba67194; diff 03 ended error after reviewer-reject + generic coder exception bypassing fallback evaluation, fixed in ec633a1 after the run).
- **Compare run evidence:** added `docs/compare-runs/1.25` (diff 6/6 pytest_ok, edit 4/5; ba67194 markers present, no `coder_exception` trigger observed - variance run, not ec633a1 validation).
- **Compare run evidence:** added `docs/compare-runs/1.26` (diff 6/6 pytest_ok, edit 4/5; post-fix validation for ba67194+ec633a1 - diff 03 fallback triggered with `trigger=coder_exception` and succeeded, diff 06 fallback succeeded with anchor repairs).
- **AGENTS.md:** compare-run evidence workflow now explicitly requires committing trackable analysis artifacts after refreshing the model success summary.
- **Compare run evidence:** archived 1.29–1.32 with reports, metadata, recorded Ruff baselines for 1.31–1.32, and refreshed model-success charts. Run 1.32 recorded diff 6/7 and edit 4/6, with the four previously unrun check sets executing.

### Fixed
- **Diff fallback path extraction:** broadened `_extract_diff_paths` to recognize `diff --git`, `+++`/`---` headers with or without `a/`/`b/` prefixes, and quoted paths; added `diff_path_headers` audit/trace diagnostics. Fallback eligibility now distinguishes `unparsed_diff_paths`/`no_diff_paths` from `non_localized_paths`, fixing 1.23 cases where empty extraction prevented diff→edit fallback.
- **Diff apply-check retry diagnostics:** correction prompts now include the Git error and exact current file lines around the last failed hunk. Diagnostics distinguish an empty model response (`empty_model_response`) from a non-empty response where Git cannot find a valid patch (`invalid_diff` / `empty_patch`), and add regression coverage for the `app.py` apply-check retry case.
- **Edit correction separation:** `missing_edits` retries now return the required `edits` JSON structure, while coverage-missing retries explicitly ask to complete the missing change (definition plus required callers/usages/tests). Added acceptance coverage distinguishing raw-form rejection from a valid but incomplete proposal.
- **Diff fallback on generic coder exception:** when a diff-mode coder call raises a non-`ProvidersUnavailableError` exception but a localized `last_patch_failure` exists, orchestrate now evaluates the same bounded diff→edit fallback path (`trigger=coder_exception`) instead of aborting immediately. Prevents 1.24 diff 03-class control-flow loss where valid fallback context was present.
- **Phase B content-failure escalation (orchestrator):** repeated content/format failures are tracked per coder provider in diff mode (`invalid_diff`, `apply_check_failed`) and edit mode (`edit_json_parse`/validation/coverage failures). After `agent.max_diff_attempts_per_provider` failures (default 3), the orchestrator excludes that provider for remaining coder attempts, resets to clean base coder messages, and retries with the next coder-chain provider; no provider quarantine is applied for content failures. Audit events: `provider_escalation` with provider/reason/failure_count/excluded_providers. Router `complete/complete_messages` accept `exclude_providers`; validation_exhausted errors include `provider_used` for attribution. Trace events `provider_escalation`/`orchestrate_fallback` are emitted and aggregated by `trace report` (totals, by_reason, by_provider).
- **Shared failure classification (B remaining):** added `core/errors/classify.py` (`classify_provider_error`, provider/content failure-class constants). Router `_compute_cooldown` uses shared classification. Escalation/fallback audit+trace fields unified: `failure_class`, `fallback_reason`, `attempt`, `escalated_to`, `outcome` (backward-compatible `reason` retained).
- **Model quality stats (opt-in, local):** `state_db` adds `model_stats` aggregate table (calls/successes/errors/latency/failure_class_counts) per `(provider, model)`, recorded by router on success/failure; no prompts or content stored. New `forgepath providers stats` command shows local aggregates.
- **Universal LLM output guard:** `core/output_guard.py` provides model-agnostic checks (empty/truncated/refusal/invalid JSON/schema/empty result/too short) at the router choke point; `llm_output_guard` observability events record ok/error_type/failure_class/detail/role/provider/model/expected for every LLM response. `ChatResponse`/provider completion now carry `finish_reason`/`usage` when available.
- **J4 node pool (basic, opt-in):** `core/pool.py` (`Node`/`NodePool`, synchronous selection by priority/least-loaded/tags, capacity/active count, node-level health/cooldown/circuit-breaker with half-open probe), `[nodes.*]`/`[pool]` config parsing/writing, router integration (pool-first with fallback to role-specific/chain; trace `node`/`selection_path` including `node`/`node_fallback`), and `prefer_tags` propagation for pool selection when configured.
- **Security/execution safeguards (incremental):** centralized tool argument validation (`core/tools/validation.py`, `ToolRegistry.execute/validate`) with repo-path constraints and basic limits; prompt/tool-result data shielding (`retrieved_data`/data-not-instructions markers) to reduce prompt-injection risk.
- **Opt-in audit logging:** `core/audit.py` JSONL audit events for tool calls and git `branch`/`apply` actions with request IDs, `duration_ms`, `error_type`, and redacted argument summaries (no secrets, file contents, HTTP bodies, or full shell output). Configuration via `--audit-log`, `agent.audit_log`, or `FORGEPATH_AUDIT_LOG`; write locking and best-effort failure handling.
- **Audit for failed patch checks:** orchestrated diff flow records `apply_check` audit events (`patch_check_failed`) per failed `git apply --check` attempt with error, attempt/fix attempt, and affected diff paths.
- **Orchestrated edit mode (opt-in):** `--edit-mode` (`--orchestrate`) generates targeted JSON edits for existing files instead of unified diffs, with chained in-memory validation/simulated dry-run previews, clean-working-tree requirement for apply, `--confirm` on simulated diff before mutation, transactional apply + rollback, and `edit_check`/`edit_apply` audit events.
- **Edit-check audit diagnostics:** `edit_check` audit events include truncated `failed_old_string` and `near_match_found` to diagnose anchoring failures from compare logs.
- **Interactive apply confirmation:** `--confirm` prompts before `git apply` in interactive mode (rejected with `--json` or non-TTY; dry-run skips prompt). Approved applies record audit `success`; user rejections skip apply and record audit `apply` `outcome="skipped"`.
- **Observability deepening:** enriched trace summaries and trace aggregation/reporting (`forgepath trace report <trace.jsonl>`, `core/trace_report.py`) with latency/TTFT/token stats and selection/provider/node breakdowns; token usage aggregation across traces; best-effort TTFT measurement for current non-streaming calls (total-latency proxy, `ttft_kind=total_proxy`).
- **Prompt formatting regression tests:** `tests/test_prompts_format.py` validates all `.format()` prompt templates and placeholder sets to catch unescaped literal brace regressions (e.g. edit-mode prompt `KeyError`).
- **Exec runner abstraction + OCI runner (opt-in):** `ExecSpec`/`ExecRunner` with `LocalRunner` and `OciRunner` (`docker` default executable, `podman` supported). New `[tools.exec]` config: `runner`, `oci_executable`, `oci_image`, `oci_network`, `oci_read_only_root`, `oci_memory`, `oci_cpus`, `oci_pids_limit`, `oci_extra_args`. OCI mounts repo at `/work`, defaults to `--network none` and read-only rootfs, passes env allowlist via `-e`, and reports `runner` in tool/audit results.

### Changed
- Git ignores the repository-root `inference.toml` used for local inference checks.
- Review prompts check each task requirement against the resulting code, and retry prompts ask the coder to verify review feedback against the task and candidate diff. The opt-in orchestrator tester runs pytest on a temporary copy with the candidate applied.
- The Finnish usage guide shows how to enable the reviewer and tester together and run the `greet` dry-run example.
- The Finnish inference setup guide starts a dedicated test config with a single Ollama provider and explains how to add and troubleshoot other endpoints.
- Added an editable Mermaid diagram to the Finnish usage guide for patch preview, confirmation, application, and retries. [Diff workflow](docs/fi/kaytto.md#miten-diff-ajo-toimii)
- Clarified the Finnish documentation for run options, including when to preview, save, or approve a proposed patch and how the agent applies it. [CLI options](docs/fi/kaytto.md#cli-liput)
- Documented multi-model and multi-provider routing, the 1.17 trace evidence for HTTP 429 cooldown and failover, and the roadmap for adaptive model selection. The overview records existing opt-in quota-aware routing. [Routing architecture](docs/fi/arkkitehtuuri.md#monimalli--ja-monipalvelureititys)
- Planner runs require a valid plan response before coding in both engine and orchestrated flows. The new `agent.max_planner_retries` setting controls how many times the planner can repair invalid output, with a default of one retry.
- Increase the local Ollama request timeout to 300 seconds in the repository configuration and newly generated configurations.
- Repository maintenance instructions now require agents to update the relevant documentation and create a local commit after verification.
- The evaluation and MCP plans now specify frozen benchmark releases, opt-out measurement for normal runs, stalled-progress detection, and project-memory lifecycle and cloud failover rules.
- The backlog now includes a three-phase plan for run and attempt tracing, reproducible benchmarks using the existing fixed acceptance-test approach, and optional SQLite checkpoints for interrupted runs.
- The provider evaluation plan now describes opt-in analysis of multiple runs using deterministic metrics, filtered model input, and findings tied to source events.
- Repository agent instructions require updating the changelog and backlog with every implemented change and updating relevant documentation as needed.
- The Python repository map and symbol summaries can share a bounded AST cache within a run. Symbol metadata includes nested declarations, qualified names, decorators, and UTF-8 byte columns. The optional Tree-sitter indexer reuses parsers by grammar, avoids duplicate chunks for enclosing declarations, and keeps reported line ranges aligned with truncated text.
- The Finnish setup guide shows how to install all declared extras in one command and how to add individual Tree-sitter grammars. [Setup guide](docs/fi/aloitus.md#asennus)
- **Provider request attempts:** the OpenAI-compatible adapter defaults to one POST attempt per router call so fallback, tracing, and call budgets reflect provider attempts. Direct callers can still opt into adapter retries.
- **`run_shell` hardened (config gate + allowlist + env sanitization):** `run_shell` is registered only when `[tools.exec] enabled = true`. Default mode is `allowlist` (exact argv match, `shell=False`, env allowlist, timeout cap); `restricted-shell` is explicit opt-in. Env sanitization, policy/argv audit details, and docs/architecture/AGENTS updates included. Guardrails remain best-effort, not a security boundary; no sandbox isolation by default.
- **`run_shell` runner support:** `run_shell` can execute via configured runner (`local` default, `oci` opt-in). Local behavior preserved by default; OCI is opt-in hardening, not a complete security boundary.
- **Finnish documentation restructure:** user-facing Finnish docs reorganized under `docs/fi/` with topic-specific files and TOC; `docs/architecture.md` moved to `docs/fi/arkkitehtuuri.md` (old path kept as stub); root `README.md` reduced to a landing page linking to the FI docs.
- **Planning docs:** added `docs/suunnitelmat/provider-extra-body-ja-fallback.md` and BACKLOG entry for provider `extra_body`/vendor request options and content-failure fallback classification (grounded in `core/errors/*` and `openai_compat` review).
- **Provider failure visibility:** router emits clear `provider_down`/cooldown warnings and orchestrator surfaces them in status/error events with deduplicated provider-issue summaries; trace report/analyze.sh expose 429/rate_limit/cooldown/fallback metrics.
- **Edit coverage planning:** `_parse_coverage_plan` filters stopwords and accepts symbols present in task/plan extra context, allowing new symbols not yet in file content while reducing noisy coverage lists.
- **Documentation/backlog:** README, AGENTS, architecture, and backlog updated for pool/audit/confirm/security status, provider health/model sync, compare-run evidence, and current test baseline.

### Deprecated
- **Local JSON POST helper:** `safe_local_http_post()` continues to return a dictionary. Use `safe_local_http_post_response()` to retain response metadata.

### Fixed
- Ollama providers and pool nodes enter cooldown only when the local connection cannot be established. Quota routing still honors limits reported by the server.
- Orchestrated diff runs can try edit mode when the remaining providers are blocked by cooldown or rate limits after content escalation, using the existing path guardrails. Coder routing failures of this kind are reported as `providers_unavailable` in the audit log and benchmark summary.
- Benchmark runs use fresh temporary Git copies and accept the bundled demo directly. The report uses the saved demo baseline, and existing output directories with data are preserved.
- A missing or invalid inference test config fails the live check with the configured path while the simulated checks still run.
- The opt-in inference compatibility suite tests each provider with an allowed local or LAN URL, including multiple instances of the same server under custom names.
- Rank Python graph neighbors by how closely the referenced symbol matches the task, ahead of call-site line order.
- The LSP protocol test uses a standalone stub server and runs without a project import path inherited by the subprocess.
- The LSP client enforces stdio deadlines, reaps timed-out servers, and reopens documents after restart. Workspace edits use UTF-16 positions, preserve existing line endings, validate all changes before writing, and roll back attempted writes on failure.
- `git_blame` forwards line ranges correctly. Rollback preserves symlinks and file modes, and edit-mode diffs include missing-final-newline markers. File context stays within its character budget. Repository maps and vector indexes skip symlinks that resolve outside the repository.
- Provider sync preserves unrelated configuration values, and failed serialization leaves the current configuration intact. Concurrent writers retain every model-statistics update in SQLite.
- JSON decoding limits produce validation errors and required keys are checked against JSON objects. Trace summaries retain numerical token counts. Trace reports skip invalid metric values and count cooldown and quota skips separately. Timed-out commands retain their captured output.
- **Provider error normalization:** HTTP `402` maps to `QUOTA_EXCEEDED`. Recognized provider codes distinguish billing, daily limits, concurrency limits, and client restrictions. HTTP `422` availability errors and HTTP `529` overloads are treated as temporary failures.
- **HTTP error handling:** JSON error details and `Retry-After` reach the router through both the public and local HTTP paths, including JSON errors carried in HTTP `200`, `201`, and `202` responses. TLS errors and incomplete response reads retain distinct error codes.
- **Orchestrated apply robustness:** `git_ops.apply_patch` supports `check_only` (`git apply --check`), and the orchestrator now verifies generated diffs and retries coder fixes with `RETRY_APPLY_FAILED` context before confirmation/apply (separate apply-fix budget), so `--confirm` is requested only for check-passing diffs.
- **Edit-mode prompt formatting:** escaped literal braces in edit prompt templates (`USER_CODER_EDIT`, `RETRY_EDIT_INVALID`) to prevent `str.format()` `KeyError` crashes during edit orchestration.
- **Edit JSON retry prompt:** `RETRY_EDIT_INVALID` now explicitly requires a single JSON object with top-level `edits` array and rejects plan/markdown/bare-array responses, targeting `missing_edits` failures.
- **Edit anchoring diagnostics:** improved `old_string_not_found` near-match hint to align non-empty lines, normalize quote style diagnostically, and show exact file lines; `RETRY_EDIT_FAILED` now explicitly instructs copy-paste from file/near-match; `edit_json_parse` audit includes truncated `raw_preview`.
- **Output guard validation_exhausted compatibility:** router now marks `validation_exhausted` for guard-based rejections too, so orchestrator edit-JSON retry flow still triggers.
- **Diff→edit fallback (2.4, opt-in behavior in diff orchestrator):** when diff `git apply --check` exhausts attempts with `patch_check_failed`/`empty_patch`/`apply_context_mismatch` on existing-file localized changes, orchestrator falls back once to edit mode, rebuilds edit coder context, runs coverage planning, audits `orchestrate_fallback`, and records `fallback_used/fallback_reason/fallback_succeeded` in the final orchestrate event. Guards: no fallback for `/dev/null`/new-file/deletion diffs or >4 non-localized paths; last outer attempt is allowed with guardrails and grants one extra edit-mode pass (`effective_max_attempts+1`, `max_fallback_attempts=1`). Fallback-prevention reasons are recorded as `orchestrate_fallback` outcome `prevented` with `fallback_prevented_reason`. Compare runs 1.10-1.13: fallback triggered on 01/06 when applicable and succeeded in those cases; edit remained 5/5 pytest_ok in 1.10-1.13.
- **Orchestrator terminal status:** `_finish` no longer masks real execution/apply errors as `reviewer_rejected` when a prior reviewer rejection occurred; `reviewer_rejected` is set only when the run ends with outcome `rejected`.
- **Diff/reviewer retry prompts:** `RETRY_REVIEW_FEEDBACK` now includes original task scope and authoritative current file context; diff-mode and edit-mode reviewer-retry messages in orchestrator/engine/roles preserve task scope and require changes against current files. `RETRY_APPLY_FAILED` emphasizes authoritative current file context and scope preservation.
- **Edit retry prompt:** near-match diagnostic now emits `RECOMMENDED_OLD_STRING` and `RETRY_EDIT_FAILED` instructs the model to copy it verbatim when present.
- **Edit anchor auto-repair:** when `old_string_not_found` has a 100% normalized (non-empty line + quote) near-match and the exact file slice is unique, orchestrator auto-repairs the anchor and audits `edit_anchor_repair`.
- **Edit prepend anchor:** empty `old_string` is accepted as a prepend-at-file-start edit anchor (schema + simulation/validation), fixing top-of-file insertion failures.
- **Provider and node cooldowns:** missing models and models requiring a paid plan trigger a 24-hour model quarantine. Request and access failures can fall back immediately. Quota, daily-limit, and permanent model failures no longer increase exponential backoff. The router and node pool use the same rate-limit base range of 30–300 seconds. Unknown errors leave the node circuit breaker alone, and an ignored half-open probe releases its reservation.
- **Providers check UA/normalization:** added descriptive User-Agent for `/models` checks (Cloudflare 1010) and normalized `models/<id>` vs `<id>` to avoid false missing-model reports.
- **Compare analyze semantic check:** `agent-compare-tools/analyze.sh` now applies semantic diffs with `--recount --whitespace=nowarn` and normalizes difflib-style patches missing `diff --git` headers; fixed false 04/05 apply_check_fail reports.
- **Repo path containment:** `context.read_files_for_context`/`select_files_for_task` now use `Path.is_relative_to` instead of string prefix checks, closing sibling-directory escape (`/repo-sibling/...`). Added regression tests for sibling/`..`/symlink escapes in context and builtin read/write/edit/list_dir tools; hardened grep fallback and semantic search scanning to skip symlink-resolved paths outside repo root.
- **Scoped agent rollback:** added `GitRepo.snapshot_paths`/`rollback_paths` for agent-scoped recovery. Orchestrator edit/diff apply failures now restore only agent-touched paths (and remove agent-created untracked files) instead of `git checkout -- .`, preserving unrelated dirty tracked user changes. Edit-mode snapshots are captured at validation time to restore the validated baseline.

## [0.1.0] - 2026-11-15

Initial release of `forgepath`, a local Git coding agent using OpenAI-compatible chat completion endpoints (e.g. Ollama and cloud providers).

### Added
- **Core workflow:** planner → context selection → coder (unified diff) → optional reviewer → `git apply`, with retry handling for invalid diffs, apply failures, and reviewer-requested changes.
- **Installable package & CLI:** `src/` layout, `pyproject.toml`, `forgepath` entry point, and `python -m forgepath.cli.main` support.
- **Configuration system (`config.toml`):** providers, role chains (`planner`, `coder`, optional `reviewer`), cooldowns, validation, and `--config` support.
  - **Config resolution (replace priority):** explicit `--config` → `./config.toml` → `<repo>/config.toml` → global XDG `~/.config/forgepath/config.toml`.
  - **Config management commands:** `config path`, `config show` (effective config with secrets masked / env refs shown), `config validate`, `config init` (`--global|--repo|--path`, `--force`).
  - **Config model helpers:** `to_dict()`/`from_dict()` and TOML writing support (`tomli-w`, with fallback for simple templates).
- **Safe Git workflow:** repository checks, working tree/branch status reporting, automatic `agent/<timestamp>-...` branch creation by default, `--dry-run`, `--no-branch`, and diff save support (`--save-diff`).
- **Context & file selection:** Python-focused repo mapping (AST), lightweight summaries for other files, ignore/size safeguards, path safety checks, and planner/keyword/grep-assisted file selection with context limits.
- **Provider & routing layer:** OpenAI-compatible provider abstraction, role-based fallback chains, cooldown handling, and transient error retry behavior.
- **Reliability & security hardening:**
  - Safe HTTP utilities for internal/local vs external/public calls (`core/utils/`).
  - Normalized error parsing/integration (`core/errors/`) with provider-aware handling in the router.
  - Initial J4 resiliency/observability: improved circuit-breaker/cooldown behavior in router (exponential cooldown + max/jitter, half-open retry after expiry, error-type-aware handling), lightweight JSONL request tracing (`core/observability.py`, engine/router integration, `FORGEPATH_TRACE_FILE`), basic trace redaction, optional usage capture in traces, and configurable per-run LLM call budget / cooldown limits in agent config.
- **Agent/automation support:** `AGENTS.md`, `--json` JSON Lines event output, verbose logging, and documented CLI exit codes (`0/2/3/4/130`).
- **Prompt management:** centralized LLM prompts and retry instructions in `core/prompts.py` (English prompts) used by the engine.
- **Documentation:** `README.md`, `docs/architecture.md`, and `BACKLOG.md` (project roadmap/status).
- **Testing & quality tooling:** unit/integration tests (`pytest`, `PYTHONPATH=src`), `ruff` configuration, and CI workflow (`.github/workflows/ci.yml`).
- **Tooling/loop and external info tools (J2/J3, opt-in):** experimental tool-loop path (`--tool-loop`, `agent.tool_loop`), builtin tool framework/registry, validation tools, and controlled package/docs/web lookup tools.
- **Information retrieval (section 1.1 continued):** local vector semantic index/search (SQLite + hashing embeddings, offline), `semantic_index_build` tool, optional tree-sitter chunking integration, and optional LSP workspace-symbol tool hook (`FORGEPATH_LSP_COMMAND`).
- **Architecture/routing and context handling (section 2, continued):** explicit tool routing metadata in specs, standardized tool-result summarization with source-aware reliability/confidence/stale_risk metadata and automatic staleness/conflict handling, token-estimate-based context/result budgeting with relevance-prioritized persistent scratchpad memory in long tool-loop sessions, deeper optional LSP tools (definition/references/hover/diagnostics/code actions/rename + repo-scoped workspace-edit apply path), and additional best-effort checks (`run_typecheck`, `run_tsc`, `run_eslint`).
- **J5 orchestration (in progress):** `core/roles.py` and `core/orchestrator.py` add role-based context and a linear planner→coder→tester→reviewer diff orchestration skeleton with CLI `--orchestrate` (opt-in), including compact `TestResults` shared to reviewer. Added backward-compatible role-specific configuration (`roles.<name>`: `chain` plus `enabled`, `retry_on_changes`, optional `model`/`provider`/`prefer_tags`/`temperature`) and runtime application in router/orchestrator/engine (role-specific provider/model/temperature first, chain fallback on failure/cooldown with circuit-breaker/budget respected; trace `selection_path`/fallback events). Tester automation (initial): when enabled, orchestrated runs execute validation via `run_tests` (pytest, builtin exec path with timeout/safety handling), report compact observations to reviewer, and fail without reviewer on test failures (no auto-retry); timeouts/blocking/no-tests/unavailable runner handled as non-crashing observations. `prefer_tags` remains passive metadata for future pool selection.

### Notes
- Runtime dependencies include `platformdirs` and `tomli-w`; development extras include `pytest` and `ruff`.
- This is an early `0.x` release; CLI/config behavior may evolve, but current compatibility and exit/event semantics are documented.
