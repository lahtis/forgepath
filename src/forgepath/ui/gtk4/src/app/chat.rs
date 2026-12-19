use adw::prelude::*;
use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;
use std::time::Duration;
use tokio::sync::mpsc;

use crate::domain::commands::{self, Command};
use crate::domain::events::ChatMessage;
use crate::i18n::Lang;
use crate::services::runner::{CancelToken, PauseToken, ForgepathRunner, RunRequest, RunnerEvent};
use crate::services::state_store::{self, LogEntry};
use crate::ui::chat_view::ChatView;
use crate::ui::{self, SharedState};

use super::mcp;
use super::{now_ts, save_chat_plan, SharedRunState, DEFAULT_PLANNING_PROMPT};


pub(super) fn handle_user_input(text: String, state: SharedState, run_state: SharedRunState, chat: ChatView, status: gtk4::Label, lang: Lang, sidebar: &gtk4::Widget) {
    let (project, conversation) = {
        let state = state.borrow();
        (state.active_project.clone(), state.conversation_id.clone())
    };
    log_chat(&project, conversation.as_deref(), "user", "chat", &text);
    chat.append_message(&crate::i18n::t(lang, "ui-you"), &text);

    if let Some(cmd) = commands::parse_command(&text) {
        match cmd {
            Command::Plan => {
                let msg = &crate::i18n::t(lang, "chat-plan-draft");
                chat.append_message("agent", msg);
                log_chat(&project, conversation.as_deref(), "assistant", "plan", msg);
            }
            Command::SavePlan => {
                match save_chat_plan(&state, lang) {
                    Ok(message) => chat.append_message("system", &message),
                    Err(error) => chat.append_message("error", &error),
                }
            }
            command @ (Command::Run { .. } | Command::Continue) => {
                let Some(repo) = project.clone() else {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-select-project-first"));
                    return;
                };
                if run_state.borrow().running {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-run-already-running"));
                    return;
                }
                let prompt = match &command {
                    Command::Run { name: Some(name) }
                        if !matches!(name.to_ascii_lowercase().as_str(), "plan" | "suunnitelma") =>
                    {
                        name.clone()
                    }
                    _ => {
                        let continuing = command == Command::Continue;
                        let name = crate::services::runner::PlanHistory::latest_plan(&repo)
                            .and_then(|last| {
                                if continuing || last.is_some() {
                                    return Ok(last);
                                }
                                let plans = state_store::list_project_plans(std::path::Path::new(&repo))?;
                                Ok(match plans.as_slice() {
                                    [only] => Some(only.clone()),
                                    _ => None,
                                })
                            });
                        match name {
                            Ok(Some(plan)) => plan,
                            Ok(None) => {
                                let key = if continuing { "chat-continue-no-run" } else { "chat-run-no-plan" };
                                chat.append_message("system", &crate::i18n::t(lang, key));
                                return;
                            }
                            Err(error) => {
                                chat.append_message("error", &crate::i18n::tf(
                                    lang, "chat-show-plan-error", &[("error", &error.to_string())],
                                ));
                                return;
                            }
                        }
                    }
                };
                let is_plan = prompt.ends_with(".md");
                let mut plan = if is_plan {
                    match state_store::PlanRun::load(std::path::Path::new(&repo), &prompt) {
                        Ok(plan) => Some(plan),
                        Err(error) => {
                            chat.append_message("error", &crate::i18n::tf(
                                lang, "chat-show-plan-error", &[("error", &error.to_string())],
                            ));
                            return;
                        }
                    }
                } else {
                    None
                };
                let tasks = plan.as_mut().map_or_else(|| vec![prompt], |plan| std::mem::take(&mut plan.tasks));
                let (config, temporary_config, tester_model, orchestrate) = match ui::project_providers::project_run_config(&repo) {
                    Ok(config) => config,
                    Err(error) => { chat.append_message("error", &error); return; }
                };
                let requests = tasks.into_iter().enumerate().map(|(index, task)| {
                    let verify_pytest = is_plan && ForgepathRunner::is_test_task(&task);
                    let task = if is_plan { format!("Implement this project task: {task}") } else { task };
                    let mut request = RunRequest::new(task, repo.clone());
                    request.config = config.clone();
                    request.tester_model = tester_model;
                    request.orchestrate = orchestrate;
                    request.dry_run = !is_plan;
                    request.verify_pytest = verify_pytest;
                    request.no_branch = index > 0;
                    request
                }).collect();
                if !is_plan {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-dry-run"));
                }
                status.set_label(&format!("{}: {repo}", &crate::i18n::t(lang, "chat-run-started")));
                start_runner(&repo, requests, plan, temporary_config, run_state, chat, status, lang, conversation, sidebar.clone());
            }
            Command::Pause => {
                let key = if let Some(pause) = run_state.borrow().pause.as_ref() {
                    pause.request();
                    "chat-plan-pause-requested"
                } else {
                    "chat-plan-pause-unavailable"
                };
                chat.append_message("system", &crate::i18n::t(lang, key));
            }
            Command::Cancel => {
                let token = run_state.borrow().cancel.clone();
                if let Some(token) = token {
                    token.cancel();
                    chat.append_message("system", &crate::i18n::t(lang, "chat-cancel-requested"));
                    log_chat(&project, conversation.as_deref(), "system", "cancel_requested", "cancel requested");
                } else {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-no-active-run"));
                }
            }
            Command::ShowDiff => {
                chat.append_message("system", &crate::i18n::t(lang, "chat-diff-later"));
            }
            Command::ShowPlan { name } => {
                let Some(repo) = project.as_deref() else {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-select-project-first"));
                    return;
                };
                let requested = name.unwrap_or_else(|| "plan".to_string());
                let requested_trimmed = requested.trim();
                let is_list = requested_trimmed.is_empty()
                    || matches!(requested_trimmed.to_lowercase().as_str(), "plan" | "plans" | "suunnitelma" | "suunnitelmat");
                let filename = if is_list {
                    None
                } else if let Some(rest) = requested_trimmed.strip_prefix("plan ") {
                    Some(rest.trim().to_string())
                } else if let Some(rest) = requested_trimmed.strip_prefix("plans ") {
                    Some(rest.trim().to_string())
                } else {
                    Some(requested_trimmed.to_string())
                };

                if filename.is_none() {
                    match state_store::list_project_plans(std::path::Path::new(repo)) {
                        Ok(plans) if plans.is_empty() => {
                            chat.append_message("system", &crate::i18n::t(lang, "chat-show-plan-none"));
                        }
                        Ok(plans) => {
                            let mut lines = vec![crate::i18n::t(lang, "chat-show-plan-list")];
                            for p in plans { lines.push(format!("- {p}")); }
                            lines.push(String::new());
                            lines.push(crate::i18n::t(lang, "chat-show-plan-usage"));
                            chat.append_message("system", &lines.join("\n"));
                        }
                        Err(error) => chat.append_message("error", &crate::i18n::tf(
                            lang, "chat-show-plan-error", &[("error", &error.to_string())],
                        )),
                    }
                    return;
                }

                let name = filename.unwrap();
                match state_store::read_project_plan(std::path::Path::new(repo), &name) {
                    Ok(text) => chat.append_message(&name, &text),
                    Err(error) => chat.append_message("error", &crate::i18n::tf(
                        lang, "chat-show-plan-error", &[("error", &error.to_string())],
                    )),
                }
            }
            Command::Merge => {
                chat.append_message("system", &crate::i18n::t(lang, "chat-merge-requires-confirmation"));
                log_chat(&project, conversation.as_deref(), "system", "merge_request", "merge requested by user; requires explicit confirmation");
            }
            Command::Clear => {
                let _ = state_store::clear_conversation(project.as_deref(), conversation.as_deref());
                chat.clear();
                chat.append_message("system", &crate::i18n::t(lang, "chat-cleared"));
            }
            Command::ScaffoldPreview => {
                let Some(repo) = project.clone() else {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-select-project-first"));
                    return;
                };
                let project_settings = crate::services::project_settings::load_project_settings(&repo);
                let plan = crate::services::scaffold::plan(&repo, &project_settings.structure);
                let mut lines = vec![crate::i18n::tf(lang, "ui-project-structure-selected", &[("profile", &plan.profile)])];
                if plan.missing.is_empty() {
                    lines.push("No missing folders.".to_string());
                } else {
                    lines.push("Missing folders:".to_string());
                    for p in &plan.missing { lines.push(format!("- {p}")); }
                }
                if plan.gitignore_missing.is_empty() {
                    lines.push(".gitignore: ok".to_string());
                } else {
                    let label = if plan.gitignore_exists { ".gitignore missing lines:" } else { ".gitignore will be created with:" };
                    lines.push(label.to_string());
                    for p in &plan.gitignore_missing { lines.push(format!("- {p}")); }
                }
                if plan.missing_templates.is_empty() {
                    lines.push("Templates: ok".to_string());
                } else {
                    lines.push("Missing template files:".to_string());
                    for t in &plan.missing_templates { lines.push(format!("- {}", t.relative_path)); }
                }
                if !plan.existing.is_empty() {
                    lines.push("Existing:".to_string());
                    for p in &plan.existing { lines.push(format!("- {p}")); }
                }
                lines.push("Create with: /rakenne luo".to_string());
                chat.append_message("system", &lines.join("\n"));
            }
            Command::ScaffoldCreate => {
                let Some(repo) = project.clone() else {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-select-project-first"));
                    return;
                };
                let project_settings = crate::services::project_settings::load_project_settings(&repo);
                let plan = crate::services::scaffold::plan(&repo, &project_settings.structure);
                let created = crate::services::scaffold::create_missing_in(&repo, &plan);
                let gitignore_changed = crate::services::scaffold::apply_gitignore(&plan);
                let templates_created = crate::services::scaffold::apply_templates(&repo, &plan);
                if created.is_empty() && !gitignore_changed && templates_created.is_empty() {
                    chat.append_message("system", "No missing folders, .gitignore lines, or template files to create.");
                } else {
                    let mut lines = vec!["Scaffold applied:".to_string()];
                    if !created.is_empty() {
                        lines.push("Created folders:".to_string());
                        for p in &created { lines.push(format!("- {p}")); }
                    }
                    if gitignore_changed {
                        lines.push(".gitignore updated/created.".to_string());
                    }
                    if !templates_created.is_empty() {
                        lines.push("Created template files:".to_string());
                        for p in &templates_created { lines.push(format!("- {p}")); }
                    }
                    chat.append_message("system", &lines.join("\n"));
                }
            }
            Command::MemorySearch { query } => {
                mcp::start_mcp_memory_search(query, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemorySave { content, title, tags } => {
                mcp::start_mcp_memory_save(content, title, tags, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryRead { id } => {
                mcp::start_mcp_memory_read(id, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryAsk { question } => {
                mcp::start_mcp_memory_ask(question, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemorySpaces => {
                mcp::start_mcp_memory_spaces(project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryTools => {
                mcp::start_mcp_memory_tools(project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryHelp => {
                let help = [
                    "Memory (MCP)",
                    "",
                    "  /memory search <query>                Search memories",
                    "  /memory read <uuid>                   Read a memory",
                    "  /memory ask <question>                Ask about memories",
                    "  /memory save <text|url>               Save a memory",
                    "  /memory save --title Title --tag tag <text>",
                    "  /memory spaces                        List spaces",
                    "  /memory tools                         List MCP tools",
                    "  /memory help                          Show this help",
                    "",
                    "Settings: ~/.config/forgepath/ui/gtk4/settings.toml [mcp]",
                    "  enabled, url, api_key_env, env_file, space_id, space_name, auto_context",
                ].join("\n");
                chat.append_message("system", &help);
            }
        }
        return;
    }

    // Planning chat with selected model/provider (separate from /run).
    start_model_chat(text, project, conversation, state, chat, status, lang);
}

pub(super) fn present_planning_prompt(parent: &gtk4::Window, lang: Lang) {
    use crate::services::settings;
    let Some(path) = settings::default_settings_file() else { return; };
    let t = crate::i18n::I18n::new(lang);
    let title = t.text("ui-planning-prompt-title");
    let window = adw::Window::builder().title(&title).transient_for(parent)
        .modal(true).default_width(680).default_height(440).build();
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    content.append(&adw::HeaderBar::new());
    let page = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(8).margin_top(12).margin_bottom(12).margin_start(12).margin_end(12).build();
    let editor = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar)
        .left_margin(8).right_margin(8).top_margin(8).bottom_margin(8).build();
    editor.update_property(&[gtk4::accessible::Property::Label(&title)]);
    let buffer = editor.buffer();
    let saved = settings::load_settings(&path);
    buffer.set_text(saved.planning_prompt.as_deref().unwrap_or(DEFAULT_PLANNING_PROMPT));
    let scroll = gtk4::ScrolledWindow::builder().vexpand(true).has_frame(true).child(&editor).build();
    page.append(&scroll);
    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let reset = gtk4::Button::with_label(&t.text("ui-planning-prompt-reset"));
    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    actions.append(&reset);
    actions.append(&save);
    page.append(&actions);
    let status = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    page.append(&status);
    let reset_buffer = buffer.clone();
    reset.connect_clicked(move |_| reset_buffer.set_text(DEFAULT_PLANNING_PROMPT));
    save.connect_clicked(move |_| {
        let text = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
        let mut current = settings::load_settings(&path);
        let text = text.trim();
        current.planning_prompt = (!text.is_empty() && text != DEFAULT_PLANNING_PROMPT)
            .then(|| text.to_owned());
        match settings::save_settings(&path, &current) {
            Ok(()) => status.set_label(&crate::i18n::t(lang, "ui-planning-prompt-saved")),
            Err(error) => status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &error.to_string())])),
        }
    });
    content.append(&page);
    window.set_content(Some(&content));
    window.present();
}

pub(super) fn start_model_chat(
    user_text: String,
    project: Option<String>,
    conversation: Option<String>,
    _state: SharedState,
    chat: ChatView,
    status: gtk4::Label,
    lang: Lang,
) {
    let Some(settings_path) = crate::services::settings::default_settings_file() else {
        chat.append_message("error", &crate::i18n::t(lang, "chat-no-provider-selected"));
        return;
    };
    let settings = crate::services::settings::load_settings(&settings_path);
    let target = match crate::services::chat_client::resolve_target(&settings) {
        Ok(t) => t,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-no-provider-selected")));
            log_chat(&project, conversation.as_deref(), "system", "chat_error", &err);
            return;
        }
    };

    // Notes recall panel (local, read-only hints).
    if settings.notes_recall.enabled && settings.notes_recall.show_panel {
        if let Some(repo) = project.as_deref() {
            let hints = crate::services::notes_recall::recall_hints(
                &user_text,
                std::path::Path::new(repo),
                &settings.notes_recall,
            );
            chat.set_recall_title(&crate::i18n::t(lang, "notes-recall-panel-title"));
            let items: Vec<(String, String)> = hints.into_iter().map(|h| (h.title, h.detail)).collect();
            chat.set_recall_hints(&items);
        }
    } else {
        chat.set_recall_hints(&[]);
    }

    // Build message context from stored conversation history.
    let mut messages: Vec<crate::services::chat_client::ChatMsg> = Vec::new();
    messages.push(crate::services::chat_client::ChatMsg {
        role: "system".into(),
        content: format!(
            "{}\n\nActive project path (context only): {}",
            settings.planning_prompt.as_deref().unwrap_or(DEFAULT_PLANNING_PROMPT),
            project.as_deref().unwrap_or("(none selected)")
        ),
    });
    if let Ok(entries) = super::read_history() {
        for msg in state_store::conversation_messages(&entries, project.as_deref(), conversation.as_deref()) {
            let role = match msg.role.as_str() {
                "user" => "user",
                "assistant" => "assistant",
                _ => continue,
            };
            // Skip the message we just appended? It's already in history? log_chat appended it.
            // log_chat wrote to file; we also just appended to UI. Avoid duplicating by using history as-is.
            // But we need to be safe about the last message being the current one.
            let content = msg.text.trim().to_string();
            if content.is_empty() { continue; }
            messages.push(crate::services::chat_client::ChatMsg { role: role.into(), content });
        }
    }
    let user_text_for_memory = user_text.clone();
    // Ensure the current user message is present (in case log/history timing differs).
    if messages.last().map(|m| m.role.as_str()) != Some("user") {
        messages.push(crate::services::chat_client::ChatMsg { role: "user".into(), content: user_text });
    }

    status.set_label(&format!("{}: {} / {}", &crate::i18n::t(lang, "chat-thinking"), target.provider_name, target.model));
    let chat_done = chat.clone();
    let status_done = status.clone();
    let project_done = project.clone();
    let conversation_done = conversation.clone();
    let mcp_settings = settings.mcp.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        // Optional memory context (opt-in).
        if mcp_settings.enabled && mcp_settings.auto_context {
            if let Some(path) = crate::services::settings::default_settings_file() {
                let mut s = crate::services::settings::load_settings(&path);
                let server = mcp::mcp_server_from_settings(&s);
                let space_id = mcp::ensure_mcp_space(&server, &path, &mut s).await.ok().flatten();
                if let Ok(tool) = mcp::resolve_mcp_tool(&server, s.mcp.tool_search.as_deref(), &["search_memories", "search", "memory_search"]).await {
                    let mut args = serde_json::json!({"query": user_text_for_memory, "limit": 3});
                    if let Some(space_id) = space_id { args["spaceId"] = serde_json::json!(space_id); }
                    if let Ok(value) = crate::services::mcp_client::call_tool(&server, &tool, args).await {
                        let mem = mcp::format_mcp_search_result(&value);
                        if !mem.trim().is_empty() && mem != "No results." {
                            messages.insert(1, crate::services::chat_client::ChatMsg {
                                role: "system".into(),
                                content: format!("Relevant memory notes (from MyMemory). Use only if helpful:\n{mem}"),
                            });
                        }
                    }
                }
            }
        }

        // Chat can take longer than a probe, especially on first model load.
        let timeout = settings.local_probe_timeout_seconds.max(120);
        let result = crate::services::chat_client::send_chat(&target, &messages, timeout).await;
        match result {
            Ok(reply) => {
                let reply = if reply.trim().is_empty() { "(empty response)".to_string() } else { reply };
                chat_done.append_message(&format!("{} ({})", target.provider_name, target.model), &reply);
                log_chat(&project_done, conversation_done.as_deref(), "assistant", "chat", &reply);
                status_done.set_label(&format!("{} / {}", target.provider_name, target.model));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                log_chat(&project_done, conversation_done.as_deref(), "system", "chat_error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

pub(super) fn start_runner(repo: &str, requests: Vec<RunRequest>, mut plan: Option<state_store::PlanRun>, temporary_config: Option<tempfile::NamedTempFile>, run_state: SharedRunState, chat: ChatView, status: gtk4::Label, lang: Lang, conversation: Option<String>, sidebar: gtk4::Widget) {
    sidebar.set_sensitive(false);
    let (tx, mut rx) = mpsc::unbounded_channel::<RunnerEvent>();
    let cancel = CancelToken::new();
    let pause = plan.as_ref().map(|_| PauseToken::default());
    {
        let mut rs = run_state.borrow_mut();
        rs.running = true;
        rs.cancel = Some(cancel.clone());
        rs.pause = pause.clone();
    }

    let mut progress = plan.as_ref().map(|plan| (plan.completed, requests.len()));
    let repo = repo.to_owned();
    let run_project = repo.clone();
    std::thread::spawn(move || {
        let _temporary_config = temporary_config;
        let rt = tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .build();
        let Ok(rt) = rt else {
            let _ = tx.send(RunnerEvent::Failed("failed to create tokio runtime".into()));
            return;
        };
        rt.block_on(async {
            let runner = ForgepathRunner::default();
            let history = match plan.as_ref().map(|plan| crate::services::runner::PlanHistory::create(&run_project, plan.name())).transpose() {
                Ok(history) => history,
                Err(error) => {
                    let _ = tx.send(RunnerEvent::Failed(format!("Could not start plan run history: {error}")));
                    return;
                }
            };
            runner.run_sequence(requests, history, |index| {
                plan.as_mut().map_or(Ok(()), |plan| plan.mark_done(index))
            }, tx, cancel, pause).await;
        });
    });
    let project = Some(repo.clone());
    let run_state_done = run_state.clone();
    let stream_label: std::rc::Rc<std::cell::RefCell<Option<gtk4::Label>>> = std::rc::Rc::new(std::cell::RefCell::new(None));
    glib::timeout_add_local(Duration::from_millis(100), move || {
        while let Ok(ev) = rx.try_recv() {
            match ev {
                RunnerEvent::Started { repo, prompt } => {
                    if let Some((completed, remaining)) = progress {
                        let task = prompt.strip_prefix("Implement this project task: ").unwrap_or(&prompt);
                        chat.append_message("system", &crate::i18n::tf(
                            lang, "chat-plan-task-running", &[
                                ("task", task),
                                ("completed", &completed.to_string()),
                                ("remaining", &remaining.to_string()),
                            ],
                        ));
                    } else {
                        chat.append_message("system", &format!("{}: {prompt} ({repo})", &crate::i18n::t(lang, "chat-run-started")));
                    }
                }
                RunnerEvent::TaskCompleted => {
                    if let Some((completed, remaining)) = progress.as_mut() {
                        *completed += 1;
                        *remaining -= 1;
                        chat.append_message("system", &crate::i18n::tf(
                            lang, "chat-plan-task-completed", &[
                                ("completed", &completed.to_string()),
                                ("remaining", &remaining.to_string()),
                            ],
                        ));
                    }
                }
                RunnerEvent::Event(e) => {
                    if e.kind == "delta" {
                        let chunk = e.data.as_str().unwrap_or(&e.message).to_string();
                        if !chunk.is_empty() {
                            let mut label = stream_label.borrow_mut();
                            if label.is_none() {
                                *label = Some(chat.begin_stream_message("forgepath/delta"));
                            }
                            if let Some(lbl) = label.as_ref() {
                                chat.append_to_stream_message(lbl, &chunk);
                            }
                        }
                        // Do not spam chat log with per-token deltas.
                    } else {
                        // Finalize any open delta stream visually (next message will follow naturally).
                        stream_label.borrow_mut().take();
                        let msg = if e.message.is_empty() { format!("[{}]", e.kind) } else { e.message.clone() };
                        chat.append_message(&format!("forgepath/{}", e.kind), &msg);
                        if e.kind == "patch" {
                            if let Some(diff) = e.data.as_str() {
                                let preview: String = diff.lines().take(40).collect::<Vec<_>>().join("\n");
                                chat.append_message("diff", &preview);
                            }
                        }
                        log_chat(&project, conversation.as_deref(), "assistant", &e.kind, &msg);
                    }
                }
                RunnerEvent::ParseError(err) => {
                    chat.append_message("system", &format!("JSONL parse error: {err}"));
                }
                RunnerEvent::Stderr(line) => {
                    chat.append_message("stderr", &line);
                }
                RunnerEvent::Finished { status_code } => {
                    let ok = status_code == Some(0);
                    chat.append_message("system", &format!("{}: exit={:?}", &crate::i18n::t(lang, "chat-run-finished"), status_code));
                    let ready = crate::i18n::t(lang, "common-ready");
                    let err = crate::i18n::t(lang, "common-error");
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(lang, "chat-project-prefix"), if ok { &ready } else { &err }));
                    log_chat(&project, conversation.as_deref(), "system", "run_finished", &format!("exit={:?}", status_code));
                    *run_state_done.borrow_mut() = Default::default();
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Paused => {
                    let message = crate::i18n::t(lang, "chat-plan-paused");
                    chat.append_message("system", &message);
                    status.set_label(&message);
                    log_chat(&project, conversation.as_deref(), "system", "run_paused", &message);
                    *run_state_done.borrow_mut() = Default::default();
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Cancelled => {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-run-cancelled"));
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(lang, "chat-project-prefix"), &crate::i18n::t(lang, "models-cancelled")));
                    log_chat(&project, conversation.as_deref(), "system", "run_cancelled", "cancelled");
                    *run_state_done.borrow_mut() = Default::default();
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Failed(msg) => {
                    chat.append_message("error", &msg);
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(lang, "chat-project-prefix"), &crate::i18n::t(lang, "common-error")));
                    log_chat(&project, conversation.as_deref(), "system", "run_failed", &msg);
                    *run_state_done.borrow_mut() = Default::default();
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Line(line) => chat.append_message("pytest", &line),
            }
        }
        glib::ControlFlow::Continue
    });
}

pub(super) fn log_chat(project: &Option<String>, conversation: Option<&str>, role: &str, kind: &str, text: &str) {
    let _ = save_chat_message(project, conversation, role, kind, text);
}

pub(super) fn save_chat_message(project: &Option<String>, conversation: Option<&str>, role: &str, kind: &str, text: &str) -> std::io::Result<()> {
    let msg = ChatMessage {
        id: glib::uuid_string_random().to_string(),
        role: role.to_string(),
        kind: kind.to_string(),
        text: state_store::redact_basic(text),
        created_at: now_ts(),
        run_id: None,
        project: project.clone(),
    };
    let mut entry = LogEntry::chat(msg);
    entry.conversation_id = conversation.map(str::to_owned);
    super::append_history(&entry)
}

