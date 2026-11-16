# AGENTS.md

Guidance for AI agents (and automation) working with this repository.

## Project overview

- **Name:** `coding-agent` (local Git coding agent)
- **Language:** Python 3.11+, standard library runtime dependencies
- **Layout:** `src/coding_agent/` (CLI, core engine, router/providers, context, git ops, safe HTTP utils, error normalization), `tests/`
- **Key docs:** `README.md`, `docs/architecture.md`, `BACKLOG.md` (in Finnish; roadmap/status)

## Setup and checks

```bash
# Install (editable)
pip install -e .

# Run tests
PYTHONPATH=src python3 -m pytest -q
```

Always run tests before/after meaningful changes when possible.

## Configuration

- Config is read from `config.toml` with replace-priority resolution: explicit `--config` → `./config.toml` → `<repo>/config.toml` → global XDG `~/.config/coding-agent/config.toml` (if present).
- Do **not** hardcode API keys. Use environment variables referenced by `api_key_env` in provider configs.
- Roles typically include `planner`, `coder`, and optional `reviewer` with provider fallback chains.

## Running the agent

The tool operates on a **Git repository** and may modify the working tree unless `--dry-run` is used.

```bash
# Recommended first run: propose changes without applying
coding-agent "Describe the task" --repo /path/to/repo --dry-run

# Apply changes (creates/switches to an agent branch by default)
coding-agent "Describe the task" --repo /path/to/repo

# Useful flags
#   --no-branch     apply in current branch (no automatic agent branch)
#   --save-diff f   save latest proposed/applied diff to a file
#   --verbose       more detailed logging (stderr)
#   --json          emit events as JSON Lines to stdout (machine-readable)
#   --tool-loop     experimental tool-calling loop (opt-in, J2 path)
# Prompt can also be provided via stdin when piped.

# Config management
coding-agent config path|show|validate [--repo PATH] [--config FILE]
coding-agent config init [--global | --repo PATH | --path FILE] [--force]
```

### Event stream (`--json`)

When `--json` is set, stdout contains one JSON object per event (JSONL), e.g.:

```json
{"type":"status|plan|patch|success|error","message":"...","data":"..."}
```

- `patch` events include diff text in `data` (when available).
- On `error`, the process exits with a non-zero code (see below).

## Exit codes

- `0` success
- `2` configuration error
- `3` repository/Git error
- `4` agent/runtime error
- `130` interrupted by user

## Safety and workflow guidelines

- Prefer `--dry-run` to inspect the proposed diff before applying.
- Review generated diffs (`git diff`) before committing; the agent does **not** auto-commit.
- By default the agent creates/switches to an `agent/<timestamp>-...` branch before applying changes (unless `--dry-run` or `--no-branch`).
- Avoid destructive Git operations unless explicitly requested.

## Codebase notes

- **LLM prompts:** keep in **English** for best model performance.
- **CLI/UI messages:** English.
- **Backlog/status docs:** may remain in Finnish (project convention).
- HTTP calls use safe utilities in `core/utils/` (separate internal/local vs external/public handling), errors are normalized via `core/errors/`, and basic request/provider tracing is available via `core/observability.py` (`CODING_AGENT_TRACE_FILE`, default stderr).
- Prefer local repository evidence/tools first, then git history, versioned docs/package registries, and web search only as a last resort for external error/issue lookups.
- Semantic search supports local vector index (SQLite + hashing embeddings) with lexical fallback; tree-sitter/LSP integrations are optional (`CODING_AGENT_LSP_COMMAND`, LSP tools: symbols/definition/references/hover/diagnostics/code actions/rename and repo-scoped workspace-edit apply).
- Best-effort local static analysis/validation tools include `python_validate`, `run_tests`, `run_linter`, `run_typecheck`, `run_tsc`, and `run_eslint` (environment-dependent observations).
- Tool specs include routing metadata (`priority_group`, `source_type`, `use_when`); tool-loop uses token-estimate context/result budgeting, summarizes results with reliability/confidence/stale_risk metadata, tracks staleness/conflicts, and maintains relevance-prioritized persistent scratchpad memory in long sessions.
- J5: `core/roles.py` + `core/orchestrator.py` provide role-based context/linear diff orchestration skeleton (`--orchestrate`) with role-scoped visibility and compact `TestResults`. Role-specific config is supported backward-compatibly and applied at runtime via router `RoleHint` selection (role-specific attempt first, fallback to chain with circuit-breaker/cooldown respected; trace includes `selection_path`/fallback events). When `roles.tester.enabled` is set, orchestrated runs execute automated validation (`run_tests`/pytest via builtin exec path), store compact results in shared context, and expose them to reviewer; without reviewer, failed tests are reported as errors (no auto-retry). `prefer_tags` remains metadata for future pool selection.
- Tests: `PYTHONPATH=src python3 -m pytest -q` (currently 117 passed, 1 skipped).
