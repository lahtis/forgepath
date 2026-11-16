# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) while in early development (`0.x`).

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
