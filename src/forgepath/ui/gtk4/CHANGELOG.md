# Changelog

All notable changes to the Forgepath GTK4 UI are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html) while in early development (`0.x`).

## [Unreleased]
- Add a live GTK4 regression test for Gemini plan execution, generated run configuration, and the applied diff in Run History.
- Preserve the Gemini OpenAI-compatible base URL in GTK4 planning chat and load dotted API keys from the environment or Forgepath’s .env file.
- Use the shared API key lookup for GTK4 catalog requests and preserve dots in credential values.
- Verify GTK4 capability tags against Models.dev, OpenRouter, Gemini, and Hugging Face. Import specialized model tags, use Forgepath’s configured Gemini key, and index the SQLite tag-inheritance join.
- Apply the cloud model refresh dialog’s free, paid-only, and unknown price selections to catalog metadata and price updates while preserving cached data for unselected models.
- Document the cloud refresh controls, cross-role backups, runtime TOML settings, and local catalog cache paths.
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
- Show automatically imported price tiers as checked, read-only tags in the tag editor.
- Display automatic free-tier and paid tags alongside user tags on model rows.
- Store automatic free-tier and paid tags from imported pricing data and make them searchable.
- Filter marked cloud models by the selected project’s providers.
- Drop the legacy atk-bridge module from the GTK4 process environment before initialization.
- Reload active project providers when reopening cached cloud model help.
- Add Firejail and gVisor runsc choices to shell sandbox settings.
- Translate automatic cost tag labels into Finnish and English.
- Filter cloud model selection by separate input and output cost tags.
- Show matching colored input and output cost tags on cloud model selection rows.
- Open project API budgets in a dedicated window from cloud model help, with token allocations, JSON export, and budget skip reasons in run history.
- Complete API price tracking with source and check times in the comparison, OpenRouter free limits, partial token prices, and a fix for Groq’s exported free-plan table.
- Pause plan runs between tasks with `/pause` and resume from the first open task with `/run`.
- Add colored lowest, typical, and highest cost tags for current input and output prices in comparison.
- Keep all provider pricing rows on one line and scroll wide tables horizontally.
- Keep input and output pricing conditions side by side on one unwrapped line.
- Search pricing comparisons by provider, model name, or model ID and sort paid models from the input-price header.
- Show a dash for unknown rate limits in the pricing tables.
- Keep comparison columns readable with horizontal scrolling.
- Keep model names and identifiers on one line in separate comparison columns.
- Show the price history button only when a model has a recorded price change.
- Move each model’s price history action beside the provider name in comparison.
- Sort paid models by input or output price and fix the price parser build error.
- Sort the comparison table by the cheapest routes across all providers.
- Open per-model price history in a separate closable window.
- Show price comparisons in one table with the provider in the first column.
- Separate current token prices from scheduled prices, effective dates, and pricing conditions.
- Normalize Google price dates even when the source ends them with Markdown punctuation.
- Fix the escaped backslash literal in GTK4 price formatting.
- Color price decreases green and price increases red in the comparison and history views.
- Store token-price changes and show direction and percentages in separate comparison and history columns.
- Show a selected model’s old and new prices with observation dates and shorten Google price conditions.
- Compare free and paid routes side by side and keep paid price changes in SQLite.
- Show a model name, model ID, and rate-limit column for free API routes.
- Show a dedicated model ID column next to the model name and token prices in pricing.
- Clean up provider token-price rows and preserve Google prompt-length conditions.
- Show cached free and paid routes on model rows and split shared Google pricing sections by model ID.
- Add provider-grouped paid API token prices with shared background refresh and SQLite caching.
- Add cached free API routes and background price-source refresh to the GTK4 pricing view.
- Switch between model selection and an empty price-tracking view from the cloud help sidebar.
- Edit model roles in the tag picker and display the selected roles as compact tags on the model row.
- Ask Gemini to assess an individual cloud model against every available tag and role.
- Use Forgepath’s translated role names in cloud model checkboxes and tag search.
- Persist cloud model checkbox selections alongside role and tag changes.
- Allow maximizing the main cloud model help window using its title-bar controls.
- Filter cloud model help to models with tags or role marks.
- Add security review and audit tags with English identifiers and localized labels.
- Fix a GTK4 build error in cloud model role tag editing.
- Store cloud service providers, models, tags, and their relationships in separate SQLite tables.
- Keep cloud model records in SQLite and find them later by saved tags and roles.
- Save cloud model tags from the main help window to a dedicated SQLite database and add speed, price, and quality tags.
- Filter cloud model help to the active providers of a selected project.
- Open cloud model selection help from the main menu and store tags in shared application settings.
- Leave the cloud model help sidebar empty and keep provider search and pagination in the main view.
- Widen the cloud provider sidebar and make its divider draggable.
- Keep cloud model help cached when closed and add a collapsible provider sidebar.
- Enlarge cloud model selection help and cache provider pages after their first visit.
- Add per-model role checkboxes and architecture and security tags to cloud model selection help.
- Place cloud provider pagination below the model list.
- Add translated, project-specific tags and wrapping labels to cloud model selection help.
- Filter visible cloud model rows by model ID while keeping provider pagination.
- Ask Gemini about models from one cloud provider at a time in the model selection help window.
- Put local engine search inside the engine dropdown in Project settings.
- Label the manual model limit as an input budget and pass the combined context size to Ollama.
- Save model context window overrides in the project settings and include them in the Python run configuration.
- Save model and role response overrides in the project settings and include them in the Python run configuration.
- Display zero in Model limits whenever the response reserve checkbox is unchecked.
- Bind each Model limits response field to its own provider, model, and role key.
- Use the same Manual checkbox for role-specific response reserves and context windows in Model limits.
- Keep role-specific response reserves visible inside each model’s frame in Model limits.
- Use the existing compact context row layout for response token inputs in the model limits window.
- Edit response reserves by role in Model limits and show effective budgets and their sources in run history.
- Preserve model context window edits across filters and pages, and restore saved models in the model limits window.
- Use the configured external egui editor as the file-opening action in provider error handling.
- Show file-backed error templates from the project, Forgepath checkout, and shared configuration in the error handling selector.
- Open a cloud or local provider’s TOML error policy directly in the configured egui editor.
- Add an optional egui editor executable path with a file picker to Program settings.
- Run virtual-time routing scenarios from the shared simulation archive controls.
- Add Blueprint controls to record, replay, and compare runs in the shared simulation archive.
- Import provider package rules into Blueprint and export an edited package with its regression cases.
- Open provider packages from the router editor and show package contents, validation, test results, and parser profiles.
- Add a Prompt Guard model download window with CPU and RAM based recommendations, and improve narrow project settings layouts.
- Document live verification that changes on all three project settings tabs persist after saving and reopening.
- Align labels and controls and space out settings rows on all project settings tabs.
- Align application settings labels and controls on the same row, add spacing between rows, and fix the unused import warning in builds without GUI support.
- Add a project setting for warning about or filtering flagged web search results in Prompt Guard.
- Record live GTK4 verification that saved Prompt Guard settings affect Ollama runs.
- Add per-project Prompt Guard controls to enable warnings, disable the check, or inherit the Python configuration.
- Add the built-in Cloudflare Workers AI error template to the template picker.
- Persist Error Blueprint simulation results and allow reopening results and reusing inputs.
- Refresh live node RPM availability from SQLite while preserving the original attempt snapshot.
- Document follow-up work for AI settings, node pool management, and run history.
- Start AI basics provider selection blank and show node RPM availability in run history.
- Record pool node tags and configured RPM limits on model attempts and show them in GTK4 run history.
- Show node locality and RPM tags and verify Planner fallback through the Python router in the GTK4 history test.
- Select automatic or manual token settings and choose primary or fallback for project pool nodes.
- Assign project pool nodes to roles and detach them through GTK4 Models and services.
- Create nodes from the Node pool form and attach saved nodes to the active project.
- Edit existing node endpoints, models, and limits with a GTK4 form.
- Edit the Python runtime’s nodes and pool tables from GTK4 and save them back to the resolved configuration file.
- Record estimated input tokens and trimmed context sections for each model attempt.
- Record each Planner and Coder attempt’s effective context window and response reserve for run history.
- Select local and cloud models for context overrides and restore automatic token limits in AI basics.
- Configure Planner and Coder response reserves and model context windows from GTK4 AI basics.
- Add configurable Planner and Coder repository map limits to the AI basics settings.
- Verify named plan startup and bare /run resumption in GTK4 CI using Xvfb and a local runner fixture.
- Let /run resume the latest plan run or start the only saved plan.
- Add /continue to resume the active project’s latest plan run from its first open task.
- Add a per-connection model field for local connections in project settings, including profile-backed Ollama connections, so two local servers (for example two Ollama hosts) can use different models. The local fallback setup form accepts the optional model too; an empty value keeps the engine template or profile default.
- Add an Enabled view with role groups and fallback service selection.
- Save project routing graphs and use their linked providers during implementation runs.
- Apply normal project services to Coder, Reviewer, and Tester implementation roles.
- Use English for hard-coded validation, graph, and memory help messages.
- Allow a custom SQLite path for project runs.
- Allow projects to select the default SQLite routing state database or disable it.
- Handle /save plan locally using the same action as the save button.
- Read model IDs from public catalog arrays, including OVHcloud models_v2.
- Cover cooldown expiry and reactivation in the offline retry window test.
- Run the offline history retry test automatically in CI.
- Cover plan retries with an offline GTK4 window test.
- Add a retry button for plans stopped by a shared quota cooldown.
- Show model retry availability after shared cooldown expiry.
- Read live shared cooldown extensions from the state database.
- Display the cooldown remaining at skip, recorded end time, and live countdown.
- Show weighted quota skips and uncertain usage in run history.

- Display the full recorded model attempt history for each task.

- Open a plan task diff and test result from the run history window.

- Save per-task patch and pytest evidence in local plan run history.

- Default implementation plans to a short checklist with one actionable task per line.

- Verify plan test tasks with pytest and stop if tests fail or none are collected.

- Save numbered steps from the Markdown Task Checklist section as checkboxes.

- Show plan task progress in chat, including tasks completed before resuming.

- Mark each successful plan task complete before starting the next task.

- Accept a saved plan filename in /run and pass its open tasks to the runner in order.

- Accept a space after the chat command slash and keep numbered discussion points out of saved plan checklists.
- Show a saved project plan in chat with /show.

- Save a planning response and task checklist as a new Markdown file in the project.
- Require an explicit task for GTK4 runs instead of sending a generic instruction to implement the latest plan.

- Copy the entire visible chat transcript, including runner errors, with one button.

- Resolve the Forgepath CLI from GTK4 settings, PATH, or the development checkout's virtual environment.

- Add a dedicated window to edit or restore the planning chat prompt.

- Give the planning chat a software architecture prompt grounded in the active project.

- Apply project Planner primary and fallback choices to GTK4 execution through a temporary CLI configuration.

- Use the main window provider and model picker for planning chat independently of project Planner preferences.

- Let projects select a planning chat fallback provider.

- Place the selected-only filter on its own row below project provider search.

- Add a selected-only filter to project provider search.

- Remove legacy project role model override fields in favor of provider role selection.

- Align the project settings header and save row with the form margins.

- Persist numbered local provider connections only when enabled for the project.

- Add numbered project instances of any local catalog engine with independent addresses, modes, and roles.

- Save additional Ollama connections as separate profiles and offer each address in project provider settings.

- Connect project provider modes to planning chat selection and the routing graph palette, with per-provider roles.

- Limit the cloud provider picker to checked catalog entries and the manual custom option.
- Populate the local engine picker from the local catalog without duplicate engines.

- Remove an unused filesystem import from non-test GTK4 builds.

- Load local engine definitions from the catalog’s local subdirectory.

- Show only checked provider definitions in project model and provider settings.
- Shorten the Finnish project provider mode labels.

- Separate local and cloud providers with a category switch above project provider search.

- Combine project cloud provider modes and role model overrides in one settings tab.

- Give project role model overrides their own settings tab with a shared Save action.

- Ignore .env files in all project structure profiles while leaving .env.example eligible for version control.

- Include `docs/` in every project structure profile.

- Include `docs/` and `src/core/` in the Rust GTK4 structure profile.

- Hide generated Forgepath comments from project ignore tags while preserving them in the file.

- Preserve project names, including spaces and capitalization, in new project settings filenames.

- Store project settings under the shared projects directory using the project name.

- Let users select and create a structure profile from the new project window.

- Store the GTK4 recent project index in the Forgepath user projects directory.

- Create additional project folders from pasted relative paths and retain their tags in project settings.

- Preview existing and missing structure profile folders as wrapping tags.

- Group project structure and ignore rule editing under one collapsible section.
- Ignore nested Cargo target directories in Rust and monorepo structure defaults.

- Give the project ignore editor a framed layout and compact, unified rule tags.

- Save new project ignore rules immediately when adding lines or profile defaults.

- Apply ignore defaults when creating project folders and include .github in the modular Python layout.

- Create missing profile folders directly from project settings.

- Configure the structure profile per project and apply it to structure commands and ignore defaults.

- Let project ignore editors add missing defaults from a selected scaffold profile.

- Make the project ignore editor collapsible.

- Show editable project ignore lines as wrapping tags.

- Support pasting multiple .gitignore lines in project settings and protect against overwriting external edits.

- Document the planned integration of project cloud provider modes with direct use and routing graphs.

- Add a dedicated project window for selecting a provider usage mode from the catalog and personal services.

- Add trial, pay-as-you-go, and combined free and pay-as-you-go filters to project provider selection.

- Add a searchable catalog provider selector with free and paid filters and show only applicable project URL fields.

- Resolve provider model-list URL placeholders from per-project provider settings.

- Try public model discovery before requiring the provider API key.

- Read model discovery credentials from the Forgepath user .env file when absent from the process environment.

- Fetch authenticated model lists with the catalog’s Bearer, X-API-Key, or api_key setting and restrict credentials to matching HTTPS origins.

- Support authenticated model discovery at the official Anthropic endpoint and explain non-model JSON responses.

- Use standard catalog window controls and restore the saved size and maximized state.

- Add a maximize and restore button to the cloud provider editor window.

- Write the selected error template in a final TOML section and migrate existing top-level references on save.

- Persist the selected error template in provider TOML and preselect it when preparing a test configuration.

- Expose the provider model switching setting in the catalog and personal service editor.

- Fetch public OpenAI-compatible model lists from the catalog editor and merge the model IDs into the existing list.

- Add a provider authentication method selector while preserving existing custom authentication settings.

- Place the provider country and region selectors directly below the name.

- Use searchable provider country and region selectors and keep the loaded value first.

- Use the short Save label in both provider views.

- Save provider edits to the selected catalog or personal directory and offer a separate export to personal services without replacing an existing copy.

- Protect saved personal provider profiles against overwrites from unopened or stale forms.

- Open the saved personal version of a catalog entry when its provider ID matches.

- Expose existing provider country and region metadata in the catalog editor with localized field labels.

- Add catalog fields for alternate API URLs, authentication notes, tier regions, concurrent requests, and daily Neuron quotas.

- Support pay-as-you-go and combined free and pay-as-you-go provider classifications.

- Shorten the cloud provider editor source labels, retain the menu name and add Trial (`trial`) to the default tier selector.

- Added planning note for optional notes-recall cues and scaffold profiles (`docs/fi/suunnitelmat/notes-recall-ja-profiilit.md`).
- Added `notes_recall`/`scaffold` settings schema and a planning-chat notes-recall panel MVP (local read-only hints).
- Added `/rakenne` (`/scaffold`) command MVP for scaffold profile preview and create-missing-folders.
- Added scaffold profile selector to Program Settings GUI and added Finnish docs page for settings/profiles (`docs/fi/asetukset-ja-profiilit.md`).
- Extended `/rakenne` scaffold preview/create to include `.gitignore` creation or missing-line append for Python/Rust profiles.
- Added a default-on "Create .gitignore" option to the New Project window (uses selected scaffold profile).
- Added a project-settings `.gitignore` editor (add/remove lines, save, reset to scaffold profile defaults).
- Added deterministic scaffold template generation for missing `AGENTS.md` and `docs/CONTEXT.md` in `/rakenne` and New Project flow (no overwrite).
- Made `/show plan` list saved plans from `docs/plans/` and accept `plan <name>` form.
- Added `docs/fi/README.md` as the Finnish docs table of contents and clarified GTK4 AGENTS docs guidance.
- Clarified in GTK4 AGENTS that Python-codebase-related documentation must also follow the repository root `AGENTS.md`.

- Replace the default-tier text field with a localized selector for no default, free, paid (subscription or pay as you go), and local. Preserve custom tier values when loading existing provider configurations.

- Fill the verification date with the current local date when marking a provider as checked or verified with account limits. Keep the date editable and preserve stored dates when loading provider files or TOML.

- Add a localized “Suggest name” button beside the provider API-key environment-variable field. Generate a portable variable name from the provider identifier (or display name when empty), such as `NVIDIA_API_KEY`, and leave the result editable.

- Default the error-handling selector to the built-in OpenAI-compatible template instead of the provider-specific Mistral template, while preserving an existing selection on refresh.

- Rename the provider editor, menu, source selectors, save actions, and status messages to service-provider terminology in Finnish and English. Keep technical paths and configuration identifiers unchanged.

- Fix template validation to allow an omitted default `provider.tier`, including the Groq catalog template. Avoid treating the default tier string as an account-tier table on reload, and clarify identifier/default-tier fields with localized hints.

- Separate catalog router templates and personal GTK4 router templates into exclusive source selectors. Show the selected directory and editor origin, preserve unsaved form edits when switching sources, and refresh the selected list after saving.

- Replace the provider template verification-status text field with a localized dropdown for draft, checked, documentation-only, and account-limit-verified states, preserving existing custom or unspecified values.

- Explain RPM, RPD, TPM, and TPD in localized account-tier field tooltips and screen-reader descriptions, including request-limit examples and numeric input guidance.

- Organize the provider template editor into collapsible connection, model, quota, verification, TOML, export, and error-handling sections. Keep validation, saving, and status visible outside the scrolling form; clarify FI/EN field labels and accessible names.

- Add a GTK4-specific changelog and update agent instructions to use it for UI changes.
- Add a GTK4-specific backlog and update agent instructions to use it for UI status tracking.
- Document backlog/plans convention: small plans in backlog, larger plans in `docs/fi/suunnitelmat/` with backlog references.
- Add a Fluent i18n migration plan for the GTK4 UI (`docs/fi/suunnitelmat/fluent-i18n.md`).
- Start Fluent i18n migration step 1: add `fluent-bundle`/`unic-langid`, embed initial FI/EN `.ftl` resources, and add `src/i18n/` API skeleton with tests.
- Add initial common Fluent keys (actions, states, accessibility hints) for FI/EN and a locale key-parity test.
- Wire initial common accessibility hints/descriptions to GTK4 controls (sidebar toggle, attach/send, model manager search/refresh/add/cancel/download) via the i18n module.
- Wire common dialog/control button hints (Browse/Cancel/Save/Add) in new-project, local setup, cloud provider, and provider picker flows.
- Use i18n common names/hints for menu items (Chat/Settings/Router drafts/Graph/Help/About), help dialog OK, and common Cancel/Remove-confirm actions.
- Add model/provider/chat/settings/misc string keys to FI/EN Fluent locale files (key parity kept green; wiring still pending for most keys).
- Wire model manager and model picker UI texts/hints to the Fluent i18n module (common + models phase).
- Start wiring provider UI (provider picker/setup/local setup top-level labels and actions) to Fluent i18n keys.
- Wire local setup and cloud provider internal labels/status/validation texts to Fluent i18n (broad pass; remaining `Strings` struct cleanup still pending).
- Wire composer and sidebar UI labels/hints to Fluent i18n; chat view had no string-field references.
- Migrate remaining app.rs and provider/model UI string-field usages to Fluent lookups and reduce `strings.rs` to a minimal `Lang`/compat shim (source of truth is `src/i18n/locales/*/main.ftl`).
- Add i18n key-usage test (code-used keys must exist in en/fi locales), add `SUPPORTED_LANGS`/native-name locale registration, and make settings language dropdown follow the registered locale list.
- Move help/search placeholder UI texts to Fluent keys.
- Remove the `Strings` shim from GTK4 UI: convert provider/model/sidebar/composer/app modules to `Lang` (copy), drop `Rc<Strings>`/`strings::strings(...)`, and delete `src/ui/strings.rs`.
- Migrate remaining GTK4 app.rs UI strings (project settings, settings page, router drafts/actions/statuses, error blueprint inspector/simulation, new-project placeholders) to Fluent keys and unify call style (`t()`/`I18n::text` with `Lang`).
- Localize remaining router draft form labels/placeholders (provider/research/tier fields), policy editor small fields, and panic fallback text in app.rs.
- Localize graph editor palette labels/tooltips and last visible app.rs strings (rule/policy inspector messages, new-project config template comment).
- Align GTK4 cache paths to `~/.cache/forgepath/ui/gtk4/` (model catalogs and downloaded model files) and migrate legacy cache files/directories when encountered. Confirm GTK4 settings path uses `~/.config/forgepath/ui/gtk4/settings.toml`.
- Localize the GTK4 About dialog comment.
- Improve Models view UX: show active/installed state clearly on installed model rows, sort the active model to the top, and keep selection updates in the same view.
- Extend GTK4 graphics card detection beyond NVIDIA: detect NVIDIA via `nvidia-smi`, AMD via `rocm-smi` (best-effort), and fall back to `lspci` display-controller names when vendor tools are unavailable (memory usage may be unavailable).
- Show model details in a separate window from the Models view (inline card was hard to notice): variants/quantizations, GPU placement/cards, and a limited heuristic "best for this machine" recommendation based on detected VRAM.
- Relax model-family grouping in the GTK4 catalog so related series versions/qualifiers (e.g. `glm-5.3`/`glm-5.4`/`glm-5.3-flash`, `kimi-k2.6`/`kimi-k2.7-code`, `minimax-m3`/`minimax-m3.1-flash`) appear as related variants when present in the catalog.
- Show the model details button for catalog-backed installed models (not only Ollama targets) so related not-installed variants can be opened from the same installed row.
- Merge bundled Ollama catalog entries into cached/refreshed catalog results so known models (e.g. qwen2.5-coder variants) remain available when remote catalog omits them.
- Show installed/not-installed state for related model variants in the model details window.
- Improve Models view accessibility: clearer icon button labels/descriptions (screen-reader purpose text), status/progress accessible labels, and visible installed/not-installed state text (not color-only).
- Show a colored readiness dot (green=ready, red=problem) next to the provider/engine icon on the front page; readiness text remains visible for accessibility.
- Show recent projects by folder name only (full path kept as tooltip and internal identifier).
- Add a small first conversation menu in the sidebar (right-click / options button): rename and delete conversation, with local metadata stored in `~/.config/forgepath/ui/gtk4/conversations.json`. Deleting the active named conversation selects the newest remaining named conversation; if none remain, the chat view is cleared instead of falling back to the legacy unnamed chat bucket. Project selection defaults to the newest named conversation. Removed the legacy "Previous chat" bucket from the sidebar; only named conversations are shown. Added `/clear` (`/tyhjennä`) to clear the active conversation history.
- Connect planning chat to the selected provider/model (Ollama `/api/chat` or OpenAI-compatible `/chat/completions`) as a separate mode from `/run`; `/run` remains reserved for coding work. Use a longer default timeout for chat requests (minimum 120s) than for local probe checks.
- Add a minimal first MCP slice for chat: Streamable HTTP MCP client (initialize as `forgepath` + `tools/list` + `tools/call`) with settings (`[mcp] enabled/url/api_key_env/env_file/space_id/space_name/tool_search/tool_save/auto_context`) and chat commands `/muisti hae|haku <query>`, `/muisti tallenna [--title ...] [--tag ...] <text|url>`, `/muisti lue <uuid>`, `/muisti kysy <question>`, `/muisti tilat`, `/muisti työkalut`, `/muisti apua`. API key is read from process env or optional `.env`-style file (`mcp.env_file`, supports `~/...`). Tool names can be overridden; otherwise they are resolved from MCP `tools/list` (preferred names like `search_memories`/`save_memory`, with fallback). Search results are formatted compactly; optional `space_id` is passed as `spaceId`/`spaces`. If `space_id` is missing/stale, GTK4 resolves/creates a MyMemory space by name via MCP (`list_spaces`/`create_space`) and stores the resolved UUID in settings. MCP/HTTP errors are classified (auth/rate limit/not found/invalid request) and search warns about `ignoredFields`. Optional `auto_context=true` fetches relevant MyMemory notes before planning chat replies.
- Remove legacy cache path fallback/migration for GTK4 model catalog/downloads; use only `~/.cache/forgepath/ui/gtk4/` (no other users yet).
