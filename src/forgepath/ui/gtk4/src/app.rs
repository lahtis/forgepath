use adw::prelude::*;
use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;
use std::cell::RefCell;
use std::rc::Rc;
use tokio::sync::mpsc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::domain::commands::{self, Command};
use crate::domain::events::ChatMessage;
use crate::services::projects::{self, ProjectEntry};
use crate::services::runner::{CancelToken, ForgepathRunner, RunRequest, RunnerEvent};
use crate::services::state_store::{self, LogEntry};
use crate::ui::chat_view::ChatView;
use crate::ui::composer::ComposerParts;
use crate::ui::sidebar::SidebarParts;
use crate::i18n::Lang;
use crate::ui::{self, SharedState};

#[derive(Clone, Default)]
struct RunState {
    running: bool,
    cancel: Option<CancelToken>,
}
type SharedRunState = Rc<RefCell<RunState>>;


const DEFAULT_PLANNING_PROMPT: &str = r#"You are Forgepath's software architect. Plan software for the active project and reply in the user's language. If an ambiguity would change what gets built, ask one focused question.

When asked for an implementation plan, return only a short Markdown checklist in execution order. Start every line with the literal prefix `- [ ] `. Use plain Markdown without a code fence, heading, introduction, or closing question. Keep the scope as small as the request allows.

Write one independently actionable task per line. Include the specific behavior and any acceptance criteria needed to implement that task without reading this chat. Put prerequisite tasks first. When tests are needed, add a final task that explicitly says which cases to test and to run the tests.

Do not claim to have edited files, run commands, or inspected the repository."#;

pub fn run() {
    let app = adw::Application::builder()
        .application_id("io.forgepath.Gtk4")
        .build();
    app.connect_activate(build_ui);
    app.run();
}

fn now_ts() -> String {
    let secs = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs();
    format!("{secs}")
}

fn build_ui(app: &adw::Application) {
    let window = adw::ApplicationWindow::builder()
        .application(app)
        .title("Forgepath")
        .default_width(1100)
        .default_height(720)
        .build();

    let state = ui::shared_state();
    let run_state: SharedRunState = Rc::new(RefCell::new(RunState::default()));
    load_recent_into_state(&state);

    // Load UI settings (GTK4-specific, separate from core config.toml).
    let settings_path = crate::services::settings::default_settings_file();
    let ui_settings = settings_path
        .as_ref()
        .map(crate::services::settings::load_settings)
        .unwrap_or_default();
    state.borrow_mut().lang = Lang::from_code(&ui_settings.language);
    let s: Lang = state.borrow().lang;

    let model_picker = ui::model_picker::build(
        s,
        ui_settings.chat_model.as_deref(),
        settings_path.clone(),
    );
    let provider_picker = ui::provider_picker::build(
        s,
        &model_picker,
        settings_path.clone(),
    );
    let sidebar = ui::sidebar::build(s, &provider_picker);
    let chat = ui::chat_view::build(s, {
        let state = state.clone();
        let lang = s;
        move || {
            save_chat_plan(&state, lang)
        }
    });
    let composer = ui::composer::build(s);

    refresh_sidebar(&sidebar, &state, s);
    // Don't auto-load legacy unnamed bucket on startup.
    chat.clear();

    let header = adw::HeaderBar::new();
    let status_label = gtk4::Label::builder()
        .label(&format!("{} ({})", &crate::i18n::t(s, "chat-no-project-selected"), &crate::i18n::t(s, "chat-dry-run")))
        .halign(gtk4::Align::Start)
        .ellipsize(gtk4::pango::EllipsizeMode::End)
        .build();
    header.set_title_widget(Some(&status_label));

    // Primary menu: project actions, settings, and help.
    let t_menu = crate::i18n::I18n::new(state.borrow().lang);
    let menu = gtk4::gio::Menu::new();
    let project_section = gtk4::gio::Menu::new();
    project_section.append(Some(&crate::i18n::t(s, "chat-new-project")), Some("win.new-project"));
    project_section.append(Some(&crate::i18n::t(s, "chat-open-project")), Some("win.open-project"));
    menu.append_section(None, &project_section);
    let program_section = gtk4::gio::Menu::new();
    program_section.append(Some(&crate::i18n::t(s, "models-models")), Some("win.models"));
    program_section.append(Some(&t_menu.text("menu-chat")), Some("win.show-chat"));
    program_section.append(Some(&t_menu.text("history-title")), Some("win.plan-history"));
    program_section.append(Some(&t_menu.text("ui-planning-prompt-title")), Some("win.planning-prompt"));
    program_section.append(Some(&t_menu.text("menu-program-settings")), Some("win.program-settings"));
    program_section.append(Some(&t_menu.text("menu-project-settings")), Some("win.project-settings"));
    program_section.append(Some(&t_menu.text("menu-router-drafts")), Some("win.router-drafts"));
    program_section.append(Some(&t_menu.text("menu-graph")), Some("win.graph-view"));
    program_section.append(Some(&t_menu.text("ui-node-pool")), Some("win.node-pool"));
    menu.append_section(None, &program_section);
    let help_section = gtk4::gio::Menu::new();
    help_section.append(Some(&t_menu.text("menu-help")), Some("win.help"));
    help_section.append(Some(&t_menu.text("menu-about")), Some("win.about"));
    menu.append_section(None, &help_section);
    let menu_button = gtk4::MenuButton::builder()
        .icon_name("open-menu-symbolic")
        .menu_model(&menu)
        .tooltip_text(t_menu.text("menu-main"))
        .build();
    menu_button.update_property(&[gtk4::accessible::Property::Label(&t_menu.text("menu-main"))]);
    menu_button.update_property(&[gtk4::accessible::Property::Description(&t_menu.text("menu-main-hint"))]);
    header.pack_end(&menu_button);

    let chat_page = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    chat_page.append(&chat.root);
    chat_page.append(&composer.root);
    model_picker.set_margin_start(12);
    model_picker.set_margin_bottom(12);
    chat_page.append(&model_picker);

    // Settings page (right pane).
    let settings_page = build_settings_page(s, settings_path.clone(), &ui_settings, None, ".");
    let settings_scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hexpand(true)
        .child(&settings_page)
        .build();

    let project_settings_holder = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    let stack = gtk4::Stack::new();
    stack.add_named(&chat_page, Some("chat"));
    stack.add_named(&settings_scroller, Some("settings"));
    stack.add_named(&project_settings_holder, Some("project-settings"));
    stack.set_visible_child_name("chat");

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    content.append(&header);
    content.append(&stack);

    let split = gtk4::Paned::builder()
        .orientation(gtk4::Orientation::Horizontal)
        .start_child(&sidebar.root)
        .end_child(&content)
        .resize_start_child(false)
        .shrink_start_child(false)
        .position(280)
        .build();
    let t = crate::i18n::I18n::new(state.borrow().lang);
    let toggle_sidebar = gtk4::ToggleButton::builder()
        .icon_name("sidebar-show-symbolic")
        .tooltip_text(&crate::i18n::t(s, "chat-toggle-sidebar"))
        .active(true)
        .build();
    toggle_sidebar.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(s, "chat-toggle-sidebar"))]);
    toggle_sidebar.update_property(&[gtk4::accessible::Property::Description(&t.text("common-sidebar-toggle-hint"))]);
    let sidebar_root = sidebar.root.clone();
    toggle_sidebar.connect_toggled(move |button| sidebar_root.set_visible(button.is_active()));
    header.pack_start(&toggle_sidebar);

    let root_stack = gtk4::Stack::new();
    root_stack.add_named(&split, Some("main"));
    root_stack.set_visible_child_name("main");

    // Actions
    {
        let parent = window.downgrade();
        let picker = model_picker.clone();
        let path = settings_path.clone();
        let lang = s;
        let action = gtk4::gio::SimpleAction::new("models", None);
        action.connect_activate(move |_, _| {
            if let Some(parent) = parent.upgrade() {
                ui::model_manager::present(parent.upcast_ref(), lang, path.clone(), &picker);
            }
        });
        window.add_action(&action);
    }
    {
        let stack_c = stack.clone();
        let root_c = root_stack.clone();
        let action = gtk4::gio::SimpleAction::new("show-chat", None);
        action.connect_activate(move |_, _| { root_c.set_visible_child_name("main"); stack_c.set_visible_child_name("chat"); });
        window.add_action(&action);
    }
    {
        let stack_c = stack.clone();
        let root_c = root_stack.clone();
        let action = gtk4::gio::SimpleAction::new("program-settings", None);
        let settings_scroller = settings_scroller.clone();
        let settings_path = settings_path.clone();
        let state = state.clone();
        action.connect_activate(move |_, _| {
            let state = state.borrow();
            let current = settings_path.as_ref().map(crate::services::settings::load_settings).unwrap_or_default();
            let page = build_settings_page(state.lang, settings_path.clone(), &current, None,
                state.active_project.as_deref().unwrap_or("."));
            settings_scroller.set_child(Some(&page));
            root_c.set_visible_child_name("main");
            stack_c.set_visible_child_name("settings");
        });
        window.add_action(&action);
    }
    {
        let parent = window.downgrade();
        let state = state.clone();
        let run_state = run_state.clone();
        let chat = chat.clone();
        let status = status_label.clone();
        let sidebar = sidebar.root.clone();
        let root = root_stack.clone();
        let pages = stack.clone();
        let action = gtk4::gio::SimpleAction::new("plan-history", None);
        action.connect_activate(move |_, _| {
            if let Some(parent) = parent.upgrade() {
                let (project, lang) = {
                    let state = state.borrow();
                    (state.active_project.clone(), state.lang)
                };
                let (state, run_state, chat, status, sidebar, root, pages) =
                    (state.clone(), run_state.clone(), chat.clone(), status.clone(),
                     sidebar.clone(), root.clone(), pages.clone());
                ui::plan_history::present(parent.upcast_ref(), project, lang, Rc::new(move |project, plan| {
                    if state.borrow().active_project.as_deref() != Some(project) {
                        return false;
                    }
                    root.set_visible_child_name("main");
                    pages.set_visible_child_name("chat");
                    handle_user_input(format!("/run {plan}"), state.clone(), run_state.clone(),
                        chat.clone(), status.clone(), lang, &sidebar);
                    true
                }));
            }
        });
        window.add_action(&action);
    }
    {
        let parent = window.downgrade();
        let state = state.clone();
        let action = gtk4::gio::SimpleAction::new("planning-prompt", None);
        action.connect_activate(move |_, _| {
            if let Some(parent) = parent.upgrade() {
                present_planning_prompt(parent.upcast_ref(), state.borrow().lang);
            }
        });
        window.add_action(&action);
    }
    {
        let window_c = window.clone();
        let state_c = state.clone();
        let action = gtk4::gio::SimpleAction::new("router-drafts", None);
        action.connect_activate(move |_, _| {
            use crate::services::settings;
            let settings_path = settings::default_settings_file();
            let geometry = settings_path.as_ref().and_then(|path| settings::load_settings(path).catalog_window)
                .unwrap_or_default();
            let win = adw::Window::builder()
                .title(&crate::i18n::t(state_c.borrow().lang, "ui-router-drafts-title"))
                .default_width(geometry.width.max(1))
                .default_height(geometry.height.max(1))
                .build();
            win.set_application(window_c.application().as_ref());
            let weak_window = win.downgrade();
            let (page, refresh) = build_router_drafts_page(move || {
                if let Some(window) = weak_window.upgrade() {
                    window.close();
                }
            }, state_c.clone());
            refresh();
            let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
            let header = adw::HeaderBar::new();
            header.set_decoration_layout(Some(":minimize,maximize,close"));
            win.connect_close_request(move |window| {
                if let Some(path) = &settings_path {
                    let mut current = settings::load_settings(path);
                    let (width, height) = window.default_size();
                    current.catalog_window = Some(settings::CatalogWindowState {
                        width,
                        height,
                        maximized: window.is_maximized(),
                    });
                    if let Err(error) = settings::save_settings(path, &current) {
                        eprintln!("Could not save catalog window state: {error}");
                    }
                }
                glib::Propagation::Proceed
            });
            if geometry.maximized {
                win.maximize();
            }
            content.append(&header);
            content.append(&page);
            win.set_content(Some(&content));
            win.present();
        });
        window.add_action(&action);
    }
    {
        let stack_c = stack.clone();
        let holder = project_settings_holder.clone();
        let state_c = state.clone();
        let status_c = status_label.clone();
        let action = gtk4::gio::SimpleAction::new("project-settings", None);
        action.connect_activate(move |_, _| {
            let project = state_c.borrow().active_project.clone();
            let lang = state_c.borrow().lang;
            rebuild_project_settings_page(&holder, project, state_c.clone(), status_c.clone(), stack_c.clone(), lang);
            stack_c.set_visible_child_name("project-settings");
        });
        window.add_action(&action);
    }
    {
        let window_c = window.clone();
        let lang = s;
        let action = gtk4::gio::SimpleAction::new("help", None);
        action.connect_activate(move |_, _| {
            let t = crate::i18n::I18n::new(lang);
            let dialog = gtk4::MessageDialog::builder()
                .transient_for(&window_c)
                .modal(true)
                .message_type(gtk4::MessageType::Info)
                .text("Forgepath GTK4")
                .secondary_text(&crate::i18n::t(lang, "chat-help-text"))
                .build();
            dialog.add_button(&t.text("common-ok"), gtk4::ResponseType::Ok);
            dialog.connect_response(|d, _| d.close());
            dialog.show();
        });
        window.add_action(&action);
    }
    {
        let window_c = window.clone();
        let about_lang = s;
        let action = gtk4::gio::SimpleAction::new("about", None);
        action.connect_activate(move |_, _| {
            let dialog = adw::AboutWindow::builder()
                .transient_for(&window_c)
                .application_name("Forgepath GTK4")
                .developer_name("Forgepath")
                .version("0.1.0")
                .comments(&crate::i18n::t(about_lang, "ui-about-comments"))
                .build();
            dialog.present();
        });
        window.add_action(&action);
    }

    // Wire open project.
    {
        let window_clone = window.clone();
        let state = state.clone();
        let sidebar_c = sidebar.clone();
        let status = status_label.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        let s2 = s;
        let action = gtk4::gio::SimpleAction::new("open-project", None);
        sidebar.root.bind_property("sensitive", &action, "enabled").sync_create().build();
        action.connect_activate(move |_, _| {
            choose_project_folder(window_clone.clone(), state.clone(), sidebar_c.clone(), status.clone(), chat_c.clone(), composer_c.clone_parts(), s2);
        });
        window.add_action(&action);
    }
    // Wire new project.
    {
        let window_clone = window.clone();
        let state = state.clone();
        let sidebar_c = sidebar.clone();
        let status = status_label.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        let s2 = s;
        let action = gtk4::gio::SimpleAction::new("new-project", None);
        sidebar.root.bind_property("sensitive", &action, "enabled").sync_create().build();
        action.connect_activate(move |_, _| {
            open_new_project_window(window_clone.clone(), state.clone(), sidebar_c.clone(), status.clone(), chat_c.clone(), composer_c.clone_parts(), s2);
        });
        window.add_action(&action);
    }
    // Wire project and conversation selection.
    {
        let activate_project = {
            let state = state.clone();
            let status = status_label.clone();
            let chat = chat.clone();
            let chat_list = sidebar.chat_list.clone();
            let new_chat = sidebar.new_chat_button.clone();
            let composer = composer.clone_parts();
            let stack = stack.clone();
            let s = s;
            move |path: String| {
                status.set_label(&format!("{}: {path} ({})", &crate::i18n::t(s, "chat-project-prefix"), &crate::i18n::t(s, "chat-dry-run")));
                select_project(path, &state, &chat_list, &new_chat, &chat, s);
                composer.clear();
                stack.set_visible_child_name("chat");
            }
        };
        sidebar.recent_list.connect_row_activated(move |_, row| {
            activate_project(row.widget_name().to_string());
        });
    }
    {
        let state = state.clone();
        let chat = chat.clone();
        let composer = composer.clone_parts();
        let stack = stack.clone();
        let s = s;
        sidebar.chat_list.connect_row_activated(move |_, row| {
            let id = row.widget_name();
            state.borrow_mut().conversation_id = (!id.is_empty()).then(|| id.to_string());
            composer.clear();
            load_chat_history(&chat, &state, s);
            stack.set_visible_child_name("chat");
        });
    }
    {
        let state = state.clone();
        let chat = chat.clone();
        let chat_list = sidebar.chat_list.downgrade();
        let composer = composer.clone_parts();
        let stack = stack.clone();
        let s = s;
        sidebar.new_chat_button.connect_clicked(move |_| {
            let Some(project) = state.borrow().active_project.clone() else { return; };
            let id = glib::uuid_string_random().to_string();
            let entry = LogEntry {
                kind: "conversation".into(),
                created_at: now_ts(),
                project: Some(project),
                task_id: None,
                conversation_id: Some(id.clone()),
                run_id: None,
                payload: serde_json::Value::Null,
            };
            if let Err(err) = append_history(&entry) {
                chat.append_message("error", &err.to_string());
                return;
            }
            state.borrow_mut().conversation_id = Some(id);
            composer.clear();
            if let Some(chat_list) = chat_list.upgrade() {
                refresh_conversations(&chat_list, &state, s, &chat);
            }
            load_chat_history(&chat, &state, s);
            stack.set_visible_child_name("chat");
        });
    }

    {
        let window = window.clone();
        let state = state.clone();
        let run_state = run_state.clone();
        let chat = chat.clone();
        let s = s;
        composer.attach_button.connect_clicked(move |_| {
            if run_state.borrow().running {
                chat.append_message("system", &crate::i18n::t(s, "chat-run-already-running"));
                return;
            }
            choose_chat_attachment(&window, &state, &chat, s);
        });
    }

    // Wire send.
    {
        let state = state.clone();
        let run_state = run_state.clone();
        let sidebar_root = sidebar.root.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        let status = status_label.clone();
        let s2 = s;
        composer.send_button.connect_clicked(move |_| {
            let text = composer_c.text();
            let text = text.trim().to_string();
            if text.is_empty() { return; }
            composer_c.clear();
            handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone(), s2, &sidebar_root);
        });
    }

    // Enter sends, Shift+Enter inserts newline.
    {
        let state = state.clone();
        let run_state = run_state.clone();
        let sidebar_root = sidebar.root.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        let status = status_label.clone();
        let s2 = s;
        let controller = gtk4::EventControllerKey::new();
        controller.connect_key_pressed(move |_, key, _, modifiers| {
            let is_enter = matches!(key, gtk4::gdk::Key::Return | gtk4::gdk::Key::KP_Enter);
            let shift = modifiers.contains(gtk4::gdk::ModifierType::SHIFT_MASK);
            if is_enter && !shift {
                let text = composer_c.text();
                let text = text.trim().to_string();
                if !text.is_empty() {
                    composer_c.clear();
                    handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone(), s2, &sidebar_root);
                }
                return glib::Propagation::Stop;
            }
            glib::Propagation::Proceed
        });
        composer.text_view.add_controller(controller);
    }

    {
        let window_c = window.clone();
        let project_state = state.clone();
        let action = gtk4::gio::SimpleAction::new("graph-view", None);
        action.connect_activate(move |_, _| {
            let context = project_state.borrow();
            let editor = ui::graph_view::GraphEditor::new(context.lang);
            let view = editor.view.clone();
            let node_menu = gtk4::ComboBoxText::new();
            let project = context.active_project.clone();
            if let Some(project) = project.as_deref() {
                use crate::services::project_settings::{self, ProviderMode};
                let saved = project_settings::load_project_settings(project);
                view.set_graph(ui::project_providers::with_role_entries(saved.routing_graph));
                for (id, (label, _, _)) in ui::project_providers::catalog_providers(project) {
                    if saved.provider_modes.get(&id) == Some(&ProviderMode::Node) {
                        let role = saved.provider_roles.get(&id).copied().unwrap_or_default();
                        node_menu.append(Some(&id), &format!("{} · {label}", role.label()));
                    }
                }
            }
            let t = crate::i18n::I18n::new(context.lang);
            let add = gtk4::Button::with_label(&t.text("ui-project-add-provider-node"));
            node_menu.set_active(Some(0));
            add.set_sensitive(node_menu.active_id().is_some());
            let picker = node_menu.clone();
            let graph_view = view.clone();
            add.connect_clicked(move |_| {
                use crate::domain::graph::{Node, Port, PortSide};
                let Some(id) = picker.active_id() else { return; };
                let mut graph = graph_view.graph();
                if graph.nodes.iter().any(|node| node.id == id) { return; }
                let title = picker.active_text().unwrap_or_default().to_string();
                let ports = [PortSide::In, PortSide::Out].into_iter().map(|side| Port {
                    id: format!("{id}:{side:?}"), side, label: format!("{side:?}"), kind: "provider".into(),
                }).collect();
                let y = 40.0 + graph.nodes.iter().filter(|node| !node.id.starts_with("role:")).count() as f64 * 112.0;
                graph.nodes.push(Node { id: id.to_string(), title, ports, x: 300.0, y });
                graph_view.widget.set_content_height((y as i32 + 140).max(700));
                graph_view.set_graph(graph);
            });
            view.widget.set_content_width(1000);
            view.widget.set_content_height(700);

            let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
            let header = adw::HeaderBar::new();
            content.append(&header);
            let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
            toolbar.append(&node_menu);
            toolbar.append(&add);
            let save = gtk4::Button::with_label(&t.text("ui-graph-save-routing"));
            let feedback = gtk4::Label::builder().wrap(true).xalign(0.0).build();
            save.set_sensitive(project.is_some());
            let save_view = view.clone();
            let save_feedback = feedback.clone();
            let lang = context.lang;
            save.connect_clicked(move |_| {
                let Some(project) = project.as_deref() else { return };
                let mut settings = crate::services::project_settings::load_project_settings(project);
                settings.routing_graph = save_view.graph();
                let result = ui::project_providers::graph_chains(&settings).map(|_| ())
                    .and_then(|_| crate::services::project_settings::save_project_settings(&settings)
                        .map_err(|error| error.to_string()));
                match result {
                    Ok(()) => save_feedback.set_label(&crate::i18n::t(lang, "ui-graph-routing-saved")),
                    Err(error) => save_feedback.set_label(&error),
                }
            });
            toolbar.append(&save);
            content.append(&toolbar);
            content.append(&feedback);
            content.append(&editor.root);
            let win = adw::Window::builder()
                .transient_for(&window_c)
                .title(t.text("menu-graph"))
                .default_width(1000)
                .default_height(700)
                .content(&content)
                .build();
            win.present();
        });
        window.add_action(&action);
    }

    {
        let parent = window.downgrade();
        let state = state.clone();
        let action = gtk4::gio::SimpleAction::new("node-pool", None);
        action.connect_activate(move |_, _| {
            if let Some(parent) = parent.upgrade() {
                let state = state.borrow();
                ui::node_pool::open(&parent, state.active_project.as_deref(), state.lang);
            }
        });
        window.add_action(&action);
    }

    window.set_content(Some(&root_stack));
    window.present();
}


fn rebuild_project_settings_page(
    holder: &gtk4::Box,
    project: Option<String>,
    _state: SharedState,
    status: gtk4::Label,
    stack: gtk4::Stack,
    lang: Lang,
) {
    while let Some(child) = holder.first_child() {
        holder.remove(&child);
    }

    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_top(20);
    page.set_margin_bottom(20);
    page.set_margin_start(20);
    page.set_margin_end(20);

    let t = crate::i18n::I18n::new(lang);
    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder()
        .label(&t.text("ui-project-settings-title"))
        .halign(gtk4::Align::Start)
        .hexpand(true)
        .css_classes(["title-2"])
        .build();
    top.append(&title);
    let back = gtk4::Button::with_label(&t.text("common-close"));
    {
        let stack = stack.clone();
        back.connect_clicked(move |_| stack.set_visible_child_name("chat"));
    }
    top.append(&back);
    top.set_margin_start(20);
    top.set_margin_end(20);
    top.set_margin_top(12);
    holder.append(&top);

    let Some(project_path) = project else {
        let msg = gtk4::Label::builder()
            .label(&t.text("ui-project-settings-select-first"))
            .halign(gtk4::Align::Start)
            .wrap(true)
            .build();
        page.append(&msg);
        holder.append(&page);
        return;
    };

    let cfg = std::rc::Rc::new(std::cell::RefCell::new(
        crate::services::project_settings::load_project_settings(&project_path),
    ));
    let cfg_init = cfg.borrow().clone();

    let hint = gtk4::Label::builder()
        .label(&t.text("ui-project-settings-hint"))
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&hint);

    // Identity
    let id_title = gtk4::Label::builder().label(&t.text("ui-project-settings-identity")).halign(gtk4::Align::Start).css_classes(["heading"]).build();
    page.append(&id_title);
    let name_entry = gtk4::Entry::builder().text(&cfg_init.name).placeholder_text(&t.text("ui-project-settings-name-placeholder")).build();
    page.append(&ui::settings_row(&t.text("ui-project-settings-name-placeholder"), &name_entry));
    let path_entry = gtk4::Entry::builder().text(&cfg_init.path).placeholder_text(&t.text("ui-project-settings-path-placeholder")).build();
    path_entry.set_editable(false);
    page.append(&ui::settings_row(&t.text("ui-project-settings-path-placeholder"), &path_entry));
    let notes = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    notes.buffer().set_text(&cfg_init.notes);
    let notes_scroll = gtk4::ScrolledWindow::builder().min_content_height(80).child(&notes).build();
    let notes_label = t.text("ui-project-settings-notes");
    notes.update_property(&[gtk4::accessible::Property::Label(&notes_label)]);
    page.append(&ui::settings_row(&notes_label, &notes_scroll));

    // Run defaults
    let run_title = gtk4::Label::builder().label(&t.text("ui-project-settings-run-defaults")).halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    page.append(&run_title);
    let dry_run = gtk4::CheckButton::with_label(&t.text("ui-project-settings-dry-run-default"));
    dry_run.set_active(cfg_init.dry_run_default);
    let no_branch = gtk4::CheckButton::with_label(&t.text("ui-project-settings-no-branch"));
    no_branch.set_active(cfg_init.no_branch_default);
    page.append(&dry_run);
    page.append(&no_branch);

    let core_cfg = gtk4::Entry::builder().text(&cfg_init.core_config_path).placeholder_text(&t.text("ui-project-settings-core-config-placeholder")).build();
    page.append(&ui::settings_row(&t.text("ui-project-settings-core-config"), &core_cfg));
    let db_label = t.text("ui-project-routing-db");
    let routing_db = gtk4::ComboBoxText::new();
    routing_db.append(Some("inherit"), &t.text("ui-project-routing-db-inherit"));
    routing_db.append(Some("auto"), &t.text("ui-project-routing-db-auto"));
    routing_db.append(Some("off"), &t.text("ui-project-routing-db-off"));
    routing_db.append(Some("custom"), &t.text("ui-project-routing-db-custom"));
    routing_db.set_active_id(Some(match cfg_init.routing_state_db.as_str() {
        "auto" => "auto",
        "off" => "off",
        "" => "inherit",
        _ => "custom",
    }));
    page.append(&ui::settings_row(&db_label, &routing_db));
    let routing_db_path = gtk4::Entry::new();
    let path_label = t.text("ui-project-routing-db-path");
    routing_db_path.set_placeholder_text(Some(&path_label));
    let routing_path_row = ui::settings_row(&path_label, &routing_db_path);
    if routing_db.active_id().as_deref() == Some("custom") {
        routing_db_path.set_text(&cfg_init.routing_state_db);
    }
    routing_path_row.set_visible(routing_db.active_id().as_deref() == Some("custom"));
    let path_input = routing_path_row.downgrade();
    routing_db.connect_changed(move |combo| {
        if let Some(input) = path_input.upgrade() {
            input.set_visible(combo.active_id().as_deref() == Some("custom"));
        }
    });
    page.append(&routing_path_row);

    let lan_label = t.text("ui-project-lan-allowlist");
    let lan_allowlist_entry = gtk4::Entry::builder()
        .text(&cfg_init.lan_allowlist)
        .placeholder_text(&t.text("ui-project-lan-allowlist-placeholder"))
        .build();
    page.append(&ui::settings_row(&lan_label, &lan_allowlist_entry));

    let tool_loop_cb = gtk4::CheckButton::with_label(&t.text("ui-project-tool-loop"));
    tool_loop_cb.set_active(cfg_init.tool_loop_default);
    let hot_reload_cb = gtk4::CheckButton::with_label(&t.text("ui-project-hot-reload"));
    hot_reload_cb.set_active(cfg_init.hot_reload);
    let rate_limits_cb = gtk4::CheckButton::with_label(&t.text("ui-project-rate-limits"));
    rate_limits_cb.set_active(cfg_init.rate_limits_enabled);
    page.append(&tool_loop_cb);
    page.append(&hot_reload_cb);
    page.append(&rate_limits_cb);

    let auto_sync_label = t.text("ui-project-auto-sync-models");
    let auto_sync = gtk4::ComboBoxText::new();
    auto_sync.append(Some("off"), &t.text("ui-project-auto-sync-off"));
    auto_sync.append(Some("suggest"), &t.text("ui-project-auto-sync-suggest"));
    auto_sync.append(Some("apply"), &t.text("ui-project-auto-sync-apply"));
    auto_sync.set_active_id(Some(match cfg_init.auto_sync_models.as_str() { "suggest" => "suggest", "apply" => "apply", _ => "off" }));
    page.append(&ui::settings_row(&auto_sync_label, &auto_sync));

    let role_page = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(12).margin_top(20).margin_bottom(20).margin_start(20).margin_end(20).build();
    let collect_provider_modes = ui::project_providers::append_choices(&role_page, &project_path, &cfg_init, lang);

    use crate::services::{project_settings, router_drafts, settings};
    let address_editor = gtk4::Expander::new(Some(&t.text("ui-project-provider-addresses")));
    let address_content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    let address_help = gtk4::Label::builder()
        .label(t.text("ui-project-provider-addresses-help"))
        .wrap(true)
        .xalign(0.0)
        .build();
    address_content.append(&address_help);
    let address_rows = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let rows = Rc::new(RefCell::new(std::collections::BTreeMap::<String, [gtk4::Entry; 4]>::new()));
    let catalog_dir = settings::default_settings_file()
        .and_then(|path| settings::load_settings(&path).provider_catalog_dir
            .map(|dir| settings::resolve_catalog_dir(&path, &dir)))
        .unwrap_or_else(|| router_drafts::catalog_directory(std::path::Path::new(&project_path)));
    let mut providers = std::collections::BTreeMap::new();
    for dir in [Some(catalog_dir), router_drafts::ui_drafts_dir()].into_iter().flatten() {
        for entry in router_drafts::list_directory(&dir).unwrap_or_default() {
            let Ok((form, value)) = router_drafts::load_form(&entry.path) else { continue; };
            if form.id.is_empty() || form.tier == "local" { continue; }
            let mut fields = [false; 4];
            for key in ["base_url", "base_url_template", "models_addr", "openai_base_url", "native_base_url"] {
                if let Some(url) = value.get("provider").and_then(|p| p.get(key)).and_then(toml::Value::as_str) {
                    for (needed, found) in fields.iter_mut().zip(project_settings::required_address_fields(url)) {
                        *needed |= found;
                    }
                }
            }
            if let Some((_, _, previous)) = providers.get(&form.id) {
                for (needed, existing) in fields.iter_mut().zip(*previous) {
                    *needed |= existing;
                }
            }
            let tiers: Vec<_> = std::iter::once(form.tier.as_str())
                .chain(form.tiers.iter().map(|tier| tier.label.as_str()))
                .map(|tier| tier.trim().to_ascii_lowercase())
                .collect();
            let has = |labels: &[&str]| tiers.iter().any(|tier| labels.contains(&tier.as_str()));
            let combined = has(&["free_and_pay_as_you_go"]);
            let free = combined || has(&["free"]);
            let payg = combined || has(&["pay_as_you_go"]);
            let filters = [
                free,
                payg || has(&["paid", "developer", "subscription"]),
                has(&["trial"]),
                payg,
                free && payg,
            ];
            let label = if form.name.is_empty() { form.id.clone() } else { format!("{} ({})", form.name, form.id) };
            providers.insert(form.id, (label, filters, fields));
        }
    }
    let providers = Rc::new(providers);
    let append_address = {
        let address_rows = address_rows.clone();
        let rows = rows.clone();
        let providers = providers.clone();
        move |id: &str, address: &project_settings::ProviderAddress| {
            if rows.borrow().contains_key(id) { return; }
            let group = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
            let name = providers.get(id).map(|p| p.0.as_str()).unwrap_or(id);
            group.append(&gtk4::Label::builder().label(name).xalign(0.0).css_classes(["heading"]).build());
            let fields = providers.get(id).map(|p| p.2).unwrap_or([true; 4]);
            let values = [&address.resource_name, &address.account_id, &address.workspace_id, &address.region];
            let entries = std::array::from_fn(|index| {
                let key = project_settings::ADDRESS_FIELDS[index];
                let display = crate::i18n::t(lang, key);
                let entry = gtk4::Entry::builder().text(values[index]).build();
                let hint = crate::i18n::t(lang, ["ui-project-resource-hint", "ui-project-account-hint",
                    "ui-project-workspace-hint", "ui-project-region-hint"][index]);
                entry.set_tooltip_text(Some(&hint));
                entry.update_property(&[gtk4::accessible::Property::Label(&display),
                    gtk4::accessible::Property::Description(&hint)]);
                if fields[index] {
                    group.append(&ui::settings_row(&display, &entry));
                }
                entry
            });
            let remove = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove"));
            let weak_group = group.downgrade();
            let weak_rows = Rc::downgrade(&rows);
            let id = id.to_owned();
            let removed_id = id.clone();
            remove.connect_clicked(move |_| {
                if let Some(rows) = weak_rows.upgrade() {
                    rows.borrow_mut().remove(&removed_id);
                }
                if let Some(group) = weak_group.upgrade() {
                    if let Some(parent) = group.parent().and_downcast::<gtk4::Box>() {
                        parent.remove(&group);
                    }
                }
            });
            group.append(&remove);
            address_rows.append(&group);
            rows.borrow_mut().insert(id, entries);
        }
    };
    for (id, address) in &cfg_init.provider_addresses {
        append_address(id, address);
    }
    let tier_filter = gtk4::DropDown::from_strings(&[
        &t.text("ui-project-provider-all"), &t.text("ui-router-default-tier-free"),
        &t.text("ui-router-default-tier-paid"),
        &t.text("ui-router-default-tier-trial"),
        &t.text("ui-router-default-tier-payg"),
        &t.text("ui-router-default-tier-free-payg"),
    ]);
    tier_filter.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-project-provider-filter"))]);
    let picker = gtk4::DropDown::from_strings(&[]);
    picker.set_expression(Some(gtk4::PropertyExpression::new(
        gtk4::StringObject::static_type(), None::<gtk4::Expression>, "string",
    )));
    picker.set_enable_search(true);
    picker.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-project-provider-id"))]);
    let add_address = gtk4::Button::with_label(&t.text("ui-project-provider-add"));
    let ids = Rc::new(RefCell::new(Vec::new()));
    let refresh_picker = {
        let ids = ids.clone();
        let providers = providers.clone();
        let picker = picker.clone();
        let add_address = add_address.clone();
        move |filter: u32| {
            let options: Vec<_> = providers.iter().filter(|(_, (_, tiers, fields))| {
                fields.iter().any(|needed| *needed) && match filter {
                    0 => true,
                    index => tiers.get(index as usize - 1).copied().unwrap_or(false),
                }
            }).collect();
            let labels: Vec<_> = options.iter().map(|(_, (label, _, _))| label.as_str()).collect();
            *ids.borrow_mut() = options.iter().map(|(id, _)| (*id).clone()).collect();
            picker.set_model(Some(&gtk4::StringList::new(&labels)));
            add_address.set_sensitive(!labels.is_empty());
        }
    };
    refresh_picker(0);
    tier_filter.connect_selected_notify(move |filter| refresh_picker(filter.selected()));
    {
        let picker = picker.clone();
        add_address.connect_clicked(move |_| {
            if let Some(id) = ids.borrow().get(picker.selected() as usize) {
                append_address(id, &Default::default());
            }
        });
    }
    address_content.append(&ui::settings_row(&t.text("ui-project-provider-filter"), &tier_filter));
    address_content.append(&ui::settings_row(&t.text("ui-project-provider-id"), &picker));
    add_address.set_halign(gtk4::Align::End);
    address_content.append(&add_address);
    address_content.append(&address_rows);
    address_editor.set_child(Some(&address_content));
    page.append(&address_editor);

    let gi_content = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(12).margin_top(12).margin_bottom(12).margin_start(12).margin_end(12)
        .build();
    let gi_card = gtk4::Frame::builder().child(&gi_content).css_classes(["card"]).build();
    gi_content.append(&gtk4::Label::builder().label(t.text("ui-gitignore-title"))
        .xalign(0.0).css_classes(["heading"]).build());
    let gi_hint = gtk4::Label::builder()
        .label(&crate::i18n::t(lang, "ui-gitignore-hint"))
        .halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    gi_content.append(&gi_hint);
    let gi_list = gtk4::FlowBox::builder()
        .selection_mode(gtk4::SelectionMode::None)
        .column_spacing(6)
        .row_spacing(6)
        .max_children_per_line(24)
        .build();
    gi_content.append(&gi_list);
    let gi_patterns: std::rc::Rc<std::cell::RefCell<Vec<String>>> = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
    let gi_status = gtk4::Label::builder().label("").halign(gtk4::Align::Start).css_classes(["dim-label"]).build();

    type RebuildFn = std::rc::Rc<dyn Fn()>;
    let rebuild_gitignore_rows: std::rc::Rc<std::cell::RefCell<Option<RebuildFn>>> = std::rc::Rc::new(std::cell::RefCell::new(None));
    {
        let gi_list = gi_list.clone();
        let gi_patterns = gi_patterns.clone();
        let rebuild_holder = Rc::downgrade(&rebuild_gitignore_rows);
        let rebuild: RebuildFn = std::rc::Rc::new(move || {
            while let Some(child) = gi_list.first_child() { gi_list.remove(&child); }
            let patterns = gi_patterns.borrow().clone();
            for (idx, pat) in patterns.iter().enumerate() {
                if matches!(pat.as_str(), "# Generated/managed by Forgepath scaffold" | "# Forgepath scaffold") {
                    continue;
                }
                let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 4);
                row.add_css_class("card");
                row.set_halign(gtk4::Align::Start);
                let blank = crate::i18n::t(lang, "ui-gitignore-blank");
                let display = if pat.is_empty() { blank.as_str() } else { pat.as_str() };
                let label = gtk4::Label::builder().label(display).margin_start(8)
                    .max_width_chars(40).ellipsize(gtk4::pango::EllipsizeMode::End)
                    .selectable(true).build();
                label.add_css_class("monospace");
                label.set_tooltip_text(Some(display));
                let remove = gtk4::Button::from_icon_name("window-close-symbolic");
                remove.add_css_class("flat");
                remove.add_css_class("circular");
                let remove_label = format!("{} {}", crate::i18n::t(lang, "ui-gitignore-remove"), display);
                remove.set_tooltip_text(Some(&remove_label));
                remove.update_property(&[gtk4::accessible::Property::Label(&remove_label)]);
                let gi_patterns_c = gi_patterns.clone();
                let rebuild_holder_c = rebuild_holder.clone();
                remove.connect_clicked(move |_| {
                    let mut p = gi_patterns_c.borrow_mut();
                    if idx < p.len() { p.remove(idx); }
                    drop(p);
                    if let Some(holder) = rebuild_holder_c.upgrade() {
                        if let Some(rebuild) = holder.borrow().as_ref() { rebuild(); }
                    }
                });
                row.append(&label);
                row.append(&remove);
                gi_list.insert(&row, -1);
            }
        });
        *rebuild_gitignore_rows.borrow_mut() = Some(rebuild);
    }

    let gi_path = std::path::Path::new(&project_path).join(".gitignore");
    let read_gitignore = move || match std::fs::read_to_string(&gi_path) {
        Ok(content) => Ok(Some(content)),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    };
    let initial = read_gitignore();
    let can_save = initial.is_ok();
    if let Err(error) = &initial {
        gi_status.set_label(&crate::i18n::tf(lang, "ui-gitignore-read-failed", &[("error", &error.to_string())]));
    }
    let snapshot = Rc::new(RefCell::new(initial.ok().flatten()));
    if let Some(content) = snapshot.borrow().as_ref() {
        *gi_patterns.borrow_mut() = content.lines().map(str::to_owned).collect();
    }
    if let Some(rebuild) = rebuild_gitignore_rows.borrow().as_ref() { rebuild(); }

    let gi_entry = gtk4::TextView::builder().monospace(true).wrap_mode(gtk4::WrapMode::WordChar).build();
    let input_label = crate::i18n::t(lang, "ui-gitignore-add-placeholder");
    gi_entry.update_property(&[gtk4::accessible::Property::Label(&input_label)]);
    gi_entry.set_left_margin(8);
    gi_entry.set_right_margin(8);
    gi_entry.set_top_margin(6);
    gi_entry.set_bottom_margin(6);
    let input = gtk4::ScrolledWindow::builder().min_content_height(72)
        .has_frame(true).hexpand(true).child(&gi_entry).build();
    let gi_add = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-gitignore-add"));
    gi_add.set_valign(gtk4::Align::End);
    let gi_add_row = ui::settings_row(&input_label, &input);
    gi_add_row.append(&gi_add);
    gi_content.append(&gi_add_row);

    let gi_actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let gi_save = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-gitignore-save"));
    gi_save.set_sensitive(can_save);
    gi_status.set_accessible_role(gtk4::AccessibleRole::Status);
    gi_save.add_css_class("suggested-action");
    let profiles = crate::services::scaffold::PROFILES;
    let gi_profile = gtk4::DropDown::from_strings(&profiles);
    let profile_label = t.text("ui-gitignore-profile");
    gi_profile.update_property(&[gtk4::accessible::Property::Label(&profile_label)]);
    gi_profile.set_selected(profiles.iter().position(|name| *name == cfg_init.structure.profile).unwrap_or(4) as u32);
    let gi_defaults = gtk4::Button::with_label(&t.text("ui-gitignore-add-defaults"));
    gi_defaults.set_sensitive(profiles.get(gi_profile.selected() as usize).is_some());
    let weak_defaults = gi_defaults.downgrade();
    gi_profile.connect_selected_notify(move |picker| {
        if let Some(button) = weak_defaults.upgrade() {
            button.set_sensitive(profiles.get(picker.selected() as usize).is_some());
        }
    });
    let profile_row = ui::settings_row(&profile_label, &gi_profile);
    profile_row.append(&gi_defaults);
    let structure = gtk4::Expander::new(Some(&t.text("ui-project-structure")));
    let structure_content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    structure_content.append(&profile_row);
    let folders = gtk4::FlowBox::builder().selection_mode(gtk4::SelectionMode::None)
        .column_spacing(6).row_spacing(6).max_children_per_line(24).build();
    structure_content.append(&folders);
    let refresh_folders = {
        let project_path = project_path.clone();
        let folders = folders.clone();
        move |selection: u32| {
            while let Some(child) = folders.first_child() {
                folders.remove(&child);
            }
            let Some(profile) = profiles.get(selection as usize) else { return; };
            let mut paths = crate::services::scaffold::profile_directories(profile);
            for path in crate::services::project_settings::load_project_settings(&project_path).structure_folders {
                if !paths.contains(&path) {
                    paths.push(path);
                }
            }
            if paths.is_empty() {
                folders.insert(&gtk4::Label::new(Some(&crate::i18n::t(lang, "ui-project-folders-empty"))), -1);
            }
            for path in paths {
                let exists = std::path::Path::new(&project_path).join(&path).is_dir();
                let key = if exists { "ui-project-folder-present" } else { "ui-project-folder-missing" };
                let text = crate::i18n::tf(lang, key, &[("path", &path)]);
                let tag = gtk4::Label::builder().label(&text).wrap(true)
                    .margin_top(4).margin_bottom(4).margin_start(8).margin_end(8)
                    .css_classes(["card"]).build();
                folders.insert(&tag, -1);
            }
        }
    };
    refresh_folders(gi_profile.selected());
    {
        let refresh_folders = refresh_folders.clone();
        gi_profile.connect_selected_notify(move |picker| refresh_folders(picker.selected()));
    }
    let create_structure = gtk4::Button::with_label(&t.text("ui-project-create-structure"));
    create_structure.set_halign(gtk4::Align::Start);
    let structure_status = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    structure_status.set_accessible_role(gtk4::AccessibleRole::Status);
    {
        let profile_picker = gi_profile.clone();
        let project_path = project_path.clone();
        let status = structure_status.clone();
        let snapshot = snapshot.clone();
        let patterns = gi_patterns.clone();
        let rebuild = rebuild_gitignore_rows.clone();
        let read = read_gitignore.clone();
        let gitignore_status = gi_status.clone();
        let refresh_folders = refresh_folders.clone();
        create_structure.connect_clicked(move |_| {
            let Some(profile) = profiles.get(profile_picker.selected() as usize) else { return; };
            let settings = crate::services::settings::ScaffoldSettings {
                profile: (*profile).to_owned(),
                ..Default::default()
            };
            let plan = crate::services::scaffold::plan(&project_path, &settings);
            let created = crate::services::scaffold::create_missing_in(&project_path, &plan);
            refresh_folders(profile_picker.selected());
            if !plan.gitignore_missing.is_empty() {
                let unchanged = can_save && read().ok().as_ref() == Some(&*snapshot.borrow())
                    && patterns.borrow().iter().map(String::as_str).eq(
                        snapshot.borrow().as_deref().unwrap_or_default().lines()
                    );
                let key = if !unchanged {
                    "ui-gitignore-structure-pending"
                } else if crate::services::scaffold::apply_gitignore(&plan) {
                    if let Ok(Some(content)) = read() {
                        *patterns.borrow_mut() = content.lines().map(str::to_owned).collect();
                        *snapshot.borrow_mut() = Some(content);
                        if let Some(rebuild) = rebuild.borrow().as_ref() { rebuild(); }
                    }
                    "ui-gitignore-saved"
                } else {
                    "ui-gitignore-save-failed"
                };
                gitignore_status.set_label(&crate::i18n::t(lang, key));
                if key != "ui-gitignore-saved" {
                    status.set_label(&crate::i18n::t(lang, key));
                    return;
                }
            }
            let failed: Vec<_> = plan.missing.iter().filter(|path| !created.contains(path))
                .map(String::as_str).collect();
            let message = if !failed.is_empty() {
                crate::i18n::tf(lang, "ui-project-create-structure-failed", &[("paths", &failed.join(", "))])
            } else if created.is_empty() {
                crate::i18n::t(lang, "ui-project-create-structure-ready")
            } else {
                crate::i18n::tf(lang, "ui-project-create-structure-done", &[("paths", &created.join(", "))])
            };
            status.set_label(&message);
        });
    }
    structure_content.append(&create_structure);
    structure_content.append(&structure_status);
    let folder_label = t.text("ui-project-add-folders-hint");
    let folder_input = gtk4::TextView::builder().monospace(true).build();
    folder_input.update_property(&[gtk4::accessible::Property::Label(&folder_label)]);
    let folder_scroll = gtk4::ScrolledWindow::builder().min_content_height(72)
        .has_frame(true).child(&folder_input).build();
    let folder_input_row = ui::settings_row(&folder_label, &folder_scroll);
    let add_folders = gtk4::Button::with_label(&t.text("ui-gitignore-add"));
    add_folders.set_valign(gtk4::Align::End);
    folder_input_row.append(&add_folders);
    structure_content.append(&folder_input_row);
    {
        let project_path = project_path.clone();
        let profile = gi_profile.clone();
        let status = structure_status.clone();
        add_folders.connect_clicked(move |_| {
            let buffer = folder_input.buffer();
            let text = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
            let mut current = crate::services::project_settings::load_project_settings(&project_path);
            let mut failures = Vec::new();
            for path in text.lines().map(str::trim).filter(|path| !path.is_empty()) {
                match crate::services::scaffold::create_project_folder(std::path::Path::new(&project_path), path) {
                    Ok(()) => {
                        if !current.structure_folders.iter().any(|saved| saved == path) {
                            current.structure_folders.push(path.to_owned());
                        }
                    }
                    Err(error) => failures.push(format!("{path}: {error}")),
                }
            }
            if let Err(error) = crate::services::project_settings::save_project_settings(&current) {
                status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &error.to_string())]));
                return;
            }
            refresh_folders(profile.selected());
            if failures.is_empty() {
                buffer.set_text("");
                status.set_label(&crate::i18n::t(lang, "ui-project-settings-saved"));
            } else {
                status.set_label(&crate::i18n::tf(lang, "ui-project-create-structure-failed", &[("paths", &failures.join(", "))]));
            }
        });
    }
    structure_content.append(&gi_card);
    structure.set_child(Some(&structure_content));
    page.append(&structure);

    gi_actions.append(&gi_save);
    gi_actions.append(&gi_status);
    gi_content.append(&gi_actions);

    let persist_gitignore = {
        let project_path_c2 = project_path.clone();
        let snapshot = snapshot.clone();
        let gi_status_c = gi_status.clone();
        move |patterns: &[String]| -> bool {
            if !can_save { return false; }
            let gi_path = std::path::Path::new(&project_path_c2).join(".gitignore");
            match read_gitignore() {
                Ok(current) if current == *snapshot.borrow() => {}
                Ok(_) => {
                    gi_status_c.set_label(&crate::i18n::t(lang, "ui-gitignore-conflict"));
                    return false;
                }
                Err(error) => {
                    gi_status_c.set_label(&crate::i18n::tf(lang, "ui-gitignore-read-failed", &[("error", &error.to_string())]));
                    return false;
                }
            }
            let original = snapshot.borrow();
            let separator = if original.as_deref().is_some_and(|text| text.contains("\r\n")) { "\r\n" } else { "\n" };
            let mut content = patterns.join(separator);
            if !patterns.is_empty() && original.as_deref().is_none_or(|text| text.is_empty() || text.ends_with('\n')) {
                content.push_str(separator);
            }
            drop(original);
            match std::fs::write(&gi_path, &content) {
                Ok(()) => {
                    *snapshot.borrow_mut() = Some(content);
                    gi_status_c.set_label(&crate::i18n::t(lang, "ui-gitignore-saved"));
                    true
                }
                Err(e) => {
                    gi_status_c.set_label(&format!("{}: {e}", crate::i18n::t(lang, "ui-gitignore-save-failed")));
                    false
                }
            }
        }
    };


    let append_gitignore = {
        let snapshot = snapshot.clone();
        let patterns = gi_patterns.clone();
        let rebuild = rebuild_gitignore_rows.clone();
        let persist = persist_gitignore.clone();
        move |additions: Vec<String>| {
            if additions.is_empty() {
                return true;
            }
            let mut stored: Vec<_> = snapshot.borrow().as_deref().unwrap_or_default()
                .lines().map(str::to_owned).collect();
            stored.extend(additions.iter().cloned());
            if !persist(&stored) {
                return false;
            }
            patterns.borrow_mut().extend(additions);
            if let Some(rebuild) = rebuild.borrow().as_ref() { rebuild(); }
            true
        }
    };
    {
        let patterns = gi_patterns.clone();
        gi_save.connect_clicked(move |_| { persist_gitignore(&patterns.borrow()); });
    }
    {
        let append = append_gitignore.clone();
        gi_add.connect_clicked(move |_| {
            let buffer = gi_entry.buffer();
            let text = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
            if append(text.lines().map(str::to_owned).collect()) {
                buffer.set_text("");
            }
        });
    }
    {
        let patterns = gi_patterns.clone();
        let gi_profile = gi_profile.clone();
        gi_defaults.connect_clicked(move |_| {
            let Some(profile) = profiles.get(gi_profile.selected() as usize) else { return; };
            let defaults = crate::services::scaffold::gitignore_lines(profile).into_iter()
                .filter(|pattern| !patterns.borrow().contains(pattern)).collect();
            append_gitignore(defaults);
        });
    }



    // Security-sensitive settings tab
    let security_page = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(12).margin_top(20).margin_bottom(20).margin_start(20).margin_end(20).build();
    let sec_title = gtk4::Label::builder().label(&t.text("ui-project-security-title")).halign(gtk4::Align::Start).css_classes(["heading"]).build();
    security_page.append(&sec_title);
    let sec_hint = gtk4::Label::builder().label(&t.text("ui-project-security-hint")).halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    security_page.append(&sec_hint);

    let guard_label = t.text("ui-project-prompt-guard");
    let guard_mode = gtk4::ComboBoxText::new();
    for (id, label) in [
        ("inherit", "ui-project-prompt-guard-inherit"),
        ("on", "ui-project-prompt-guard-on"),
        ("off", "ui-project-prompt-guard-off"),
    ] {
        guard_mode.append(Some(id), &t.text(label));
    }
    guard_mode.set_active_id(Some(match cfg_init.prompt_guard_enabled {
        Some(true) => "on",
        Some(false) => "off",
        None => "inherit",
    }));
    security_page.append(&ui::settings_row(&guard_label, &guard_mode));

    let guard_model_label = t.text("ui-project-prompt-guard-model");
    let guard_model = gtk4::Entry::builder().text(&cfg_init.prompt_guard_model_path).build();
    let guard_model_row = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    guard_model_row.append(&ui::settings_row(&guard_model_label, &guard_model));
    let guard_download = gtk4::Button::with_label(&t.text("prompt-guard-models-title"));
    guard_download.set_halign(gtk4::Align::End);
    guard_download.connect_clicked({
        let model = guard_model.downgrade();
        move |button| {
            let Some(parent) = button.root().and_then(|root| root.downcast::<gtk4::Window>().ok()) else { return };
            if let Some(model) = model.upgrade() {
                ui::prompt_guard_models::present(&parent, lang, &model);
            }
        }
    });
    guard_model_row.append(&guard_download);
    guard_model_row.append(&gtk4::Label::builder()
        .label(t.text("ui-project-prompt-guard-help"))
        .wrap(true)
        .xalign(0.0)
        .build());
    let guard_web_label = t.text("ui-project-prompt-guard-web");
    let guard_web_mode = gtk4::ComboBoxText::new();
    guard_web_mode.set_widget_name("prompt-guard-web-mode");
    guard_web_mode.append(Some("warn"), &t.text("ui-project-prompt-guard-web-warn"));
    guard_web_mode.append(Some("filter"), &t.text("ui-project-prompt-guard-web-filter"));
    guard_web_mode.set_active_id(Some(if cfg_init.prompt_guard_filter_web { "filter" } else { "warn" }));
    guard_model_row.append(&ui::settings_row(&guard_web_label, &guard_web_mode));
    guard_model_row.set_visible(guard_mode.active_id().as_deref() == Some("on"));
    let model_row = guard_model_row.downgrade();
    guard_mode.connect_changed(move |combo| {
        if let Some(row) = model_row.upgrade() {
            row.set_visible(combo.active_id().as_deref() == Some("on"));
        }
    });
    security_page.append(&guard_model_row);

    let run_shell_enabled_cb = gtk4::CheckButton::with_label(&t.text("ui-project-run-shell-enabled"));
    run_shell_enabled_cb.set_active(cfg_init.run_shell_enabled);
    security_page.append(&run_shell_enabled_cb);

    let run_shell_mode = gtk4::ComboBoxText::new();
    run_shell_mode.append(Some("allowlist"), &t.text("ui-project-run-shell-mode-allowlist"));
    run_shell_mode.set_active_id(Some("allowlist"));
    run_shell_mode.set_sensitive(false); // only allowlist supported by core
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-mode"), &run_shell_mode));

    let run_shell_runner = gtk4::ComboBoxText::new();
    for id in ["local", "oci", "bwrap"] { run_shell_runner.append(Some(id), id); }
    run_shell_runner.set_active_id(Some(match cfg_init.run_shell_runner.as_str() { "oci" => "oci", "bwrap" => "bwrap", _ => "local" }));
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-runner"), &run_shell_runner));

    let sandbox_profile = gtk4::ComboBoxText::new();
    for (id, label) in [("off","off"),("ci","ci"),("always","always")] { sandbox_profile.append(Some(id), label); }
    sandbox_profile.set_active_id(Some(match cfg_init.run_shell_sandbox_profile.as_str() { "ci"=>"ci","always"=>"always",_=>"off" }));
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-sandbox-profile"), &sandbox_profile));

    let sandbox_runner = gtk4::ComboBoxText::new();
    for id in ["bwrap", "oci"] { sandbox_runner.append(Some(id), id); }
    sandbox_runner.set_active_id(Some(match cfg_init.run_shell_sandbox_runner.as_str() { "oci"=>"oci", _=>"bwrap" }));
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-sandbox-runner"), &sandbox_runner));

    let timeout_entry = gtk4::Entry::builder().text(if cfg_init.run_shell_timeout_max==0 { "".into() } else { cfg_init.run_shell_timeout_max.to_string() }).placeholder_text("300").build();
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-timeout"), &timeout_entry));

    let allowlist_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(6).bottom_margin(6).left_margin(6).right_margin(6).build();
    allowlist_view.buffer().set_text(&cfg_init.run_shell_allowlist);
    let allowlist_label = t.text("ui-project-run-shell-allowlist");
    allowlist_view.update_property(&[gtk4::accessible::Property::Label(&allowlist_label)]);
    let allowlist_scroll = gtk4::ScrolledWindow::builder()
        .min_content_height(70).has_frame(true).child(&allowlist_view).build();
    security_page.append(&ui::settings_row(&allowlist_label, &allowlist_scroll));

    let denylist_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(6).bottom_margin(6).left_margin(6).right_margin(6).build();
    denylist_view.buffer().set_text(&cfg_init.run_shell_denylist);
    let denylist_label = t.text("ui-project-run-shell-denylist");
    denylist_view.update_property(&[gtk4::accessible::Property::Label(&denylist_label)]);
    let denylist_scroll = gtk4::ScrolledWindow::builder()
        .min_content_height(50).has_frame(true).child(&denylist_view).build();
    security_page.append(&ui::settings_row(&denylist_label, &denylist_scroll));

    let env_allow_entry = gtk4::Entry::builder().text(&cfg_init.run_shell_env_allowlist).placeholder_text("PATH,HOME,LANG").build();
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-env-allowlist"), &env_allow_entry));

    // git_write
    let git_title = gtk4::Label::builder().label(&t.text("ui-project-git-write-title")).halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    security_page.append(&git_title);
    let git_write_enabled_cb = gtk4::CheckButton::with_label(&t.text("ui-project-git-write-enabled"));
    git_write_enabled_cb.set_active(cfg_init.git_write_enabled);
    let git_write_confirm_cb = gtk4::CheckButton::with_label(&t.text("ui-project-git-write-confirm"));
    git_write_confirm_cb.set_active(cfg_init.git_write_require_confirm);
    let git_write_clean_cb = gtk4::CheckButton::with_label(&t.text("ui-project-git-write-clean"));
    git_write_clean_cb.set_active(cfg_init.git_write_require_clean_checkout);
    security_page.append(&git_write_enabled_cb);
    security_page.append(&git_write_confirm_cb);
    security_page.append(&git_write_clean_cb);
    let protected_entry = gtk4::Entry::builder().text(&cfg_init.git_write_protected_branches).placeholder_text("main,master").build();
    security_page.append(&ui::settings_row(&t.text("ui-project-git-write-protected"), &protected_entry));

    // OCI/bwrap
    let oci_title = gtk4::Label::builder().label(&t.text("ui-project-oci-title")).halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    security_page.append(&oci_title);
    let oci_exec = gtk4::Entry::builder().text(&cfg_init.oci_executable).placeholder_text("docker").build();
    let oci_image = gtk4::Entry::builder().text(&cfg_init.oci_image).placeholder_text("python:3.12-slim").build();
    let oci_network = gtk4::Entry::builder().text(&cfg_init.oci_network).placeholder_text("none").build();
    let oci_ro = gtk4::CheckButton::with_label(&t.text("ui-project-oci-read-only-root"));
    oci_ro.set_active(cfg_init.oci_read_only_root);
    security_page.append(&ui::settings_row(&t.text("ui-project-oci-executable"), &oci_exec));
    security_page.append(&ui::settings_row(&t.text("ui-project-oci-image"), &oci_image));
    security_page.append(&ui::settings_row(&t.text("ui-project-oci-network"), &oci_network));
    security_page.append(&oci_ro);

    let bwrap_exec = gtk4::Entry::builder().text(&cfg_init.bwrap_executable).placeholder_text("bwrap").build();
    let bwrap_network = gtk4::Entry::builder().text(&cfg_init.bwrap_network).placeholder_text("none").build();
    let bwrap_ro = gtk4::CheckButton::with_label(&t.text("ui-project-bwrap-read-only-root"));
    bwrap_ro.set_active(cfg_init.bwrap_read_only_root);
    security_page.append(&ui::settings_row(&t.text("ui-project-bwrap-executable"), &bwrap_exec));
    security_page.append(&ui::settings_row(&t.text("ui-project-bwrap-network"), &bwrap_network));
    security_page.append(&bwrap_ro);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    let status_msg = gtk4::Label::builder().label("").halign(gtk4::Align::Start).hexpand(true).css_classes(["dim-label"]).build();
    actions.append(&save);
    actions.append(&status_msg);


    let project_path_c = project_path.clone();
    let cfg_c = cfg.clone();
    let save_status = status_msg.clone();
    save.connect_clicked(move |_| {
        let (start, end) = notes.buffer().bounds();
        let notes_text = notes.buffer().text(&start, &end, false).to_string();
        let mut next = crate::services::project_settings::load_project_settings(&project_path_c);
        next.name = name_entry.text().trim().to_string();
        if next.name.is_empty() { next.name = crate::services::project_settings::default_for(&project_path_c).name; }
        next.path = project_path_c.clone();
        next.notes = notes_text;
        next.dry_run_default = dry_run.is_active();
        next.no_branch_default = no_branch.is_active();
        next.core_config_path = core_cfg.text().trim().to_string();
        next.routing_state_db = match routing_db.active_id().as_deref() {
            Some("auto") => "auto".into(),
            Some("off") => "off".into(),
            Some("custom") => routing_db_path.text().trim().to_string(),
            _ => String::new(),
        };
        next.lan_allowlist = lan_allowlist_entry.text().trim().to_string();
        next.tool_loop_default = tool_loop_cb.is_active();
        next.hot_reload = hot_reload_cb.is_active();
        next.rate_limits_enabled = rate_limits_cb.is_active();
        next.auto_sync_models = auto_sync.active_id().unwrap_or_else(|| "off".into()).to_string();
        next.prompt_guard_enabled = match guard_mode.active_id().as_deref() {
            Some("on") => Some(true),
            Some("off") => Some(false),
            _ => None,
        };
        next.prompt_guard_model_path = guard_model.text().trim().to_owned();
        next.prompt_guard_filter_web = guard_web_mode.active_id().as_deref() == Some("filter");
        if next.prompt_guard_enabled == Some(true) && next.prompt_guard_model_path.is_empty() {
            save_status.set_label(&crate::i18n::t(lang, "ui-project-prompt-guard-missing-model"));
            guard_model.grab_focus();
            return;
        }
        next.run_shell_enabled = run_shell_enabled_cb.is_active();
        next.run_shell_mode = run_shell_mode.active_id().unwrap_or_else(|| "allowlist".into()).to_string();
        next.run_shell_runner = run_shell_runner.active_id().unwrap_or_else(|| "local".into()).to_string();
        next.run_shell_sandbox_profile = sandbox_profile.active_id().unwrap_or_else(|| "off".into()).to_string();
        next.run_shell_sandbox_runner = sandbox_runner.active_id().unwrap_or_else(|| "bwrap".into()).to_string();
        next.run_shell_timeout_max = timeout_entry.text().trim().parse::<u32>().unwrap_or(0);
        let (as_, ae) = allowlist_view.buffer().bounds();
        next.run_shell_allowlist = allowlist_view.buffer().text(&as_, &ae, false).to_string();
        let (ds_, de) = denylist_view.buffer().bounds();
        next.run_shell_denylist = denylist_view.buffer().text(&ds_, &de, false).to_string();
        next.run_shell_env_allowlist = env_allow_entry.text().trim().to_string();
        next.git_write_enabled = git_write_enabled_cb.is_active();
        next.git_write_require_confirm = git_write_confirm_cb.is_active();
        next.git_write_require_clean_checkout = git_write_clean_cb.is_active();
        next.git_write_protected_branches = protected_entry.text().trim().to_string();
        next.oci_executable = oci_exec.text().trim().to_string();
        next.oci_image = oci_image.text().trim().to_string();
        next.oci_network = oci_network.text().trim().to_string();
        next.oci_read_only_root = oci_ro.is_active();
        next.bwrap_executable = bwrap_exec.text().trim().to_string();
        next.bwrap_network = bwrap_network.text().trim().to_string();
        next.bwrap_read_only_root = bwrap_ro.is_active();
        collect_provider_modes(&mut next);
        if let Err(error) = ui::project_providers::sync_backup_graph(&mut next) {
            save_status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &error)]));
            return;
        }
        if let Some(profile) = profiles.get(gi_profile.selected() as usize) {
            next.structure.profile = (*profile).to_owned();
        }
        next.provider_addresses.clear();
        for (id, entries) in rows.borrow().iter() {
            let [resource_name, account_id, workspace_id, region] =
                entries.each_ref().map(|entry| entry.text().trim().to_owned());
            next.provider_addresses.insert(id.clone(), project_settings::ProviderAddress {
                resource_name, account_id, workspace_id, region,
            });
        }
        match crate::services::project_settings::save_project_settings(&next) {
            Ok(()) => {
                *cfg_c.borrow_mut() = next.clone();
                save_status.set_label(&crate::i18n::t(lang, "ui-project-settings-saved"));
                status.set_label(&crate::i18n::tf(lang, "ui-project-settings-saved-status", &[("path", &next.path)]));
            }
            Err(e) => save_status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &e.to_string())])),
        }
    });

    status_msg.set_accessible_role(gtk4::AccessibleRole::Status);
    let tabs = gtk4::Stack::builder().vexpand(true).hhomogeneous(false).build();
    let general_scroll = gtk4::ScrolledWindow::builder().hscrollbar_policy(gtk4::PolicyType::External).child(&page).build();
    let roles_scroll = gtk4::ScrolledWindow::builder().hscrollbar_policy(gtk4::PolicyType::External).child(&role_page).build();
    let security_scroll = gtk4::ScrolledWindow::builder().hscrollbar_policy(gtk4::PolicyType::External).child(&security_page).build();
    tabs.add_titled(&general_scroll, Some("general"), &t.text("ui-project-settings-general-tab"));
    tabs.add_titled(&roles_scroll, Some("roles"), &t.text("ui-project-settings-roles-tab"));
    tabs.add_titled(&security_scroll, Some("security"), &t.text("ui-project-settings-security-tab"));
    let switcher = gtk4::StackSwitcher::builder().stack(&tabs).halign(gtk4::Align::Center).build();
    holder.append(&switcher);
    holder.append(&tabs);
    actions.set_margin_start(20);
    actions.set_margin_end(20);
    actions.set_margin_bottom(12);
    holder.append(&actions);
}

fn build_router_drafts_page(on_back: impl Fn() + 'static, state: SharedState) -> (gtk4::Box, std::rc::Rc<dyn Fn()>) {
    use crate::services::router_drafts::{self, RouterForm};
    let lang = state.borrow().lang;
    let t = crate::i18n::I18n::new(lang);

    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    root.set_margin_top(12);
    root.set_margin_bottom(12);
    root.set_margin_start(12);
    root.set_margin_end(12);

    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder().label(&t.text("ui-router-drafts-title")).halign(gtk4::Align::Start).hexpand(true).css_classes(["title-2"]).build();
    let back = gtk4::Button::with_label(&t.text("common-close"));
    back.connect_clicked(move |_| on_back());
    top.append(&title);
    top.append(&back);
    root.append(&top);

    let hint = gtk4::Label::builder()
        .label(&t.text("ui-router-drafts-hint"))
        .halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    root.append(&hint);

    let paned = gtk4::Paned::new(gtk4::Orientation::Horizontal);
    paned.set_vexpand(true);
    paned.set_hexpand(true);
    paned.set_position(280);

    // Left: list
    let left = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let catalog_source = gtk4::CheckButton::with_label(&t.text("ui-router-source-catalog"));
    let own_source = gtk4::CheckButton::with_label(&t.text("ui-router-source-own"));
    own_source.set_group(Some(&catalog_source));
    catalog_source.set_active(true);
    left.append(&catalog_source);
    left.append(&own_source);
    let source_path = gtk4::Label::builder().xalign(0.0).wrap(true)
        .max_width_chars(28).selectable(true).css_classes(["dim-label"]).build();
    left.append(&source_path);
    let actions_top = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let new_btn = gtk4::Button::with_label(&t.text("ui-router-new"));
    let template_btn = gtk4::Button::with_label(&t.text("ui-router-use-as-template"));
    let refresh = gtk4::Button::with_label(&t.text("ui-router-load-options"));
    let import_provider = gtk4::Button::with_label(&t.text("ui-router-import-provider-toml"));
    let search_entry = gtk4::SearchEntry::builder().placeholder_text(&crate::i18n::t(state.borrow().lang, "ui-search-placeholder")).build();
    actions_top.append(&new_btn);
    actions_top.append(&template_btn);
    actions_top.append(&refresh);
    actions_top.append(&import_provider);
    actions_top.append(&search_entry);
    left.append(&actions_top);
    let list = gtk4::ListBox::new();
    list.add_css_class("boxed-list");
    let list_scroll = gtk4::ScrolledWindow::builder().vexpand(true).child(&list).build();
    left.append(&list_scroll);
    let list_message = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    list_message.set_accessible_role(gtk4::AccessibleRole::Status);
    left.append(&list_message);
    paned.set_start_child(Some(&left));

    // Right: form
    let form_box = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    form_box.set_margin_top(4);
    form_box.set_margin_bottom(8);
    form_box.set_margin_start(12);
    form_box.set_margin_end(12);
    let editing_path = gtk4::Label::builder()
        .label(&t.text("ui-router-new-draft")).xalign(0.0).wrap(true).selectable(true).build();
    form_box.append(&editing_path);
    let form_scroll = gtk4::ScrolledWindow::builder().vexpand(true).hexpand(true).child(&form_box).build();
    paned.set_end_child(Some(&form_scroll));
    root.append(&paned);

    let selected_path = std::rc::Rc::new(std::cell::RefCell::new(None::<std::path::PathBuf>));
    let saved_snapshot = std::rc::Rc::new(std::cell::RefCell::new(None));
    let original_value = std::rc::Rc::new(std::cell::RefCell::new(toml::Value::Table(Default::default())));

    let id_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-id")).build();
    let name_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-name")).build();
    let openai_base_url_entry = gtk4::Entry::new();
    let native_base_url_entry = gtk4::Entry::new();
    fn set_auth_method(combo: &gtk4::ComboBoxText, value: &str, lang: Lang) {
        combo.remove_all();
        for (id, key) in [
            ("", "ui-router-status-unspecified"),
            ("bearer", "ui-router-auth-bearer"),
            ("x-api-key", "ui-router-auth-x-api-key"),
            ("api_key", "ui-router-auth-api-key"),
            ("none", "ui-router-auth-none"),
        ] {
            combo.append(Some(id), &crate::i18n::t(lang, key));
        }
        if value == "custom" {
            combo.append(Some(value), &crate::i18n::t(lang, "ui-router-auth-custom"));
        }
        combo.set_active_id(Some(value));
    }
    let auth_method = gtk4::ComboBoxText::new();
    set_auth_method(&auth_method, "", lang);
    let auth_notes_entry = gtk4::Entry::new();
    let country_entry = ui::geography::GeographyPicker::new(lang, true);
    let region_entry = ui::geography::GeographyPicker::new(lang, false);
    let base_url_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-base-url")).build();
    let api_key_env_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-api-key-env")).build();
    let timeout_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-timeout")).build();
    fn set_default_tier(combo: &gtk4::ComboBoxText, value: &str, lang: Lang, defaults: &crate::services::catalog_defaults::CatalogDefaults) {
        combo.remove_all();
        combo.append(Some(""), &crate::i18n::t(lang, "ui-router-default-tier-none"));
        for tier in &defaults.default_tiers {
            combo.append(Some(&tier.id), tier.label(lang));
        }
        if !value.is_empty() && !combo.set_active_id(Some(value)) {
            combo.append(Some(value), value);
            combo.set_active_id(Some(value));
        } else if value.is_empty() {
            combo.set_active_id(Some(""));
        }
    }
    let tier_entry = gtk4::ComboBoxText::new();
    let catalog_defaults = std::rc::Rc::new(std::cell::RefCell::new(crate::services::catalog_defaults::load_defaults()));
    set_default_tier(&tier_entry, "", lang, &catalog_defaults.borrow());
    for (entry, key) in [
        (id_entry.upcast_ref::<gtk4::Widget>(), "ui-router-id-hint"),
        (tier_entry.upcast_ref::<gtk4::Widget>(), "ui-router-default-tier-hint"),
    ] {
        let hint = t.text(key);
        entry.set_tooltip_text(Some(&hint));
        entry.update_property(&[gtk4::accessible::Property::Description(&hint)]);
    }
    let num_ctx_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-num-ctx")).build();
    let model_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-model")).build();
    let models_addr_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-models-addr")).build();
    let models_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    models_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-models"))]);
    let models_frame = gtk4::Frame::new(Some(t.text("ui-router-field-models").as_str()));
    models_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&models_view).build()));
    fn set_research_status(combo: &gtk4::ComboBoxText, value: &str, lang: Lang) {
        combo.remove_all();
        for (id, key) in [
            ("draft", "ui-router-status-draft"),
            ("checked", "ui-router-status-checked"),
            ("documentation_only", "ui-router-status-documentation"),
            ("verified_with_account_limits", "ui-router-status-account-limits"),
        ] {
            combo.append(Some(id), &crate::i18n::t(lang, key));
        }
        // Preserve unspecified or custom values when opening existing templates.
        if !combo.set_active_id(Some(value)) {
            let label = if value.is_empty() {
                crate::i18n::t(lang, "ui-router-status-unspecified")
            } else {
                value.to_owned()
            };
            combo.append(Some(value), &label);
            combo.set_active_id(Some(value));
        }
    }
    let status_entry = gtk4::ComboBoxText::new();
    set_research_status(&status_entry, "draft", lang);
    let checked_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-research-checked-on")).build();
    let checked_hint = t.text("ui-router-checked-on-hint");
    checked_entry.set_tooltip_text(Some(&checked_hint));
    checked_entry.update_property(&[gtk4::accessible::Property::Description(&checked_hint)]);
    {
        let checked_entry = checked_entry.clone();
        status_entry.connect_changed(move |combo| {
            if matches!(combo.active_id().as_deref(), Some("checked" | "verified_with_account_limits")) {
                if let Ok(today) = gtk4::glib::DateTime::now_local().and_then(|date| date.format("%Y-%m-%d")) {
                    checked_entry.set_text(&today);
                }
            }
        });
    }
    // File/TOML loading below restores checked_on after setting the status,
    // preserving the stored date instead of treating a load as a new verification.

    let notes_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    notes_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-notes"))]);
    let notes_frame = gtk4::Frame::new(Some(t.text("ui-router-field-notes").as_str()));
    notes_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&notes_view).build()));
    let sources_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    sources_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-sources"))]);
    let sources_frame = gtk4::Frame::new(Some(t.text("ui-router-field-sources").as_str()));
    sources_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&sources_view).build()));

    fn add_row(parent: &gtk4::Box, label: &str, widget: &impl IsA<gtk4::Widget>) {
        let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        row.append(&gtk4::Label::builder().label(label).width_chars(18).xalign(0.0).build());
        let w: gtk4::Widget = widget.clone().upcast();
        w.set_hexpand(true);
        w.update_property(&[gtk4::accessible::Property::Label(label)]);
        row.append(&w);
        parent.append(&row);
    }

    fn section(parent: &gtk4::Box, title: &str, expanded: bool) -> gtk4::Box {
        let content = gtk4::Box::new(gtk4::Orientation::Vertical, 10);
        content.set_margin_top(12);
        content.set_margin_bottom(12);
        content.set_margin_start(12);
        content.set_margin_end(12);
        let expander = gtk4::Expander::builder()
            .label(title).expanded(expanded).child(&content).build();
        parent.append(&expander);
        content
    }

    let connection = section(&form_box, &t.text("ui-router-section-connection"), true);
    add_row(&connection, &t.text("ui-router-field-name"), &name_entry);
    add_row(&connection, &t.text("ui-router-provider-country"), &country_entry.widget);
    add_row(&connection, &t.text("ui-router-provider-region"), &region_entry.widget);
    let edit_defaults_btn = gtk4::Button::with_label(&t.text("ui-catalog-defaults-edit"));
    edit_defaults_btn.set_halign(gtk4::Align::Start);
    edit_defaults_btn.set_tooltip_text(Some(&t.text("ui-catalog-defaults-hint")));
    {
        let root = root.clone();
        let country = country_entry.clone();
        let region = region_entry.clone();
        let tier = tier_entry.clone();
        let defaults_state = catalog_defaults.clone();
        edit_defaults_btn.connect_clicked(move |_| {
            let Some(win) = root.root().and_downcast::<gtk4::Window>() else { return; };
            let country = country.clone();
            let region = region.clone();
            let tier = tier.clone();
            let defaults_state = defaults_state.clone();
            crate::ui::catalog_defaults_editor::present(&win, lang, move |new_defaults| {
                *defaults_state.borrow_mut() = new_defaults.clone();
                country.reload(lang, &new_defaults);
                region.reload(lang, &new_defaults);
                let current = tier.active_id().map(|s| s.to_string()).unwrap_or_default();
                set_default_tier(&tier, &current, lang, &new_defaults);
            });
        });
    }
    connection.append(&edit_defaults_btn);
    add_row(&connection, &t.text("ui-router-field-id"), &id_entry);
    add_row(&connection, &t.text("ui-router-field-base-url"), &base_url_entry);
    add_row(&connection, &t.text("ui-router-openai-base-url"), &openai_base_url_entry);
    add_row(&connection, &t.text("ui-router-native-base-url"), &native_base_url_entry);
    add_row(&connection, &t.text("ui-router-auth-method"), &auth_method);
    add_row(&connection, &t.text("ui-router-auth-notes"), &auth_notes_entry);
    let api_key_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    api_key_env_entry.set_hexpand(true);
    api_key_env_entry.update_property(&[
        gtk4::accessible::Property::Label(&t.text("ui-router-field-api-key-env")),
    ]);
    let suggest_key = gtk4::Button::with_label(&t.text("ui-router-suggest-api-key"));
    let suggestion_hint = t.text("ui-router-suggest-api-key-hint");
    suggest_key.set_tooltip_text(Some(&suggestion_hint));
    suggest_key.update_property(&[
        gtk4::accessible::Property::Description(&suggestion_hint),
    ]);
    suggest_key.set_sensitive(false);
    api_key_row.append(&api_key_env_entry);
    api_key_row.append(&suggest_key);
    add_row(&connection, &t.text("ui-router-field-api-key-env"), &api_key_row);
    for entry in [&id_entry, &name_entry] {
        let id = id_entry.clone();
        let name = name_entry.clone();
        let button = suggest_key.clone();
        entry.connect_changed(move |_| {
            button.set_sensitive(router_drafts::suggest_api_key_env(&id.text(), &name.text()).is_some());
        });
    }
    {
        let id = id_entry.clone();
        let name = name_entry.clone();
        let target = api_key_env_entry.clone();
        suggest_key.connect_clicked(move |_| {
            if let Some(suggestion) = router_drafts::suggest_api_key_env(&id.text(), &name.text()) {
                target.set_text(&suggestion);
                target.grab_focus();
                target.select_region(0, -1);
            }
        });
    }
    add_row(&connection, &t.text("ui-router-field-timeout"), &timeout_entry);
    let models = section(&form_box, &t.text("ui-router-section-models"), true);
    add_row(&models, &t.text("ui-router-field-model"), &model_entry);
    let fetch_models = gtk4::Button::with_label(&t.text("ui-router-fetch-models"));
    fetch_models.set_sensitive(false);
    let address_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    models_addr_entry.set_hexpand(true);
    models_addr_entry.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-models-addr"))]);
    address_row.append(&models_addr_entry);
    address_row.append(&fetch_models);
    add_row(&models, &t.text("ui-router-field-models-addr"), &address_row);
    let model_switching = gtk4::Switch::builder().halign(gtk4::Align::Start).build();
    let switching_hint = t.text("ui-router-model-switching-hint");
    model_switching.set_tooltip_text(Some(&switching_hint));
    model_switching.update_property(&[gtk4::accessible::Property::Description(&switching_hint)]);
    add_row(&models, &t.text("ui-router-model-switching"), &model_switching);
    models.append(&models_frame);
    add_row(&models, &t.text("ui-router-field-num-ctx"), &num_ctx_entry);
    let limits = section(&form_box, &t.text("ui-router-tiers-title"), false);
    add_row(&limits, &t.text("ui-router-field-tier"), &tier_entry);

    #[derive(Clone)]
    struct TierWidgets { row: gtk4::Box, id: gtk4::Entry, label: gtk4::Entry, rpm: gtk4::Entry, rpd: gtk4::Entry, tpm: gtk4::Entry, tpd: gtk4::Entry,
        account_regions: gtk4::Entry,
        service_regions: gtk4::Entry,
        data_regions: gtk4::Entry,
        concurrency: gtk4::Entry,
        neurons_per_day: gtk4::Entry,
        neurons_reset_utc: gtk4::Entry,
        model_concurrency: gtk4::TextView,
    }

    let tiers_frame = gtk4::Frame::new(Some(t.text("ui-router-tiers-title").as_str())); 
    let tiers_outer = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    tiers_outer.set_margin_top(6); tiers_outer.set_margin_bottom(6); tiers_outer.set_margin_start(6); tiers_outer.set_margin_end(6);
    let tiers_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let add_tier_btn = gtk4::Button::with_label(&t.text("ui-router-add-tier"));
    tiers_outer.append(&tiers_box);
    tiers_outer.append(&add_tier_btn);
    tiers_frame.set_child(Some(&tiers_outer));
    limits.append(&tiers_frame);

    let tier_rows: std::rc::Rc<std::cell::RefCell<Vec<TierWidgets>>> = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
    let rebuild_tiers = {
        let tiers_box = tiers_box.clone();
        let tier_rows = tier_rows.clone();
        std::rc::Rc::new(move |tiers: Vec<crate::services::router_drafts::TierForm>| {
            let mut child = tiers_box.first_child();
            while let Some(c) = child { child = c.next_sibling(); tiers_box.remove(&c); }
            tier_rows.borrow_mut().clear();
            for t in tiers {
                let row = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
                row.set_margin_top(4); row.set_margin_bottom(4);
                let head = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
                let id = gtk4::Entry::builder().placeholder_text(&crate::i18n::t(lang, "ui-router-tier-id-placeholder")).text(&t.id).hexpand(true).build();
                let label = gtk4::Entry::builder().placeholder_text(&crate::i18n::t(lang, "ui-router-tier-label-placeholder")).text(&t.label).hexpand(true).build();
                let remove = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove"));
                head.append(&id); head.append(&label); head.append(&remove);
                let limits = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
                let rpm = gtk4::Entry::builder().placeholder_text("rpm").text(&t.rpm).hexpand(true).build();
                let rpd = gtk4::Entry::builder().placeholder_text("rpd").text(&t.rpd).hexpand(true).build();
                let tpm = gtk4::Entry::builder().placeholder_text("tpm").text(&t.tpm).hexpand(true).build();
                let tpd = gtk4::Entry::builder().placeholder_text("tpd").text(&t.tpd).hexpand(true).build();
                for (entry, name, key) in [
                    (&rpm, "RPM", "ui-router-rpm-hint"),
                    (&rpd, "RPD", "ui-router-rpd-hint"),
                    (&tpm, "TPM", "ui-router-tpm-hint"),
                    (&tpd, "TPD", "ui-router-tpd-hint"),
                ] {
                    let hint = crate::i18n::t(lang, key);
                    entry.set_tooltip_text(Some(&hint));
                    entry.update_property(&[
                        gtk4::accessible::Property::Label(name),
                        gtk4::accessible::Property::Description(&hint),
                    ]);
                }
                limits.append(&rpm); limits.append(&rpd); limits.append(&tpm); limits.append(&tpd);
                row.append(&head);
                row.append(&limits);
                let extra = section(&row, &crate::i18n::t(lang, "ui-router-extra-limits"), false);
                let account_regions = gtk4::Entry::builder().text(&t.account_regions).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-account-regions"), &account_regions);
                let service_regions = gtk4::Entry::builder().text(&t.service_regions).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-service-regions"), &service_regions);
                let data_regions = gtk4::Entry::builder().text(&t.data_regions).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-data-regions"), &data_regions);
                let concurrency = gtk4::Entry::builder().text(&t.concurrency).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-concurrency"), &concurrency);
                let neurons_per_day = gtk4::Entry::builder().text(&t.neurons_per_day).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-neurons-per-day"), &neurons_per_day);
                let neurons_reset_utc = gtk4::Entry::builder().text(&t.neurons_reset_utc).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-neurons-reset-utc"), &neurons_reset_utc);
                let model_concurrency = gtk4::TextView::new();
                model_concurrency.buffer().set_text(&t.model_concurrency);
                let model_label = crate::i18n::t(lang, "ui-router-model-concurrency");
                model_concurrency.update_property(&[gtk4::accessible::Property::Label(&model_label)]);
                add_row(&extra, &model_label, &model_concurrency);
                tiers_box.append(&row);
                let tw = TierWidgets { row: row.clone(), id, label, rpm, rpd, tpm, tpd, account_regions, service_regions, data_regions, concurrency, neurons_per_day, neurons_reset_utc, model_concurrency };
                {
                    let tiers_box_c = tiers_box.clone();
                    let tier_rows_c = tier_rows.clone();
                    let row_c = row.clone();
                    remove.connect_clicked(move |_| {
                        tiers_box_c.remove(&row_c);
                        tier_rows_c.borrow_mut().retain(|x| x.row != row_c);
                    });
                }
                tier_rows.borrow_mut().push(tw);
            }
        })
    };

    let collect_tiers = {
        let tier_rows = tier_rows.clone();
        std::rc::Rc::new(move || {
            tier_rows.try_borrow().map(|rows| rows.iter().map(|tw| crate::services::router_drafts::TierForm {
                id: tw.id.text().to_string(),
                label: tw.label.text().to_string(),
                rpm: tw.rpm.text().to_string(),
                rpd: tw.rpd.text().to_string(),
                tpm: tw.tpm.text().to_string(),
                tpd: tw.tpd.text().to_string(),
                account_regions: tw.account_regions.text().to_string(),
                service_regions: tw.service_regions.text().to_string(),
                data_regions: tw.data_regions.text().to_string(),
                concurrency: tw.concurrency.text().to_string(),
                neurons_per_day: tw.neurons_per_day.text().to_string(),
                neurons_reset_utc: tw.neurons_reset_utc.text().to_string(),
                model_concurrency: {
                    let buffer = tw.model_concurrency.buffer();
                    buffer.text(&buffer.start_iter(), &buffer.end_iter(), false).to_string()
                },
            }).collect::<Vec<_>>()).unwrap_or_default()
        })
    };
    {
        let collect_tiers = collect_tiers.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        add_tier_btn.connect_clicked(move |_| {
            let mut tiers = collect_tiers();
            let n = tiers.len();
            tiers.push(crate::services::router_drafts::TierForm { id: format!("tier{n}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new(), ..Default::default() });
            rebuild_tiers(tiers);
        });
    }
    rebuild_tiers((0..=5).map(|i| crate::services::router_drafts::TierForm {
        id: format!("tier{i}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new(), ..Default::default()
    }).collect());
    let research = section(&form_box, &t.text("ui-router-section-research"), false);
    add_row(&research, &t.text("ui-router-field-status"), &status_entry);
    add_row(&research, &t.text("ui-router-field-checked-on"), &checked_entry);
    research.append(&notes_frame);
    research.append(&sources_frame);

    let raw_frame = gtk4::Frame::new(Some(t.text("ui-router-raw-toml-title").as_str())); 
    let raw_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::None).monospace(true).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    raw_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-raw-toml-title"))]);
    raw_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(220).vexpand(true).child(&raw_view).build()));
    let advanced = section(&form_box, &t.text("ui-router-section-advanced"), false);
    advanced.append(&gtk4::Label::builder()
        .label(&t.text("ui-router-advanced-hint")).wrap(true).xalign(0.0).build());
    advanced.append(&raw_frame);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let validate_btn = gtk4::Button::with_label(&t.text("ui-router-validate"));
    let save_btn = gtk4::Button::with_label(&t.text("common-save"));
    let copy_to_own = gtk4::Button::with_label(&t.text("ui-router-copy-to-own"));
    {
        let copy_to_own = copy_to_own.clone();
        own_source.connect_toggled(move |source| {
            copy_to_own.set_visible(!source.is_active());
        });
    }
    let form_to_raw_btn = gtk4::Button::with_label(&t.text("ui-router-form-to-toml"));
    let raw_to_form_btn = gtk4::Button::with_label(&t.text("ui-router-toml-to-form"));
    let graph_btn = gtk4::Button::with_label(&t.text("ui-router-graph"));
    let err_graph_btn = gtk4::Button::with_label(&t.text("ui-router-open-error-blueprint"));
    let error_catalog = gtk4::ComboBoxText::new();
    ui::templates::refresh_error_templates(&error_catalog, true);
    let import_error = gtk4::Button::with_label(&t.text("ui-router-import-error-toml"));
    let export_provider = gtk4::Button::with_label(&t.text("ui-router-export-provider-toml"));
    let prepare_provider = gtk4::Button::with_label(&t.text("ui-router-prepare-test-config"));
    let export_runtime = gtk4::Button::with_label(&t.text("ui-router-export-runtime-config"));
    save_btn.add_css_class("suggested-action");
    actions.append(&validate_btn);
    actions.append(&save_btn);
    actions.append(&copy_to_own);
    let raw_actions = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    raw_actions.append(&form_to_raw_btn);
    raw_actions.append(&raw_to_form_btn);
    raw_actions.append(&graph_btn);
    advanced.append(&raw_actions);
    root.append(&actions);
    let sharing = section(&form_box, &t.text("ui-router-section-export"), false);
    sharing.append(&export_provider);
    sharing.append(&export_runtime);
    sharing.append(&prepare_provider);
    let error_actions = section(&form_box, &t.text("ui-router-section-errors"), false);
    error_actions.append(&error_catalog);
    error_actions.append(&err_graph_btn);
    error_actions.append(&import_error);
    error_catalog.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-section-errors"))]);

    let status_label = gtk4::Label::builder().label("").halign(gtk4::Align::Start).wrap(true).selectable(true).build();
    status_label.set_accessible_role(gtk4::AccessibleRole::Status);
    root.append(&status_label);
    let models_revision = std::rc::Rc::new(std::cell::Cell::new(0_u64));
    let fetching_models = std::rc::Rc::new(std::cell::Cell::new(false));
    {
        let revision = models_revision.clone();
        let fetching = fetching_models.clone();
        let button = fetch_models.downgrade();
        models_addr_entry.connect_changed(move |entry| {
            revision.set(revision.get().wrapping_add(1));
            if let Some(button) = button.upgrade() {
                button.set_sensitive(!fetching.get() && !entry.text().trim().is_empty());
            }
        });
    }
    {
        let api_key_env = api_key_env_entry.clone();
        let method = auth_method.clone();
        let api_urls = [base_url_entry.clone(), openai_base_url_entry.clone(), native_base_url_entry.clone()];
        let provider_id = id_entry.clone();
        let project_state = state.clone();
        let address = models_addr_entry.clone();
        let models_buffer = models_view.buffer();
        let status = status_label.clone();
        let models_revision = models_revision.clone();
        fetch_models.connect_clicked(move |button| {
            use crate::services::project_settings::{self, AddressError};
            let project = project_state.borrow().active_project.as_deref().map(project_settings::load_project_settings);
            let id = provider_id.text();
            let values = project.as_ref().and_then(|cfg| cfg.provider_addresses.get(id.trim()));
            let url = match project_settings::resolve_provider_url(address.text().trim(), values) {
                Ok(url) => url,
                Err(error) => {
                    let (key, field) = match error {
                        AddressError::Missing(field) => ("ui-project-address-missing", crate::i18n::t(lang, field)),
                        AddressError::Invalid(field) => ("ui-project-address-invalid", crate::i18n::t(lang, field)),
                        AddressError::Unknown(field) => ("ui-project-address-unknown", field),
                    };
                    status.set_label(&crate::i18n::tf(lang, key, &[("field", &field), ("provider", id.as_str())]));
                    return;
                }
            };
            let key_env = api_key_env.text().trim().to_owned();
            let method = method.active_id().unwrap_or_default();
            let api_urls: Vec<_> = api_urls.iter()
                .filter_map(|entry| project_settings::resolve_provider_url(entry.text().trim(), values).ok())
                .collect();
            let revision = models_revision.clone();
            let requested_revision = revision.get();
            let fetching = fetching_models.clone();
            let address = address.clone();
            let button = button.clone();
            let buffer = models_buffer.clone();
            let status = status.clone();
            fetching.set(true);
            button.set_sensitive(false);
            status.set_label(&crate::i18n::t(lang, "ui-router-fetch-models-running"));
            gtk4::glib::MainContext::default().spawn_local(async move {
                use crate::services::provider_catalog::{self, merge_models};
                let result = provider_catalog::fetch_configured_models(
                    &url, &api_urls.iter().map(String::as_str).collect::<Vec<_>>(), &key_env, &method,
                ).await;
                fetching.set(false);
                button.set_sensitive(!address.text().trim().is_empty());
                if revision.get() != requested_revision {
                    let running = crate::i18n::t(lang, "ui-router-fetch-models-running");
                    if status.label().as_str() == running { status.set_label(""); }
                    return;
                }
                match result {
                    Ok(ids) => {
                        let current = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
                        let combined = merge_models(current.lines().map(str::trim).map(str::to_owned), ids);
                        buffer.set_text(&combined.join("\n"));
                        status.set_label(&crate::i18n::t(lang, "ui-router-fetch-models-done"));
                    }
                    Err(error) => status.set_label(&crate::i18n::tf(lang, "ui-router-fetch-models-error", &[("error", &error)])),
                }
            });
        });
    }


    let all_drafts = std::rc::Rc::new(std::cell::RefCell::new(Vec::<crate::services::router_drafts::RouterDraftSummary>::new()));
    let render_list = {
        let list = list.clone();
        let all_drafts = all_drafts.clone();
        let search_entry = search_entry.clone();
        let list_message = list_message.clone();
        std::rc::Rc::new(move || {
            let mut child = list.first_child();
            while let Some(c) = child {
                child = c.next_sibling();
                list.remove(&c);
            }
            let q = search_entry.text().to_lowercase();
            for d in all_drafts.borrow().iter() {
                if !q.is_empty() && !d.name.to_lowercase().contains(&q) {
                    continue;
                }
                let row = gtk4::ListBoxRow::new();
                let label = gtk4::Label::builder().label(&d.name).halign(gtk4::Align::Start).margin_top(6).margin_bottom(6).margin_start(8).margin_end(8).build();
                row.set_child(Some(&label));
                row.set_widget_name(&d.path.to_string_lossy());
                list.append(&row);
            }
            let message = if list.first_child().is_none() {
                crate::i18n::t(lang, "ui-router-source-empty")
            } else { String::new() };
            list_message.set_label(&message);
        })
    };
    let active_directory = std::rc::Rc::new(std::cell::RefCell::new(None));
    let load_list = {
        let active_directory = active_directory.clone();
        let state = state.clone();
        let all_drafts = all_drafts.clone();
        let render_list = render_list.clone();
        let own_source = own_source.clone();
        let source_path = source_path.clone();
        let list_message = list_message.clone();
        std::rc::Rc::new(move || {
            let directory = if own_source.is_active() {
                router_drafts::ui_drafts_dir()
            } else {
                let repo = state.borrow().active_project.clone().unwrap_or_else(|| ".".to_string());
                let settings_path = crate::services::settings::default_settings_file();
                let configured = settings_path.as_ref().and_then(|path| {
                    crate::services::settings::load_settings(path).provider_catalog_dir
                        .map(|dir| crate::services::settings::resolve_catalog_dir(path, &dir))
                });
                Some(configured.unwrap_or_else(|| router_drafts::catalog_directory(std::path::Path::new(&repo))))
            };
            source_path.set_label(&directory.as_ref().map(|dir| dir.display().to_string())
                .unwrap_or_else(|| crate::i18n::t(lang, "ui-router-source-unavailable")));
            let result = directory.as_deref().map(router_drafts::list_directory);
            *active_directory.borrow_mut() = directory;
            let (drafts, error) = match result {
                Some(Ok(drafts)) => (drafts, None),
                Some(Err(error)) => (Vec::new(), Some(error.to_string())),
                None => (Vec::new(), Some(crate::i18n::t(lang, "ui-router-source-unavailable"))),
            };
            *all_drafts.borrow_mut() = drafts;
            render_list();
            if let Some(error) = error { list_message.set_label(&error); }
        })
    };
    {
        let load_list = load_list.clone();
        refresh.connect_clicked(move |_| load_list());
    }
    for source in [&catalog_source, &own_source] {
        let load_list = load_list.clone();
        source.connect_toggled(move |button| {
            if button.is_active() { load_list(); }
        });
    }
    {
        let render_list = render_list.clone();
        search_entry.connect_search_changed(move |_| render_list());
    }

    // new draft
    {
        let selected_path = selected_path.clone();
        let original_value = original_value.clone();
        let status_label = status_label.clone();
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let raw_view = raw_view.clone();
        let editing_path = editing_path.clone();
        let revision = models_revision.clone();
        let catalog_defaults = catalog_defaults.clone();
        new_btn.connect_clicked(move |_| {
            revision.set(revision.get().wrapping_add(1));
            editing_path.set_label(&crate::i18n::t(lang, "ui-router-new-draft"));
            *selected_path.borrow_mut() = None;
            *original_value.borrow_mut() = toml::Value::Table(Default::default());
            id_entry.set_text("");
            name_entry.set_text("");
            base_url_entry.set_text("");
            openai_base_url_entry.set_text("");
            native_base_url_entry.set_text("");
            auth_notes_entry.set_text("");
            set_auth_method(&auth_method, "", lang);
            country_entry.set_text("");
            region_entry.set_text("");
            api_key_env_entry.set_text("");
            timeout_entry.set_text("");
            set_default_tier(&tier_entry, "", lang, &catalog_defaults.borrow());
            num_ctx_entry.set_text("");
            model_entry.set_text("");
            models_addr_entry.set_text("");
            model_switching.set_active(false);
            ui::templates::select_error_template(&error_catalog, crate::services::templates::BUILTIN_ERROR_ID);
            models_view.buffer().set_text("");
            rebuild_tiers((0..=5).map(|i| crate::services::router_drafts::TierForm {
                id: format!("tier{i}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new(), ..Default::default()
            }).collect());
            set_research_status(&status_entry, "draft", lang);
            checked_entry.set_text("");
            notes_view.buffer().set_text("");
            sources_view.buffer().set_text("");
            raw_view.buffer().set_text("schema_version = 1\n\n[provider]\nid = \"\"\nname = \"\"\nbase_url = \"\"\napi_key_env = \"\"\ntier = \"\"\n\n[research]\nstatus = \"draft\"\nchecked_on = \"\"\nnotes = \"\"\nsources = []\n");
            status_label.set_label(&crate::i18n::t(lang, "ui-router-new-draft"));
        });
    }

    // use current form as template for a new UI draft
    {
        let selected_path = selected_path.clone();
        let status_label = status_label.clone();
        let editing_path = editing_path.clone();
        template_btn.connect_clicked(move |_| {
            editing_path.set_label(&crate::i18n::t(lang, "ui-router-template-copied"));
            *selected_path.borrow_mut() = None;
            status_label.set_label(&crate::i18n::t(lang, "ui-router-template-copied"));
        });
    }

    // selection -> load
    {
        let selected_path = selected_path.clone();
        let original_value = original_value.clone();
        let status_label = status_label.clone();
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let raw_view = raw_view.clone();
        let editing_path = editing_path.clone();
        let saved_snapshot = saved_snapshot.clone();
        let revision = models_revision.clone();
        let catalog_defaults = catalog_defaults.clone();
        list.connect_row_selected(move |_, row| {
            let Some(row) = row else { return; };
            revision.set(revision.get().wrapping_add(1));
            let path = std::path::PathBuf::from(row.widget_name().to_string());
            match router_drafts::load_form(&path) {
                Ok((form, value)) => {
                    editing_path.set_label(&crate::i18n::tf(lang, "ui-router-loaded", &[("path", &path.display().to_string())]));
                    if let Ok(mut sp) = selected_path.try_borrow_mut() { *sp = Some(path.clone()); }
                    let raw = router_drafts::format_provider_toml(&value).unwrap_or_default();
                    *saved_snapshot.borrow_mut() = Some(value.clone());
                    if let Ok(mut ov) = original_value.try_borrow_mut() { *ov = value; }
                    id_entry.set_text(&form.id);
                    name_entry.set_text(&form.name);
                    base_url_entry.set_text(&form.base_url);
                    openai_base_url_entry.set_text(&form.openai_base_url);
                    native_base_url_entry.set_text(&form.native_base_url);
                    auth_notes_entry.set_text(&form.auth_notes);
                    set_auth_method(&auth_method, &form.auth_method, lang);
                    country_entry.set_text(&form.country);
                    region_entry.set_text(&form.region);
                    api_key_env_entry.set_text(&form.api_key_env);
                    timeout_entry.set_text(&form.timeout);
                    set_default_tier(&tier_entry, &form.tier, lang, &catalog_defaults.borrow());
                    num_ctx_entry.set_text(&form.num_ctx);
                    model_entry.set_text(&form.model);
                    models_addr_entry.set_text(&form.models_addr);
                    model_switching.set_active(form.model_switching);
                    ui::templates::select_error_template(&error_catalog, &form.error_template);
                    models_view.buffer().set_text(&form.models);
                    rebuild_tiers(form.tiers.clone());
                    set_research_status(&status_entry, &form.research_status, lang);
                    checked_entry.set_text(&form.checked_on);
                    notes_view.buffer().set_text(&form.notes);
                    sources_view.buffer().set_text(&form.sources);
                    raw_view.buffer().set_text(&raw);
                    status_label.set_label(&crate::i18n::tf(lang, "ui-router-loaded", &[("path", &path.display().to_string())]));
                }
                Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-load-error", &[("error", &e.to_string())])),
            }
        });
    }

    let collect_form = std::rc::Rc::new({
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let collect_tiers = collect_tiers.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        move || {
            let (s, e) = notes_view.buffer().bounds();
            let notes = notes_view.buffer().text(&s, &e, false).to_string();
            let (s2, e2) = sources_view.buffer().bounds();
            let sources = sources_view.buffer().text(&s2, &e2, false).to_string();
            let (ms, me) = models_view.buffer().bounds();
            let models = models_view.buffer().text(&ms, &me, false).to_string();
            RouterForm {
                id: id_entry.text().to_string(),
                name: name_entry.text().to_string(),
                base_url: base_url_entry.text().to_string(),
                openai_base_url: openai_base_url_entry.text().to_string(),
                native_base_url: native_base_url_entry.text().to_string(),
                auth_notes: auth_notes_entry.text().to_string(),
                auth_method: auth_method.active_id().map(|id| id.to_string()).unwrap_or_default(),
                country: country_entry.text(),
                region: region_entry.text(),
                api_key_env: api_key_env_entry.text().to_string(),
                timeout: timeout_entry.text().to_string(),
                tier: tier_entry.active_id().map(|id| id.to_string()).unwrap_or_default(),
                model: model_entry.text().to_string(),
                models,
                models_addr: models_addr_entry.text().to_string(),
                model_switching: model_switching.is_active(),
                error_template: error_catalog.active_id().map(|id| id.to_string()).unwrap_or_default(),
                num_ctx: num_ctx_entry.text().to_string(),
                tiers: collect_tiers(),
                research_status: status_entry.active_id().map(|id| id.to_string()).unwrap_or_default(),
                checked_on: checked_entry.text().to_string(),
                notes,
                sources,
            }
        }
    });

    let current_base_value = {
        let raw_view = raw_view.clone();
        let original_value = original_value.clone();
        std::rc::Rc::new(move || {
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            raw.parse::<toml::Value>().unwrap_or_else(|_| {
                original_value.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()))
            })
        })
    };

    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        form_to_raw_btn.connect_clicked(move |_| {
            let form = collect_form();
            match router_drafts::apply_form(current_base_value(), &form) {
                Ok(value) => match router_drafts::format_provider_toml(&value) {
                    Ok(raw) => { raw_view.buffer().set_text(&raw); status_label.set_label(&crate::i18n::t(lang, "ui-router-form-to-toml-ok")); }
                    Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-toml-serialize-error", &[("error", &e.to_string())])),
                },
                Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-error", &[("error", &e.to_string())])),
            }
        });
    }

    {
        let raw_view = raw_view.clone();
        let original_value = original_value.clone();
        let selected_path = selected_path.clone();
        let status_label = status_label.clone();
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        let revision = models_revision.clone();
        let catalog_defaults = catalog_defaults.clone();
        raw_to_form_btn.connect_clicked(move |_| {
            revision.set(revision.get().wrapping_add(1));
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            match raw.parse::<toml::Value>() {
                Ok(value) => {
                    match crate::services::router_drafts::load_form_from_value(&value) {
                        Ok(form) => {
                            *original_value.borrow_mut() = value;
                            let _ = &selected_path;
                            id_entry.set_text(&form.id);
                            name_entry.set_text(&form.name);
                            base_url_entry.set_text(&form.base_url);
                            openai_base_url_entry.set_text(&form.openai_base_url);
                            native_base_url_entry.set_text(&form.native_base_url);
                            auth_notes_entry.set_text(&form.auth_notes);
                            set_auth_method(&auth_method, &form.auth_method, lang);
                            country_entry.set_text(&form.country);
                            region_entry.set_text(&form.region);
                            api_key_env_entry.set_text(&form.api_key_env);
                            timeout_entry.set_text(&form.timeout);
                            set_default_tier(&tier_entry, &form.tier, lang, &catalog_defaults.borrow());
                            num_ctx_entry.set_text(&form.num_ctx);
                            model_entry.set_text(&form.model);
                            models_addr_entry.set_text(&form.models_addr);
                            model_switching.set_active(form.model_switching);
                            ui::templates::select_error_template(&error_catalog, &form.error_template);
                            models_view.buffer().set_text(&form.models);
                            rebuild_tiers(form.tiers.clone());
                            set_research_status(&status_entry, &form.research_status, lang);
                            checked_entry.set_text(&form.checked_on);
                            notes_view.buffer().set_text(&form.notes);
                            sources_view.buffer().set_text(&form.sources);
                            status_label.set_label(&crate::i18n::t(lang, "ui-router-toml-to-form-ok"));
                        }
                        Err(err) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-error", &[("error", &err.to_string())])),
                    }
                }
                Err(err) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-toml-error", &[("error", &err.to_string())])),
            }
        });
    }

    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        validate_btn.connect_clicked(move |_| {
            let form = collect_form();
            match router_drafts::apply_form(current_base_value(), &form) {
                Ok(value) => {
                    if let Ok(raw) = router_drafts::format_provider_toml(&value) { raw_view.buffer().set_text(&raw); }
                    let problems = router_drafts::validate_value(&value);
                    if problems.is_empty() {
                        status_label.set_label(&crate::i18n::t(lang, "ui-router-valid"));
                    } else {
                        status_label.set_label(&crate::i18n::tf(lang, "ui-router-validation-errors", &[("errors", &problems.join("\n- "))]));
                    }
                }
                Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-error", &[("error", &e.to_string())])),
            }
        });
    }

    {
        let status = status_label.clone();
        let load = load_list.clone();
        import_provider.connect_clicked(move |button| {
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            let load = load.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Import provider template", gtk4::FileChooserAction::Open, None,
                move |path| match ui::templates::import_provider(&path) {
                    Ok(target) => {
                        load();
                        status.set_label(&crate::i18n::tf(lang, "ui-router-imported", &[("path", &target.display().to_string())]));
                    }
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    {
        let status = status_label.clone();
        let raw_view = raw_view.clone();
        export_provider.connect_clicked(move |button| {
            let buffer = raw_view.buffer();
            let (start, end) = buffer.bounds();
            let raw = buffer.text(&start, &end, false);
            let result = raw.parse::<toml::Value>().map_err(|error| error.to_string())
                .and_then(|value| crate::services::templates::provider_template_id(&value).map(str::to_owned));
            let id = match result {
                Ok(id) => id,
                Err(error) => { status.set_label(&error); return; }
            };
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Export provider template", gtk4::FileChooserAction::Save,
                Some(&format!("{id}.toml")),
                move |path| match crate::services::templates::write_new(&path, raw.as_str()) {
                    Ok(()) => status.set_label(&crate::i18n::tf(lang, "ui-router-exported", &[("path", &path.display().to_string())])),
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    {
        let status = status_label.clone();
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        export_runtime.connect_clicked(move |_| {
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            let value = raw.parse::<toml::Value>().ok().or_else(|| {
                let form = collect_form();
                crate::services::router_drafts::apply_form(current_base_value(), &form).ok()
            });
            match value {
                Some(value) => match crate::services::router_drafts::save_runtime_config_export(&value) {
                    Ok(path) => status.set_label(&crate::i18n::tf(lang, "ui-router-export-runtime-ok", &[("path", &path.display().to_string())])),
                    Err(err) => status.set_label(&crate::i18n::tf(lang, "ui-router-export-failed", &[("error", &err.to_string())])),
                },
                None => status.set_label(&crate::i18n::t(lang, "ui-router-export-failed-invalid")),
            }
        });
    }
    {
        let status = status_label.clone();
        let raw_view = raw_view.clone();
        let state = state.clone();
        prepare_provider.connect_clicked(move |button| {
            let buffer = raw_view.buffer();
            let (start, end) = buffer.bounds();
            let result = buffer.text(&start, &end, false).parse::<toml::Value>();
            match result {
                Ok(profile) => {
                    let parent = button.root().and_downcast::<gtk4::Window>();
                    let state = state.borrow();
                    ui::templates::show_router_setup(
                        parent.as_ref(), profile, state.active_project.as_deref().unwrap_or("."),
                    );
                }
                Err(error) => status.set_label(&error.to_string()),
            }
        });
    }
    {
        let status = status_label.clone();
        let catalog = error_catalog.clone();
        import_error.connect_clicked(move |button| {
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            let catalog = catalog.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Import error template", gtk4::FileChooserAction::Open, None,
                move |path| {
                    let status = status.clone();
                    let catalog = catalog.clone();
                    glib::MainContext::default().spawn_local(async move {
                        match ui::templates::import_error(&path).await {
                            Ok(target) => {
                                ui::templates::refresh_error_templates(&catalog, true);
                                catalog.set_active_id(target.to_str());
                                status.set_label(&crate::i18n::tf(lang, "ui-router-imported", &[("path", &target.display().to_string())]));
                            }
                            Err(error) => status.set_label(&error),
                        }
                    });
                },
            );
        });
    }
    {
        let status = status_label.clone();
        err_graph_btn.connect_clicked(move |button| {
            if let Some(reference) = error_catalog.active_id().filter(|id| !id.is_empty()) {
                match crate::services::templates::load_error_template(&reference) {
                    Ok(value) => {
                        let parent = button.root().and_downcast::<gtk4::Window>();
                        open_error_blueprint(parent.as_ref(), &reference, value, lang);
                    }
                    Err(error) => status.set_label(&error),
                }
            }
        });
    }

    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        graph_btn.connect_clicked(move |_| {
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            let value = raw.parse::<toml::Value>().ok().or_else(|| {
                let form = collect_form();
                crate::services::router_drafts::apply_form(current_base_value(), &form).ok()
            });
            match value {
                Some(value) => {
                    let graph = crate::services::router_graph::graph_from_toml(&value);
                    let editor = ui::graph_view::GraphEditor::new(lang);
                    editor.view.set_graph(graph);
                    editor.view.widget.set_content_width(1400);
                    editor.view.widget.set_content_height(900);
                    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
                    toolbar.set_margin_start(8); toolbar.set_margin_end(8); toolbar.set_margin_top(6); toolbar.set_margin_bottom(6);
                    let del = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove-link"));
                    let del_node = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove-node"));
                    let hint = gtk4::Label::builder().label(&crate::i18n::t(lang, "ui-router-graph-hint")).halign(gtk4::Align::Start).hexpand(true).wrap(true).css_classes(["dim-label"]).build();
                    toolbar.append(&del);
                    toolbar.append(&del_node);
                    toolbar.append(&hint);
                    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
                    let header = adw::HeaderBar::new();
                    content.append(&header);
                    content.append(&toolbar);
                    content.append(&editor.root);
                    {
                        let view_c = editor.view.clone();
                        del.connect_clicked(move |_| { view_c.remove_selected_link(); });
                    }
                    {
                        let view_c = editor.view.clone();
                        del_node.connect_clicked(move |_| { view_c.remove_selected_node(); });
                    }
                    let win = adw::Window::builder()
                        .title("Router graph")
                        .default_width(1200)
                        .default_height(760)
                        .content(&content)
                        .build();
                    win.present();
                }
                None => status_label.set_label(&crate::i18n::t(lang, "ui-router-graph-invalid")),
            }
        });
    }

    for (button, export) in [(save_btn, false), (copy_to_own, true)] {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        let load_list = load_list.clone();
        let editing_path = editing_path.clone();
        let selected_path = selected_path.clone();
        let saved_snapshot = saved_snapshot.clone();
        let original_value = original_value.clone();
        let active_directory = active_directory.clone();
        button.connect_clicked(move |_| {
            let destination = if export {
                router_drafts::ui_drafts_dir()
            } else {
                active_directory.borrow().clone()
            };
            let Some(directory) = destination else {
                status_label.set_label(&crate::i18n::t(lang, "ui-router-source-unavailable"));
                return;
            };
            let result = router_drafts::apply_form(current_base_value(), &collect_form()).and_then(|value| {
                let opened = selected_path.borrow();
                let snapshot = saved_snapshot.borrow();
                let original = if export { None } else { opened.as_deref().zip(snapshot.as_ref()) };
                router_drafts::save_provider_to_directory(&directory, &value, original)
                    .map(|path| (path, value))
            });
            match result {
                Ok((path, value)) => {
                    let display = path.display().to_string();
                    let key = if export { "ui-router-exported" } else { "ui-router-saved-provider" };
                    status_label.set_label(&crate::i18n::tf(lang, key, &[("path", &display)]));
                    if !export {
                        if let Ok(raw) = router_drafts::format_provider_toml(&value) {
                            raw_view.buffer().set_text(&raw);
                        }
                        *selected_path.borrow_mut() = Some(path);
                        *saved_snapshot.borrow_mut() = Some(value.clone());
                        *original_value.borrow_mut() = value;
                        editing_path.set_label(&crate::i18n::tf(lang, "ui-router-loaded", &[("path", &display)]));
                        let load_list = load_list.clone();
                        gtk4::glib::idle_add_local_once(move || load_list());
                    }
                }
                Err(error) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-save-failed", &[("error", &error)])),
            }
        });
    }

    (root, load_list)
}
fn open_error_blueprint(parent: Option<&gtk4::Window>, reference: &str, value: toml::Value, lang: Lang) {
    let t = crate::i18n::I18n::new(lang);
    let original = std::rc::Rc::new(std::cell::RefCell::new(value.clone()));
    let graph = crate::services::router_graph::graph_from_toml(&value);
    let editor = ui::graph_view::GraphEditor::new(lang);
    editor.view.set_graph(graph);
    editor.view.widget.set_content_width(1600);
    editor.view.widget.set_content_height(2400);

    // inspector
    let inspector = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    inspector.set_margin_top(8); inspector.set_margin_bottom(8); inspector.set_margin_start(8); inspector.set_margin_end(8);
    inspector.set_width_request(320);
    let insp_title = gtk4::Label::builder().label(&t.text("ui-router-inspector")).halign(gtk4::Align::Start).css_classes(["title-4"]).build();
    let insp_kind = gtk4::Label::builder().label(&t.text("ui-router-select-node")).halign(gtk4::Align::Start).wrap(true).selectable(true).build();
    inspector.append(&insp_title);
    inspector.append(&insp_kind);

    let rule_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let rule_id = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-rule-id-placeholder")).build();
    let rule_code = gtk4::ComboBoxText::new();
    rule_code.append_text("RATE_LIMIT_EXCEEDED");
    rule_code.append_text("QUOTA_EXCEEDED");
    rule_code.append_text("DAILY_LIMIT_EXCEEDED");
    rule_code.append_text("CONCURRENCY_LIMIT_EXCEEDED");
    rule_code.append_text("AUTH_FAILED");
    rule_code.append_text("ACCESS_DENIED");
    rule_code.append_text("AUTH_BLOCKED");
    rule_code.append_text("MISSING_SESSION_ID");
    rule_code.append_text("MODEL_REQUIRES_PAID_PLAN");
    rule_code.append_text("INVALID_REQUEST");
    rule_code.append_text("REQUEST_TOO_LONG");
    rule_code.append_text("TEXT_TOO_LONG");
    rule_code.append_text("METHOD_NOT_ALLOWED");
    rule_code.append_text("ALREADY_EXISTS");
    rule_code.append_text("NOT_FOUND");
    rule_code.append_text("TIMEOUT");
    rule_code.append_text("SERVICE_UNAVAILABLE");
    rule_code.append_text("ENDPOINT_UNAVAILABLE");
    rule_code.append_text("REQUEST_CANCELLED");
    rule_code.append_text("UNKNOWN_ERROR");
    let rule_when = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-rule-when-placeholder")).build();
    let rule_apply = gtk4::Button::with_label(&t.text("ui-router-apply-rule"));
    for (lbl, w) in [("id", rule_id.upcast_ref::<gtk4::Widget>()), ("code", rule_code.upcast_ref::<gtk4::Widget>()), ("when (TOML)", rule_when.upcast_ref::<gtk4::Widget>())] {
        let b = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        b.append(&gtk4::Label::builder().label(lbl).halign(gtk4::Align::Start).css_classes(["dim-label"]).build());
        b.append(w);
        rule_box.append(&b);
    }
    rule_box.append(&rule_apply);
    rule_box.set_visible(false);
    inspector.append(&rule_box);

    let policy_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let policy_code = gtk4::Label::builder().label("-").halign(gtk4::Align::Start).selectable(true).build();
    let policy_cooldown = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-policy-cooldown-placeholder")).build();
    let policy_failure = gtk4::ComboBoxText::new();
    for v in ["provider_transient","provider_permanent_model","provider_auth","provider_request_shape","provider_quota","provider_daily_limit","provider_rate_limit","provider_concurrency_limit","provider_unknown"] { policy_failure.append_text(v); }
    let policy_apply = gtk4::Button::with_label(&t.text("ui-router-apply-policy"));
    for (lbl, w) in [("code", policy_code.upcast_ref::<gtk4::Widget>()), ("cooldown", policy_cooldown.upcast_ref::<gtk4::Widget>()), ("failure_class", policy_failure.upcast_ref::<gtk4::Widget>())] {
        let b = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        b.append(&gtk4::Label::builder().label(lbl).halign(gtk4::Align::Start).css_classes(["dim-label"]).build());
        b.append(w);
        policy_box.append(&b);
    }
    policy_box.append(&policy_apply);
    policy_box.set_visible(false);
    inspector.append(&policy_box);

    let sep_insp = gtk4::Separator::new(gtk4::Orientation::Vertical);
    editor.root.append(&sep_insp);
    editor.root.append(&inspector);

    // inspector wiring
    {
        let original = original.clone();
        let insp_kind = insp_kind.clone();
        let rule_box = rule_box.clone();
        let policy_box = policy_box.clone();
        let rule_id = rule_id.clone();
        let rule_code = rule_code.clone();
        let rule_when = rule_when.clone();
        let policy_code = policy_code.clone();
        let policy_cooldown = policy_cooldown.clone();
        let policy_failure = policy_failure.clone();
        editor.view.set_on_select(move |sel| {
            rule_box.set_visible(false);
            policy_box.set_visible(false);
            let Some(id) = sel else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-select-node")); return; };
            let value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            if let Some(idx_str) = id.strip_prefix("rule:") {
                if let Ok(idx) = idx_str.parse::<usize>() {
                    if let Some(rule) = value.get("rule").and_then(|v| v.as_array()).and_then(|a| a.get(idx)) {
                        insp_kind.set_label(&crate::i18n::tf(lang, "ui-router-rule-label", &[("id", &id)]));
                        rule_id.set_text(rule.get("id").and_then(|v| v.as_str()).unwrap_or(""));
                        let code = rule.get("code").and_then(|v| v.as_str()).unwrap_or("");
                        rule_code.set_active_id(Some(code));
                        // fallback: set by matching text
                        if rule_code.active_text().as_deref() != Some(code) {
                            // try to select by scanning
                            let mut i = 0;
                            loop {
                                rule_code.set_active(Some(i));
                                if rule_code.active_text().is_none() { rule_code.set_active(None); break; }
                                if rule_code.active_text().as_deref() == Some(code) { break; }
                                i += 1;
                                if i > 50 { rule_code.set_active(None); break; }
                            }
                        }
                        rule_when.set_text(&rule.get("when").map(|v| v.to_string()).unwrap_or_default());
                        rule_box.set_visible(true);
                        return;
                    }
                }
            }
            if let Some(code) = id.strip_prefix("code:") {
                insp_kind.set_label(&format!("Policy: {}", code));
                policy_code.set_label(code);
                let pol = value.get("policy").and_then(|v| v.as_table()).and_then(|t| t.get(code)).and_then(|v| v.as_table());
                let cooldown = pol.and_then(|p| p.get("cooldown")).and_then(|v| v.as_str()).unwrap_or("");
                policy_cooldown.set_text(cooldown);
                let fc = pol.and_then(|p| p.get("failure_class")).and_then(|v| v.as_str()).unwrap_or("");
                let mut i = 0;
                loop {
                    policy_failure.set_active(Some(i));
                    if policy_failure.active_text().is_none() { policy_failure.set_active(None); break; }
                    if policy_failure.active_text().as_deref() == Some(fc) { break; }
                    i += 1;
                    if i > 50 { policy_failure.set_active(None); break; }
                }
                policy_box.set_visible(true);
                return;
            }
            insp_kind.set_label(&format!("Solmu: {}", id));
        });
    }

    {
        let original = original.clone();
        let view_c = editor.view.clone();
        let rule_id = rule_id.clone();
        let rule_code = rule_code.clone();
        let rule_when = rule_when.clone();
        let insp_kind = insp_kind.clone();
        rule_apply.connect_clicked(move |_| {
            let Some(sel) = view_c.selected_node_id() else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-no-rule-selected")); return; };
            let Some(idx_str) = sel.strip_prefix("rule:") else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-selected-not-rule")); return; };
            let Ok(idx) = idx_str.parse::<usize>() else { return; };
            let mut value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            let Some(rules) = value.get_mut("rule").and_then(|v| v.as_array_mut()) else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-rules-missing")); return; };
            let Some(rule) = rules.get_mut(idx).and_then(|v| v.as_table_mut()) else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-rule-index-missing")); return; };
            let new_id = rule_id.text().trim().to_string();
            if !new_id.is_empty() { rule.insert("id".into(), toml::Value::String(new_id)); }
            if let Some(code) = rule_code.active_text() { rule.insert("code".into(), toml::Value::String(code.to_string())); }
            let source = format!("when = {}", rule_when.text().trim());
            let Ok(mut entry) = toml::from_str::<toml::Table>(&source) else {
                insp_kind.set_label(&crate::i18n::t(lang, "ui-router-invalid-toml-condition"));
                return;
            };
            let Some(toml::Value::Table(when)) = entry.remove("when") else {
                insp_kind.set_label(&crate::i18n::t(lang, "ui-router-condition-must-be-table"));
                return;
            };
            rule.insert("when".into(), toml::Value::Table(when));
            let mut graph = crate::services::router_graph::graph_from_toml(&value);
            let old = view_c.graph();
            for n in &mut graph.nodes { if let Some(on) = old.nodes.iter().find(|x| x.id == n.id) { n.x = on.x; n.y = on.y; } }
            view_c.set_graph(graph);
            if let Ok(mut o) = original.try_borrow_mut() { *o = value; }
            insp_kind.set_label(&crate::i18n::t(lang, "ui-router-rule-updated"));
        });
    }

    {
        let original = original.clone();
        let view_c = editor.view.clone();
        let policy_code = policy_code.clone();
        let policy_cooldown = policy_cooldown.clone();
        let policy_failure = policy_failure.clone();
        let insp_kind = insp_kind.clone();
        policy_apply.connect_clicked(move |_| {
            let code = policy_code.label().to_string();
            if code.is_empty() || code == "-" { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-no-policy-selected")); return; }
            let mut value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            let root = value.as_table_mut();
            let Some(root) = root else { return; };
            let policy = root.entry("policy").or_insert_with(|| toml::Value::Table(Default::default()));
            let Some(policy_tbl) = policy.as_table_mut() else { return; };
            let entry = policy_tbl.entry(code.clone()).or_insert_with(|| toml::Value::Table(Default::default()));
            let Some(entry_tbl) = entry.as_table_mut() else { return; };
            let cd = policy_cooldown.text().trim().to_string();
            if cd.is_empty() { entry_tbl.remove("cooldown"); } else { entry_tbl.insert("cooldown".into(), toml::Value::String(cd)); }
            if let Some(fc) = policy_failure.active_text() { entry_tbl.insert("failure_class".into(), toml::Value::String(fc.to_string())); }
            let mut graph = crate::services::router_graph::graph_from_toml(&value);
            let old = view_c.graph();
            for n in &mut graph.nodes { if let Some(on) = old.nodes.iter().find(|x| x.id == n.id) { n.x = on.x; n.y = on.y; } }
            view_c.set_graph(graph);
            if let Ok(mut o) = original.try_borrow_mut() { *o = value; }
            insp_kind.set_label(&crate::i18n::tf(lang, "ui-router-policy-updated", &[("code", &code)]));
        });
    }
    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    toolbar.set_margin_start(8); toolbar.set_margin_end(8); toolbar.set_margin_top(6); toolbar.set_margin_bottom(6);
    let del = gtk4::Button::with_label(&t.text("ui-router-remove-link"));
    let del_node = gtk4::Button::with_label(&t.text("ui-router-remove-node"));
    let save = gtk4::Button::with_label(&t.text("ui-router-export-error-toml"));
    let status = gtk4::Label::builder().label(reference).halign(gtk4::Align::Start).hexpand(true).wrap(true).selectable(true).css_classes(["dim-label"]).build();
    toolbar.append(&del); toolbar.append(&del_node); toolbar.append(&save); toolbar.append(&status);

    let sim_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    sim_row.set_margin_start(8); sim_row.set_margin_end(8); sim_row.set_margin_bottom(6);
    let sim_status = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-status-placeholder")).width_chars(10).build();
    let sim_provider = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-provider-placeholder")).width_chars(14).build();
    let sim_code = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-code-placeholder")).width_chars(18).build();
    let sim_msg = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-message-placeholder")).hexpand(true).build();
    let sim_btn = gtk4::Button::with_label(&t.text("ui-router-simulate"));
    let sim_out = gtk4::Label::builder().label(&t.text("ui-router-simulation-none")).halign(gtk4::Align::Start).selectable(true).css_classes(["dim-label"]).build();
    sim_row.append(&gtk4::Label::new(Some("Sim:")));
    sim_row.append(&sim_status);
    sim_row.append(&sim_provider);
    sim_row.append(&sim_code);
    sim_row.append(&sim_msg);
    sim_row.append(&sim_btn);
    sim_row.append(&sim_out);
    let show_result = {
        let sim_out = sim_out.clone();
        let view = editor.view.clone();
        move |outcome: &crate::services::router_graph::SimResult| {
            view.clear_sim();
            let Some(code) = &outcome.code else {
                sim_out.set_label(&crate::i18n::t(lang, "ui-router-no-matching-rule"));
                return;
            };
            let rule = outcome.rule_id.as_deref().unwrap_or("fallback");
            let cooldown = outcome.cooldown.as_deref().unwrap_or("–");
            sim_out.set_label(&format!("{rule} → {code} | Cooldown: {cooldown}"));
        }
    };
    let history = Rc::new(ui::simulation_history::History::new(reference, lang, show_result.clone(), {
        let (status, provider, code, message) =
            (sim_status.clone(), sim_provider.clone(), sim_code.clone(), sim_msg.clone());
        move |input| {
            status.set_text(&input.status.map(|value| value.to_string()).unwrap_or_default());
            provider.set_text(input.provider.as_deref().unwrap_or_default());
            code.set_text(&input.body_code);
            message.set_text(&input.text);
        }
    }));
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    let header = adw::HeaderBar::new();
    content.append(&header); content.append(&toolbar); content.append(&sim_row); content.append(&history.root); content.append(&editor.root);
    {
        let view_c = editor.view.clone();
        del.connect_clicked(move |_| { view_c.remove_selected_link(); });
    }
    {
        let view_c = editor.view.clone();
        del_node.connect_clicked(move |_| { view_c.remove_selected_node(); });
    }
    {
        let original = original.clone();
        let view_c = editor.view.clone();
        sim_btn.connect_clicked(move |button| {
            let status_text = sim_status.text();
            let status = match status_text.trim() {
                "" => None,
                text => match text.parse::<i64>() {
                    Ok(status) => Some(status),
                    Err(_) => {
                        view_c.clear_sim();
                        sim_out.set_label(&crate::i18n::t(lang, "ui-router-invalid-http-status"));
                        return;
                    }
                },
            };
            let provider = sim_provider.text().trim().to_string();
            let input = crate::services::router_graph::SimInput {
                status,
                provider: (!provider.is_empty()).then_some(provider),
                body_code: sim_code.text().to_string(),
                text: sim_msg.text().to_string(),
            };
            let graph = view_c.graph();
            let value = match crate::services::router_graph::apply_error_rules_graph(
                original.borrow().clone(), &graph,
            ) {
                Ok(value) => value,
                Err(error) => {
                    view_c.clear_sim();
                    sim_out.set_label(&format!("Simulation error: {error}"));
                    return;
                }
            };
            view_c.clear_sim();
            sim_out.set_label(&crate::i18n::t(lang, "ui-router-simulating"));
            button.set_sensitive(false);
            let button = button.clone();
            let sim_out = sim_out.clone();
            let view = view_c.clone();
            let history = history.clone();
            let show_result = show_result.clone();
            glib::MainContext::default().spawn_local(async move {
                let result = crate::services::router_graph::simulate_error_rules(&value, &input).await;
                button.set_sensitive(true);
                let outcome = match result {
                    Ok(outcome) => outcome,
                    Err(error) => {
                        sim_out.set_label(&format!("Simulation error: {error}"));
                        return;
                    }
                };
                history.record(&input, &outcome);
                show_result(&outcome);
                let Some(code) = outcome.code else { return; };
                let rule_title = outcome.rule_id.map(|id| format!("{id}\n"));
                let code_id = format!("code:{code}");
                let nodes = [
                    graph.nodes.iter().find(|node| node.id == "input"),
                    rule_title.as_ref().and_then(|title| graph.nodes.iter().find(|node| {
                        node.id.starts_with("rule:") && node.title.starts_with(title)
                    })),
                    graph.nodes.iter().find(|node| node.id == code_id),
                ];
                let points: Vec<_> = nodes.into_iter().flatten()
                    .map(|node| (node.x + 120.0, node.y + 40.0))
                    .collect();
                if points.len() >= 2 {
                    view.set_sim_path(points);
                }
            });
        });
    }
    {
        let view = editor.view.clone();
        let original = original.clone();
        let status = status.clone();
        save.connect_clicked(move |button| {
            let updated = match crate::services::router_graph::apply_error_rules_graph(
                original.borrow().clone(), &view.graph(),
            ).and_then(|value| toml::to_string_pretty(&value).map_err(|error| error.to_string())) {
                Ok(text) => text,
                Err(error) => { status.set_label(&error); return; }
            };
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Export error template", gtk4::FileChooserAction::Save,
                Some("error-rules.toml"),
                move |path| match crate::services::templates::write_new(&path, &updated) {
                    Ok(()) => status.set_label(&crate::i18n::tf(lang, "ui-router-exported", &[("path", &path.display().to_string())])),
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    let win = adw::Window::builder().title(&crate::i18n::t(lang, "ui-router-open-error-blueprint")).default_width(1300).default_height(800).content(&content).build();
    if let Some(parent) = parent {
        win.set_transient_for(Some(parent));
    }
    win.present();
}

fn build_settings_page(lang: Lang, settings_path: Option<std::path::PathBuf>, ui_settings: &crate::services::settings::UiSettings, stack: Option<gtk4::Stack>, project: &str) -> gtk4::Box {
    let t = crate::i18n::I18n::new(lang);
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_top(20);
    page.set_margin_bottom(20);
    page.set_margin_start(20);
    page.set_margin_end(20);

    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder()
        .label(&t.text("ui-settings"))
        .halign(gtk4::Align::Start)
        .hexpand(true)
        .css_classes(["title-2"])
        .build();
    top.append(&title);
    if let Some(stack) = stack.clone() {
        let back = gtk4::Button::with_label(&t.text("common-close"));
        back.connect_clicked(move |_| stack.set_visible_child_name("chat"));
        top.append(&back);
    }
    page.append(&top);

    let hint = gtk4::Label::builder()
        .label(&t.text("chat-settings-placeholder"))
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&hint);

    let settings_path_text = settings_path.as_ref().map(|p| p.display().to_string()).unwrap_or_else(|| "-".into());
    let path_label = gtk4::Label::builder()
        .label(&t.format("ui-settings-file-label", &[("path", &settings_path_text)]))
        .halign(gtk4::Align::Start)
        .selectable(true)
        .wrap(true)
        .build();
    page.append(&path_label);

    let core_label = gtk4::Label::builder()
        .label(&t.text("ui-settings-core-config-readonly"))
        .halign(gtk4::Align::Start)
        .selectable(true)
        .wrap(true)
        .build();
    page.append(&core_label);

    let setting_labels = gtk4::SizeGroup::new(gtk4::SizeGroupMode::Horizontal);
    let setting_row = |key: &str| {
        let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 16);
        let label = gtk4::Label::builder()
            .label(t.text(key))
            .xalign(0.0)
            .valign(gtk4::Align::Center)
            .wrap(true)
            .max_width_chars(32)
            .build();
        setting_labels.add_widget(&label);
        row.append(&label);
        row
    };

    let lang_row = setting_row("ui-settings-language-label");
    let lang_names: Vec<&str> = crate::i18n::SUPPORTED_LANGS.iter().map(|l| l.native_name()).collect();
    let lang_combo = gtk4::DropDown::from_strings(&lang_names);
    let current_lang = crate::i18n::Lang::from_code(&ui_settings.language);
    if let Some(idx) = crate::i18n::SUPPORTED_LANGS.iter().position(|l| *l == current_lang) {
        lang_combo.set_selected(idx as u32);
    }
    lang_combo.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-settings-language-label"))]);
    lang_row.append(&lang_combo);
    page.append(&lang_row);

    let dry_run = gtk4::CheckButton::with_label(&t.text("ui-settings-dry-run-default"));
    dry_run.set_active(ui_settings.dry_run_default);
    page.append(&dry_run);

    let ai_settings = gtk4::Expander::new(Some(&t.text("ui-settings-ai-basics")));
    let ai_fields = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    let numeric_entry = |key: &str, value: Option<u32>, default: u32| {
        let label = t.text(key);
        let entry = gtk4::Entry::builder()
            .input_purpose(gtk4::InputPurpose::Digits)
            .text(value.map(|value| value.to_string()).unwrap_or_default())
            .placeholder_text(default.to_string())
            .build();
        entry.set_widget_name(key);
        entry.update_property(&[gtk4::accessible::Property::Label(&label)]);
        entry.set_hexpand(true);
        entry
    };
    let add_map_limit = |key, value, default| {
        let entry = numeric_entry(key, value, default);
        let row = setting_row(key);
        row.append(&entry);
        ai_fields.append(&row);
        entry
    };
    let planner_limit = add_map_limit("ui-settings-planner-map-limit", ui_settings.planner_repo_map_chars, 12_000);
    let coder_limit = add_map_limit("ui-settings-coder-map-limit", ui_settings.coder_repo_map_chars, 6_000);
    let max_context_files = add_map_limit("ui-settings-max-context-files", ui_settings.max_context_files, 12);
    ai_fields.append(&gtk4::Label::builder()
        .label(t.text("ui-settings-map-limit-help")).wrap(true).xalign(0.0).build());
    let automatic = t.text("ui-settings-window-auto");
    let manual = t.text("ui-settings-window-manual");
    let mode_picker = |key: &str| {
        let picker = gtk4::ComboBoxText::new();
        picker.set_widget_name(&format!("{key}-mode"));
        picker.update_property(&[gtk4::accessible::Property::Label(&t.text(key))]);
        picker.append(Some("auto"), &automatic);
        picker.append(Some("manual"), &manual);
        picker
    };
    let add_response = |key: &str, value: Option<u32>| {
        let entry = numeric_entry(key, value, 0);
        entry.set_placeholder_text(None);
        let mode = mode_picker(key);
        let row = setting_row(key);
        row.append(&mode);
        row.append(&entry);
        ai_fields.append(&row);
        mode.connect_changed({
            let entry = entry.clone();
            move |mode| {
                let manual = mode.active_id().as_deref() == Some("manual");
                entry.set_sensitive(manual);
                if !manual {
                    entry.set_text("");
                }
            }
        });
        mode.set_active_id(Some(if value.is_some() { "manual" } else { "auto" }));
        (entry, mode)
    };
    let (planner_response, planner_mode) = add_response("ui-settings-planner-response", ui_settings.planner_response_tokens);
    let (coder_response, coder_mode) = add_response("ui-settings-coder-response", ui_settings.coder_response_tokens);
    let combo = |key: &str| {
        let label = t.text(key);
        let widget = gtk4::ComboBoxText::new();
        widget.set_widget_name(key);
        widget.update_property(&[gtk4::accessible::Property::Label(&label)]);
        widget.set_hexpand(true);
        let row = setting_row(key);
        row.append(&widget);
        ai_fields.append(&row);
        widget
    };
    let provider = combo("ui-settings-context-provider");
    let model = combo("ui-settings-context-model");
    let window = numeric_entry("ui-settings-model-windows", None, 0);
    window.set_placeholder_text(None);
    let window_mode = mode_picker("ui-settings-model-windows");
    let window_row = setting_row("ui-settings-model-windows");
    window_row.append(&window_mode);
    window_row.append(&window);
    ai_fields.append(&window_row);
    window_mode.connect_changed({
        let window = window.clone();
        move |mode| {
            let manual = mode.active_id().as_deref() == Some("manual");
            window.set_sensitive(manual);
            if !manual {
                window.set_text("");
            }
        }
    });
    let remove_override = gtk4::Button::with_label(&t.text("ui-settings-remove-window-override"));
    remove_override.connect_clicked({
        let window_mode = window_mode.clone();
        move |_| { window_mode.set_active_id(Some("auto")); }
    });
    remove_override.set_sensitive(false);
    ai_fields.append(&remove_override);
    let mut choices = ui::project_providers::context_window_choices(project);
    for (id, models) in &ui_settings.model_context_windows {
        let (_, choices) = choices.entry(id.clone()).or_insert_with(|| (id.clone(), Default::default()));
        choices.extend(models.keys().cloned());
    }
    provider.append(Some(""), "");
    model.append(Some(""), "");
    model.set_active(Some(0));
    for (id, (label, models)) in &choices {
        if !models.is_empty() {
            provider.append(Some(id), label);
        }
    }
    let windows = std::rc::Rc::new(std::cell::RefCell::new(ui_settings.model_context_windows.clone()));
    let selected = std::rc::Rc::new(std::cell::RefCell::new(None::<(String, String)>));
    model.connect_changed({
        let provider = provider.downgrade();
        let window = window.clone();
        let window_mode = window_mode.clone();
        let remove_override = remove_override.clone();
        let windows = windows.clone();
        let selected = selected.clone();
        move |model| {
            let key = provider.upgrade().and_then(|provider| provider.active_id()).filter(|id| !id.is_empty())
                .zip(model.active_id().filter(|id| !id.is_empty()))
                .map(|(provider, model)| (provider.to_string(), model.to_string()));
            let value = key.as_ref().and_then(|(provider, model)| {
                windows.borrow().get(provider).and_then(|models| models.get(model)).copied()
            });
            *selected.borrow_mut() = None;
            window_mode.set_sensitive(key.is_some());
            remove_override.set_sensitive(key.is_some());
            window_mode.set_active_id(Some(if value.is_some() { "manual" } else { "auto" }));
            window.set_sensitive(key.is_some() && value.is_some());
            window.set_text(&value.map(|value| value.to_string()).unwrap_or_default());
            *selected.borrow_mut() = key;
        }
    });
    window.connect_changed({
        let windows = windows.clone();
        let selected = selected.clone();
        move |entry| {
            let key = selected.borrow();
            let Some((id, model)) = key.as_ref() else { return; };
            let text = entry.text();
            if text.trim().is_empty() {
                let mut windows = windows.borrow_mut();
                if let Some(models) = windows.get_mut(id) {
                    models.remove(model);
                    if models.is_empty() {
                        windows.remove(id);
                    }
                }
            } else if let Ok(value) = text.trim().parse::<std::num::NonZeroU32>() {
                windows.borrow_mut().entry(id.clone()).or_default().insert(model.clone(), value.get());
            }
        }
    });
    provider.connect_changed(move |provider| {
        model.remove_all();
        model.append(Some(""), "");
        if let Some((_, models)) = provider.active_id().and_then(|id| choices.get(id.as_str())) {
            for id in models {
                model.append(Some(id), id);
            }
        }
        model.set_active(Some(0));
    });
    window.set_sensitive(false);
    window_mode.set_sensitive(false);
    window_mode.set_active_id(Some("auto"));
    provider.set_active(Some(0));
    ai_fields.append(&gtk4::Label::builder().label(t.text("ui-settings-model-windows-help"))
        .wrap(true).xalign(0.0).build());
    ai_settings.set_child(Some(&ai_fields));
    page.append(&ai_settings);

    let catalog_row = setting_row("providers-catalog-directory");
    let catalog_directory = gtk4::Entry::builder()
        .placeholder_text(&t.text("ui-settings-routers-dir-placeholder"))
        .text(ui_settings.provider_catalog_dir.as_deref().and_then(std::path::Path::to_str).unwrap_or_default())
        .build();
    catalog_directory.update_property(&[gtk4::accessible::Property::Label(&t.text("providers-catalog-directory"))]);
    catalog_directory.set_hexpand(true);
    catalog_row.append(&catalog_directory);
    page.append(&catalog_row);

    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    save.set_halign(gtk4::Align::Start);
    page.append(&save);

    let status = gtk4::Label::builder().label("").halign(gtk4::Align::Start).css_classes(["dim-label"]).build();
    page.append(&status);

    let settings_path_c = settings_path.clone();
    let invalid_catalog = t.text("providers-catalog-directory-unavailable");
    save.connect_clicked(move |_| {
        let selected_lang = crate::i18n::SUPPORTED_LANGS.get(lang_combo.selected() as usize).copied().unwrap_or(crate::i18n::Lang::Fi);
        let lang_code = selected_lang.code().to_string();
        if let Some(path) = &settings_path_c {
            let mut settings = crate::services::settings::load_settings(path);
            let text = catalog_directory.text();
            let directory = (!text.trim().is_empty()).then(|| std::path::PathBuf::from(text.trim()));
            if let Some(directory) = &directory {
                if !crate::services::settings::resolve_catalog_dir(path, directory).is_dir() {
                    status.set_label(&invalid_catalog);
                    return;
                }
            }
            let parse_limit = |entry: &gtk4::Entry| {
                let text = entry.text();
                if text.trim().is_empty() {
                    Ok(None)
                } else {
                    text.trim().parse::<u32>().map(Some)
                }
            };
            let (Ok(planner), Ok(coder), Ok(max_files)) = (parse_limit(&planner_limit), parse_limit(&coder_limit), parse_limit(&max_context_files)) else {
                status.set_label(&crate::i18n::t(selected_lang, "ui-settings-map-limit-invalid"));
                return;
            };
            if matches!(max_files, Some(0)) {
                status.set_label(&crate::i18n::t(selected_lang, "ui-settings-map-limit-invalid"));
                return;
            }
            let (Ok(planner_tokens), Ok(coder_tokens)) = (parse_limit(&planner_response), parse_limit(&coder_response)) else {
                status.set_label(&crate::i18n::t(selected_lang, "ui-settings-response-invalid"));
                return;
            };
            if (planner_mode.active_id().as_deref() == Some("manual") && planner_tokens.unwrap_or(0) == 0)
                || (coder_mode.active_id().as_deref() == Some("manual") && coder_tokens.unwrap_or(0) == 0)
            {
                status.set_label(&crate::i18n::t(selected_lang, "ui-settings-response-invalid"));
                return;
            }
            let value = window.text();
            if window_mode.active_id().as_deref() == Some("manual") && value.trim().parse::<std::num::NonZeroU32>().is_err() {
                status.set_label(&crate::i18n::t(selected_lang, "ui-settings-response-invalid"));
                return;
            }
            settings.planner_response_tokens = planner_tokens;
            settings.coder_response_tokens = coder_tokens;
            settings.model_context_windows = windows.borrow().clone();
            settings.planner_repo_map_chars = planner;
            settings.coder_repo_map_chars = coder;
            settings.max_context_files = max_files;
            settings.provider_catalog_dir = directory;
            settings.language = lang_code;
            settings.dry_run_default = dry_run.is_active();
            match crate::services::settings::save_settings(path, &settings) {
                Ok(()) => status.set_label(&crate::i18n::tf(selected_lang, "ui-settings-saved-path", &[("path", &path.display().to_string())])),
                Err(e) => status.set_label(&crate::i18n::tf(selected_lang, "ui-settings-save-failed", &[("error", &e.to_string())])),
            }
        } else {
            status.set_label(&crate::i18n::t(selected_lang, "ui-settings-path-missing"));
        }
    });

    let note = gtk4::Label::builder()
        .label(&t.text("ui-settings-language-restart-hint"))
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&note);

    page
}
fn load_recent_into_state(state: &SharedState) {
    if let Some(path) = projects::default_state_file() {
        let recent = projects::load_recent_projects(&path)
            .into_iter()
            .map(|p| p.path)
            .collect::<Vec<_>>();
        state.borrow_mut().recent_projects = recent;
    }
}

fn refresh_sidebar(sidebar: &SidebarParts, state: &SharedState, lang: Lang) {
    let recent = state.borrow().recent_projects.clone();
    sidebar.set_recent_projects(&recent, &crate::i18n::t(lang, "chat-no-recent-projects"));
}

fn read_history() -> std::io::Result<Vec<LogEntry>> {
    match state_store::default_log_file() {
        Some(path) => state_store::read_jsonl(&path),
        None => Ok(Vec::new()),
    }
}

fn append_history(entry: &LogEntry) -> std::io::Result<()> {
    let path = state_store::default_log_file()
        .ok_or_else(|| std::io::Error::other("Chat history directory is unavailable"))?;
    state_store::append_jsonl(&path, entry)
}

fn choose_chat_attachment(parent: &adw::ApplicationWindow, state: &SharedState, chat: &ChatView, lang: Lang) {
    let (project, conversation) = {
        let state = state.borrow();
        (state.active_project.clone(), state.conversation_id.clone())
    };
    let dialog = gtk4::FileChooserDialog::new(
        Some(&crate::i18n::t(lang, "chat-attach-text")),
        Some(parent),
        gtk4::FileChooserAction::Open,
        &[(&crate::i18n::t(lang, "common-cancel"), gtk4::ResponseType::Cancel), (&crate::i18n::t(lang, "chat-attach-text"), gtk4::ResponseType::Accept)],
    );
    dialog.set_modal(true);
    let chat = chat.clone();
    let role = crate::i18n::t(lang, "chat-attach-text");
    dialog.connect_response(move |dialog, response| {
        if response == gtk4::ResponseType::Accept {
            if let Some(path) = dialog.file().and_then(|file| file.path()) {
                let name = path.file_name().unwrap_or_default().to_string_lossy();
                let result = state_store::read_text_attachment(&path).and_then(|text| {
                    let text = format!("{name}\n\n{text}");
                    save_chat_message(&project, conversation.as_deref(), "attachment", "attachment", &text)?;
                    chat.append_message(&role, &state_store::redact_basic(&text));
                    Ok(())
                });
                if let Err(err) = result {
                    chat.append_message("error", &err.to_string());
                }
            }
        }
        dialog.close();
    });
    dialog.show();
}

fn select_project(
    path: String,
    state: &SharedState,
    chat_list: &gtk4::ListBox,
    new_chat: &gtk4::Button,
    chat: &ChatView,
    lang: Lang,
) {
    {
        let mut state = state.borrow_mut();
        if state.active_project.as_deref() != Some(&path) {
            state.active_project = Some(path.clone());
            // Default to newest named conversation; avoid auto-loading legacy unnamed bucket.
            let next = read_history().ok().and_then(|entries| {
                state_store::project_entries(&entries, Some(path.as_str()))
                    .filter(|entry| entry.kind == "conversation")
                    .filter_map(|entry| entry.conversation_id.clone())
                    .last()
            });
            state.conversation_id = next;
        }
    }
    new_chat.set_sensitive(true);
    refresh_conversations(chat_list, state, lang, chat);
    if state.borrow().conversation_id.is_some() {
        load_chat_history(chat, state, lang);
    } else {
        chat.clear();
        chat_list.unselect_all();
    }
}

fn refresh_conversations(list: &gtk4::ListBox, state: &SharedState, lang: Lang, chat: &ChatView) {
    while let Some(child) = list.first_child() {
        list.remove(&child);
    }
    let Ok(entries) = read_history() else { return; };
    let (project, active_id) = {
        let st = state.borrow();
        (st.active_project.clone(), st.conversation_id.clone())
    };
    let project_ref = project.as_deref();
    let add_row = |id: Option<String>, title: String| {
        let row = gtk4::ListBoxRow::new();
        row.set_widget_name(id.as_deref().unwrap_or_default());
        let box_ = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        box_.set_margin_top(4);
        box_.set_margin_bottom(4);
        box_.set_margin_start(8);
        box_.set_margin_end(4);
        let label = gtk4::Label::builder()
            .label(&title)
            .xalign(0.0)
            .hexpand(true)
            .ellipsize(gtk4::pango::EllipsizeMode::End)
            .build();
        box_.append(&label);

        if let Some(conversation_id) = id.clone() {
            let menu = gtk4::gio::Menu::new();
            menu.append(Some(&crate::i18n::t(lang, "chat-rename-conversation")), Some("conv.rename"));
            menu.append(Some(&crate::i18n::t(lang, "chat-delete-conversation")), Some("conv.delete"));
            let options = gtk4::MenuButton::builder()
                .icon_name("view-more-symbolic")
                .tooltip_text(&crate::i18n::t(lang, "chat-conversation-options"))
                .valign(gtk4::Align::Center)
                .css_classes(["flat"])
                .menu_model(&menu)
                .build();
            options.update_property(&[gtk4::accessible::Property::Label(
                &crate::i18n::t(lang, "chat-conversation-options"),
            )]);
            options.update_property(&[gtk4::accessible::Property::Description(
                &crate::i18n::t(lang, "chat-conversation-options"),
            )]);

            let actions = gtk4::gio::SimpleActionGroup::new();
            let rename_action = gtk4::gio::SimpleAction::new("rename", None);
            {
                let list = list.clone();
                let state = state.clone();
                let chat = chat.clone();
                let project = project.clone();
                let conversation_id = conversation_id.clone();
                let title = title.clone();
                rename_action.connect_activate(move |_, _| {
                    let Some(root) = list.root().and_downcast::<gtk4::Window>() else { return; };
                    let dialog = gtk4::Dialog::with_buttons(
                        Some(&crate::i18n::t(lang, "chat-rename-conversation-title")),
                        Some(&root),
                        gtk4::DialogFlags::MODAL | gtk4::DialogFlags::DESTROY_WITH_PARENT,
                        &[
                            (&crate::i18n::t(lang, "common-cancel"), gtk4::ResponseType::Cancel),
                            (&crate::i18n::t(lang, "chat-rename-conversation"), gtk4::ResponseType::Accept),
                        ],
                    );
                    let content = dialog.content_area();
                    content.set_spacing(8);
                    content.set_margin_top(12);
                    content.set_margin_bottom(12);
                    content.set_margin_start(12);
                    content.set_margin_end(12);
                    let entry = gtk4::Entry::builder()
                        .text(&title)
                        .placeholder_text(&crate::i18n::t(lang, "chat-conversation-name"))
                        .activates_default(true)
                        .build();
                    entry.update_property(&[gtk4::accessible::Property::Label(
                        &crate::i18n::t(lang, "chat-conversation-name"),
                    )]);
                    content.append(&entry);
                    dialog.set_default_response(gtk4::ResponseType::Accept);
                    let list = list.clone();
                    let state = state.clone();
                    let chat = chat.clone();
                    let project = project.clone();
                    let conversation_id = conversation_id.clone();
                    dialog.connect_response(move |dialog, response| {
                        if response == gtk4::ResponseType::Accept {
                            let new_title = entry.text().trim().to_string();
                            let mut meta = state_store::get_conversation_meta(project.as_deref(), &conversation_id);
                            meta.title = (!new_title.is_empty()).then_some(new_title);
                            let _ = state_store::set_conversation_meta(project.as_deref(), &conversation_id, meta);
                            refresh_conversations(&list, &state, lang, &chat);
                        }
                        dialog.close();
                    });
                    dialog.present();
                });
            }
            let delete_action = gtk4::gio::SimpleAction::new("delete", None);
            {
                let list = list.clone();
                let state = state.clone();
                let chat = chat.clone();
                let project = project.clone();
                let conversation_id = conversation_id.clone();
                delete_action.connect_activate(move |_, _| {
                    let Some(root) = list.root().and_downcast::<gtk4::Window>() else { return; };
                    let dialog = gtk4::MessageDialog::builder()
                        .transient_for(&root)
                        .modal(true)
                        .message_type(gtk4::MessageType::Warning)
                        .text(&crate::i18n::t(lang, "chat-delete-conversation"))
                        .secondary_text(&crate::i18n::t(lang, "chat-delete-conversation-confirm"))
                        .build();
                    dialog.add_button(&crate::i18n::t(lang, "common-cancel"), gtk4::ResponseType::Cancel);
                    dialog.add_button(&crate::i18n::t(lang, "chat-delete-conversation"), gtk4::ResponseType::Accept);
                    let list = list.clone();
                    let state = state.clone();
                    let chat = chat.clone();
                    let project = project.clone();
                    let conversation_id = conversation_id.clone();
                    dialog.connect_response(move |dialog, response| {
                        if response == gtk4::ResponseType::Accept {
                            let _ = state_store::delete_conversation(project.as_deref(), &conversation_id);
                            let was_active = state.borrow().conversation_id.as_deref() == Some(&conversation_id);
                            if was_active {
                                // Select newest remaining named conversation, if any.
                                let next = read_history().ok().and_then(|entries| {
                                    state_store::project_entries(&entries, project.as_deref())
                                        .filter(|entry| entry.kind == "conversation")
                                        .filter_map(|entry| entry.conversation_id.clone())
                                        .last()
                                });
                                state.borrow_mut().conversation_id = next;
                            }
                            refresh_conversations(&list, &state, lang, &chat);
                            if was_active && state.borrow().conversation_id.is_none() {
                                chat.clear();
                                list.unselect_all();
                            } else {
                                load_chat_history(&chat, &state, lang);
                            }
                        }
                        dialog.close();
                    });
                    dialog.present();
                });
            }
            actions.add_action(&rename_action);
            actions.add_action(&delete_action);
            options.insert_action_group("conv", Some(&actions));
            box_.append(&options);

            // Right-click menu.
            let gesture = gtk4::GestureClick::new();
            gesture.set_button(3);
            let options_for_gesture = options.clone();
            gesture.connect_pressed(move |_, _, _, _| {
                options_for_gesture.emit_activate();
            });
            row.add_controller(gesture);
        }

        row.set_child(Some(&box_));
        list.append(&row);
        if active_id.as_deref().is_some() && active_id.as_deref() == id.as_deref() {
            list.select_row(Some(&row));
        }
    };
    for (index, entry) in state_store::project_entries(&entries, project_ref)
        .filter(|entry| entry.kind == "conversation")
        .enumerate()
    {
        if let Some(id) = entry.conversation_id.as_deref() {
            let meta = state_store::get_conversation_meta(project_ref, id);
            let title = meta.title.filter(|t| !t.trim().is_empty()).unwrap_or_else(|| {
                format!("{} {}", &crate::i18n::t(lang, "chat-planning-chat"), index + 1)
            });
            add_row(Some(id.to_string()), title);
        }
    }
}

fn load_chat_history(chat: &ChatView, state: &SharedState, lang: Lang) {
    chat.clear();
    let entries = match read_history() {
        Ok(entries) => entries,
        Err(err) => {
            chat.append_message("error", &err.to_string());
            return;
        }
    };
    let state = state.borrow();
    for msg in state_store::conversation_messages(
        &entries,
        state.active_project.as_deref(),
        state.conversation_id.as_deref(),
    ) {
        let role = match msg.role.as_str() {
            "user" => &crate::i18n::t(lang, "ui-you"),
            "attachment" => &crate::i18n::t(lang, "chat-attach-text"),
            role => role,
        };
        chat.append_message(role, &msg.text);
    }
}

fn open_new_project_window(
    parent: adw::ApplicationWindow,
    state: SharedState,
    sidebar: SidebarParts,
    status: gtk4::Label,
    chat: ChatView,
    composer: ComposerParts,
    lang: Lang,
) {
    let win = adw::Window::builder()
        .transient_for(&parent)
        .modal(true)
        .title(&crate::i18n::t(lang, "chat-new-project-window-title"))
        .default_width(560)
        .default_height(360)
        .build();

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    content.set_margin_top(16);
    content.set_margin_bottom(16);
    content.set_margin_start(16);
    content.set_margin_end(16);

    let title = gtk4::Label::builder()
        .label(&crate::i18n::t(lang, "chat-new-project-heading"))
        .halign(gtk4::Align::Start)
        .css_classes(["title-3"])
        .build();
    content.append(&title);

    let path_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let path_entry = gtk4::Entry::builder()
        .hexpand(true)
        .placeholder_text(&crate::i18n::t(lang, "ui-project-folder-placeholder"))
        .build();
    let t_common = crate::i18n::I18n::new(lang);
    let browse = gtk4::Button::with_label(&crate::i18n::t(lang, "chat-browse"));
    browse.set_tooltip_text(Some(&t_common.text("common-browse-hint")));
    browse.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(lang, "chat-browse"))]);
    browse.update_property(&[gtk4::accessible::Property::Description(&t_common.text("common-browse-hint"))]);
    path_row.append(&path_entry);
    path_row.append(&browse);
    content.append(&path_row);

    let name_entry = gtk4::Entry::builder()
        .placeholder_text(&crate::i18n::t(lang, "chat-project-name-placeholder"))
        .build();
    content.append(&name_entry);

    let init_git = gtk4::CheckButton::with_label(&crate::i18n::t(lang, "ui-init-git"));
    init_git.set_active(true);
    let create_config = gtk4::CheckButton::with_label(&crate::i18n::t(lang, "ui-create-config"));
    create_config.set_active(false);
    let structure_label = crate::i18n::t(lang, "ui-new-project-structure");
    let profiles = crate::services::scaffold::PROFILES;
    let profile_names = [
        "ui-structure-python-minimal", "ui-structure-python-modular", "ui-structure-rust",
        "ui-structure-monorepo", "ui-structure-custom",
    ].map(|key| crate::i18n::t(lang, key));
    let structure_picker = gtk4::DropDown::from_strings(&profile_names.each_ref().map(String::as_str));
    let default_structure = crate::services::settings::ScaffoldSettings::default();
    if let Some(position) = profiles.iter().position(|profile| *profile == default_structure.profile) {
        structure_picker.set_selected(position as u32);
    }
    structure_picker.update_property(&[gtk4::accessible::Property::Label(&structure_label)]);
    content.append(&gtk4::Label::builder().label(&structure_label).xalign(0.0).build());
    content.append(&structure_picker);
    let create_gitignore = gtk4::CheckButton::with_label(&crate::i18n::t(lang, "ui-create-gitignore"));
    create_gitignore.set_active(true);
    let create_templates = gtk4::CheckButton::with_label(&crate::i18n::t(lang, "ui-create-templates"));
    create_templates.set_active(true);
    content.append(&init_git);
    content.append(&create_config);
    content.append(&create_gitignore);
    content.append(&create_templates);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    actions.set_halign(gtk4::Align::End);
    let cancel = gtk4::Button::with_label(&t_common.text("common-cancel"));
    cancel.set_tooltip_text(Some(&t_common.text("common-cancel-hint")));
    cancel.update_property(&[gtk4::accessible::Property::Label(&t_common.text("common-cancel"))]);
    cancel.update_property(&[gtk4::accessible::Property::Description(&t_common.text("common-cancel-hint"))]);
    let create = gtk4::Button::with_label(&crate::i18n::t(lang, "chat-create-project"));
    create.set_tooltip_text(Some(&t_common.text("common-add-hint")));
    create.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(lang, "chat-create-project"))]);
    create.update_property(&[gtk4::accessible::Property::Description(&t_common.text("common-add-hint"))]);
    create.add_css_class("suggested-action");
    actions.append(&cancel);
    actions.append(&create);
    content.append(&actions);

    let toolbar = adw::ToolbarView::new();
    toolbar.add_top_bar(&adw::HeaderBar::new());
    toolbar.set_content(Some(&content));
    win.set_content(Some(&toolbar));

    {
        let win2 = win.clone();
        cancel.connect_clicked(move |_| win2.close());
    }
    {
        let parent2 = parent.clone();
        let path_entry2 = path_entry.clone();
        let s_browse = lang;
        browse.connect_clicked(move |_| {
            let dialog = gtk4::FileChooserDialog::new(
                Some(crate::i18n::t(s_browse, "chat-choose-project-folder")),
                Some(&parent2),
                gtk4::FileChooserAction::SelectFolder,
                &[
                    (&crate::i18n::t(s_browse, "common-cancel"), gtk4::ResponseType::Cancel),
                    (&crate::i18n::t(s_browse, "chat-choose-folder-accept"), gtk4::ResponseType::Accept),
                ],
            );
            dialog.set_modal(true);
            let pe = path_entry2.clone();
            dialog.connect_response(move |d, response| {
                if response == gtk4::ResponseType::Accept {
                    if let Some(file) = d.file() {
                        if let Some(path) = file.path() {
                            pe.set_text(&path.display().to_string());
                        }
                    }
                }
                d.close();
            });
            dialog.show();
        });
    }
    {
        let win2 = win.clone();
        let s_create = lang;
        create.connect_clicked(move |_| {
            let path = path_entry.text().trim().to_string();
            if path.is_empty() {
                return;
            }
            let project_path = std::path::PathBuf::from(&path);
            if let Err(e) = std::fs::create_dir_all(&project_path) {
                chat.append_message("error", &format!("{}: {e}", crate::i18n::t(s_create, "chat-project-folder-create-failed")));
                return;
            }

            let git_dir = project_path.join(".git");
            if init_git.is_active() && !git_dir.exists() {
                let out = std::process::Command::new("git")
                    .arg("init")
                    .current_dir(&project_path)
                    .output();
                match out {
                    Ok(o) if o.status.success() => chat.append_message("system", &crate::i18n::t(s_create, "chat-git-initialized")),
                    Ok(o) => chat.append_message("error", &format!("{}: {}", &crate::i18n::t(s_create, "chat-git-init-failed"), String::from_utf8_lossy(&o.stderr))),
                    Err(e) => chat.append_message("error", &format!("{}: {e}", &crate::i18n::t(s_create, "chat-git-init-failed"))),
                }
            }

            if create_config.is_active() {
                let cfg = project_path.join("config.toml");
                if !cfg.exists() {
                    let _ = std::fs::write(&cfg, crate::i18n::t(lang, "chat-config-template-comment") + "\n");
                    chat.append_message("system", &crate::i18n::t(s_create, "chat-config-created"));
                }
            }

            let display_name = {
                let name = name_entry.text().trim().to_owned();
                if name.is_empty() { projects::project_name_from_path(&path) } else { name }
            };
            let mut project_settings = crate::services::project_settings::load_project_settings(&path);
            project_settings.name = display_name.clone();
            if let Some(profile) = profiles.get(structure_picker.selected() as usize) {
                project_settings.structure.profile = (*profile).to_owned();
            }
            if let Err(error) = crate::services::project_settings::save_project_settings(&project_settings) {
                chat.append_message("error", &crate::i18n::tf(s_create, "ui-project-settings-save-error", &[("error", &error.to_string())]));
                return;
            }

            let plan = crate::services::scaffold::plan(&path, &project_settings.structure);
            let created = crate::services::scaffold::create_missing_in(&path, &plan);
            let failed: Vec<_> = plan.missing.iter().filter(|folder| !created.contains(folder))
                .map(String::as_str).collect();
            if !failed.is_empty() {
                chat.append_message("error", &crate::i18n::tf(s_create, "ui-project-create-structure-failed", &[("paths", &failed.join(", "))]));
            }
            if create_gitignore.is_active() {
                let message = if plan.gitignore_missing.is_empty() {
                    "chat-gitignore-already-ok"
                } else if crate::services::scaffold::apply_gitignore(&plan) {
                    "chat-gitignore-created"
                } else {
                    "ui-gitignore-save-failed"
                };
                chat.append_message("system", &crate::i18n::t(s_create, message));
            }
            if create_templates.is_active() {
                let created_templates = crate::services::scaffold::apply_templates(&path, &plan);
                let message = if created_templates.is_empty() {
                    "chat-templates-already-ok"
                } else {
                    "chat-templates-created"
                };
                chat.append_message("system", &crate::i18n::t(s_create, message));
            }

            {
                let mut st = state.borrow_mut();
                st.recent_projects.retain(|p| p != &path);
                st.recent_projects.insert(0, path.clone());
                st.recent_projects.truncate(20);
            }
            if let Some(state_file) = projects::default_state_file() {
                let _ = projects::add_recent_project(
                    &state_file,
                    ProjectEntry { path: path.clone(), name: display_name.clone(), last_opened: Some(now_ts()) },
                    20,
                );
            }

            status.set_label(&format!("{}: {path} ({})", crate::i18n::t(s_create, "chat-project-prefix"), crate::i18n::t(s_create, "chat-dry-run")));
            select_project(path.clone(), &state, &sidebar.chat_list, &sidebar.new_chat_button, &chat, s_create);
            composer.clear();
            chat.append_message("system", &format!("{}: {display_name} ({path})", crate::i18n::t(s_create, "chat-new-project-created")));
            refresh_sidebar(&sidebar, &state, s_create);
            win2.close();
        });
    }

    win.present();
}
fn choose_project_folder(
    window: adw::ApplicationWindow,
    state: SharedState,
    sidebar: SidebarParts,
    status: gtk4::Label,
    chat: ChatView,
    composer: ComposerParts,
    lang: Lang,
) {
    let dialog = gtk4::FileChooserDialog::new(
        Some(&crate::i18n::t(lang, "chat-open-project")),
        Some(&window),
        gtk4::FileChooserAction::SelectFolder,
        &[
            (&crate::i18n::t(lang, "common-cancel"), gtk4::ResponseType::Cancel),
            (&crate::i18n::t(lang, "chat-choose-folder-accept"), gtk4::ResponseType::Accept),
        ],
    );
    dialog.set_modal(true);
    dialog.connect_response(move |d, response| {
        if response == gtk4::ResponseType::Accept {
            if let Some(file) = d.file() {
                if let Some(path) = file.path() {
                    let path_str = path.display().to_string();
                    {
                        let mut st = state.borrow_mut();
                        st.recent_projects.retain(|p| p != &path_str);
                        st.recent_projects.insert(0, path_str.clone());
                        st.recent_projects.truncate(20);
                    }
                    if let Some(state_file) = projects::default_state_file() {
                        let _ = projects::add_recent_project(
                            &state_file,
                            ProjectEntry { path: path_str.clone(), name: projects::project_name_from_path(&path_str), last_opened: Some(now_ts()) },
                            20,
                        );
                    }
                    status.set_label(&format!("{}: {path_str} ({})", &crate::i18n::t(lang, "chat-project-prefix"), &crate::i18n::t(lang, "chat-dry-run")));
                    select_project(path_str, &state, &sidebar.chat_list, &sidebar.new_chat_button, &chat, lang);
                    composer.clear();
                    refresh_sidebar(&sidebar, &state, lang);
                }
            }
        }
        d.close();
    });
    dialog.show();
}

fn save_chat_plan(state: &SharedState, lang: Lang) -> Result<String, String> {
    let state = state.borrow();
    let project = state.active_project.as_deref()
        .ok_or_else(|| crate::i18n::t(lang, "chat-select-project-first"))?;
    let history = read_history().map_err(|error| error.to_string())?;
    let reply = state_store::conversation_messages(
        &history, Some(project), state.conversation_id.as_deref(),
    ).filter(|message| message.role == "assistant" && message.kind == "chat")
        .last().ok_or_else(|| crate::i18n::t(lang, "chat-plan-missing"))?;
    let path = state_store::save_project_plan(std::path::Path::new(project), &reply.text)
        .map_err(|error| error.to_string())?;
    Ok(crate::i18n::tf(lang, "chat-plan-saved", &[("path", &path.display().to_string())]))
}

fn handle_user_input(text: String, state: SharedState, run_state: SharedRunState, chat: ChatView, status: gtk4::Label, lang: Lang, sidebar: &gtk4::Widget) {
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
                start_mcp_memory_search(query, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemorySave { content, title, tags } => {
                start_mcp_memory_save(content, title, tags, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryRead { id } => {
                start_mcp_memory_read(id, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryAsk { question } => {
                start_mcp_memory_ask(question, project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemorySpaces => {
                start_mcp_memory_spaces(project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
            }
            Command::MemoryTools => {
                start_mcp_memory_tools(project.clone(), conversation.clone(), chat.clone(), status.clone(), lang);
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

fn present_planning_prompt(parent: &gtk4::Window, lang: Lang) {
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

fn start_model_chat(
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
    if let Ok(entries) = read_history() {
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
                let server = mcp_server_from_settings(&s);
                let space_id = ensure_mcp_space(&server, &path, &mut s).await.ok().flatten();
                if let Ok(tool) = resolve_mcp_tool(&server, s.mcp.tool_search.as_deref(), &["search_memories", "search", "memory_search"]).await {
                    let mut args = serde_json::json!({"query": user_text_for_memory, "limit": 3});
                    if let Some(space_id) = space_id { args["spaceId"] = serde_json::json!(space_id); }
                    if let Ok(value) = crate::services::mcp_client::call_tool(&server, &tool, args).await {
                        let mem = format_mcp_search_result(&value);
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

fn load_mcp_settings() -> Result<(std::path::PathBuf, crate::services::settings::UiSettings), String> {
    let Some(path) = crate::services::settings::default_settings_file() else {
        return Err("No settings file".into());
    };
    let settings = crate::services::settings::load_settings(&path);
    if !settings.mcp.enabled {
        return Err("MCP is not enabled in settings".into());
    }
    if settings.mcp.url.as_deref().unwrap_or("").trim().is_empty() {
        return Err("MCP server URL is missing".into());
    }
    Ok((path, settings))
}

fn mcp_server_from_settings(settings: &crate::services::settings::UiSettings) -> crate::services::mcp_client::McpServer {
    let mcp = &settings.mcp;
    crate::services::mcp_client::McpServer {
        name: mcp.name.clone().unwrap_or_else(|| "mcp".into()),
        url: mcp.url.clone().unwrap_or_default(),
        bearer_env: mcp.api_key_env.clone(),
        env_file: mcp.env_file.clone(),
    }
}

async fn ensure_mcp_space(
    server: &crate::services::mcp_client::McpServer,
    settings_path: &std::path::PathBuf,
    settings: &mut crate::services::settings::UiSettings,
) -> Result<Option<String>, String> {
    let configured = settings.mcp.space_id.clone().filter(|s| !s.trim().is_empty());
    let space_name = settings.mcp.space_name.clone().filter(|s| !s.trim().is_empty()).unwrap_or_else(|| "Forgepath Memory".to_string());

    // If configured, verify it still exists by listing spaces (MCP has no get_space tool).
    if let Some(space_id) = configured.clone() {
        let listed = crate::services::mcp_client::call_tool(server, "list_spaces", serde_json::json!({})).await;
        if let Ok(value) = listed {
            if let Some(spaces) = extract_spaces(&value) {
                if spaces.iter().any(|s| s.uuid.as_deref() == Some(space_id.as_str())) {
                    return Ok(Some(space_id));
                }
                // Stale/missing configured ID: fall through to resolve by name.
            } else {
                // Couldn't parse list; keep configured ID to avoid destructive surprises.
                return Ok(Some(space_id));
            }
        } else {
            // Listing failed; keep configured ID.
            return Ok(Some(space_id));
        }
    }

    // Resolve by name.
    let listed = crate::services::mcp_client::call_tool(server, "list_spaces", serde_json::json!({})).await?;
    let spaces = extract_spaces(&listed).ok_or_else(|| {
        let raw = crate::services::mcp_client::extract_text_content(&listed);
        let sample: String = raw.chars().take(300).collect();
        format!("MCP list_spaces returned an invalid response: {sample}")
    })?;
    let matches: Vec<_> = spaces.into_iter().filter(|s| s.name.as_deref() == Some(space_name.as_str()) && s.uuid.as_deref().is_some()).collect();
    if matches.len() == 1 {
        let uuid = matches[0].uuid.clone().unwrap();
        settings.mcp.space_id = Some(uuid.clone());
        let _ = crate::services::settings::save_settings(settings_path, settings);
        return Ok(Some(uuid));
    }
    if matches.len() > 1 {
        return Err(format!("Multiple MyMemory spaces named '{space_name}' found; set mcp.space_id manually"));
    }

    // Create.
    let created = crate::services::mcp_client::call_tool(server, "create_space", serde_json::json!({"spaceName": space_name, "isPublic": false})).await?;
    let uuid = extract_created_space_id(&created).ok_or("MCP create_space did not return a space UUID")?;
    settings.mcp.space_id = Some(uuid.clone());
    let _ = crate::services::settings::save_settings(settings_path, settings);
    Ok(Some(uuid))
}

#[derive(Clone, Debug, Default)]
struct SpaceInfo { uuid: Option<String>, name: Option<String> }

fn extract_spaces(value: &serde_json::Value) -> Option<Vec<SpaceInfo>> {
    let v = unwrap_mcp_json(value);
    let arr = v.get("spaces").and_then(|v| v.as_array())
        .or_else(|| v.get("data").and_then(|v| v.as_array()))
        .or_else(|| v.as_array())
        .cloned()?;
    Some(arr.into_iter().map(|s| {
        if let Some(name) = s.as_str() {
            return SpaceInfo { uuid: Some(name.to_string()), name: Some(name.to_string()) };
        }
        SpaceInfo {
            uuid: s.get("uuid").and_then(|v| v.as_str())
                .or_else(|| s.get("spaceId").and_then(|v| v.as_str()))
                .or_else(|| s.get("id").and_then(|v| v.as_str()))
                .map(|s| s.to_string()),
            name: s.get("name").and_then(|v| v.as_str())
                .or_else(|| s.get("spaceName").and_then(|v| v.as_str()))
                .or_else(|| s.get("title").and_then(|v| v.as_str()))
                .map(|s| s.to_string()),
        }
    }).collect())
}

fn extract_created_space_id(value: &serde_json::Value) -> Option<String> {
    let v = unwrap_mcp_json(value);
    v.get("uuid").and_then(|v| v.as_str())
        .or_else(|| v.get("id").and_then(|v| v.as_str()))
        .or_else(|| v.get("space").and_then(|s| s.get("uuid")).and_then(|v| v.as_str()))
        .map(|s| s.to_string())
}

fn unwrap_mcp_json(value: &serde_json::Value) -> serde_json::Value {
    // Sometimes MCP content text contains JSON.
    let text = crate::services::mcp_client::extract_text_content(value);
    if let Ok(v) = serde_json::from_str::<serde_json::Value>(text.trim()) {
        return v;
    }
    value.clone()
}

fn start_mcp_memory_search(query: String, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (settings_path, mut settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured")));
            return;
        }
    };
    let server = mcp_server_from_settings(&settings);
    let configured = settings.mcp.tool_search.clone();
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let space_id = match ensure_mcp_space(&server, &settings_path, &mut settings).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let tool = match resolve_mcp_tool(&server, configured.as_deref(), &["search_memories", "search", "memory_search"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let mut args = serde_json::json!({"query": query, "limit": 5});
        if let Some(space_id) = space_id {
            args["spaceId"] = serde_json::json!(space_id);
        }
        let result = crate::services::mcp_client::call_tool(&server, &tool, args).await;
        match result {
            Ok(value) => {
                let text = format_mcp_search_result(&value);
                chat_done.append_message("mcp/memory", &text);
                log_chat(&project, conversation.as_deref(), "assistant", "mcp_search", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

fn start_mcp_memory_save(content: String, title: Option<String>, tags: Vec<String>, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (settings_path, mut settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured")));
            return;
        }
    };
    let server = mcp_server_from_settings(&settings);
    let configured = settings.mcp.tool_save.clone();
    status.set_label(&crate::i18n::t(lang, "chat-mcp-saving"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let space_id = match ensure_mcp_space(&server, &settings_path, &mut settings).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let tool = match resolve_mcp_tool(&server, configured.as_deref(), &["save_memory", "add_memory", "memory_add"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let mut args = serde_json::json!({"text": content, "content": content});
        if let Some(title) = title { args["title"] = serde_json::json!(title); }
        if !tags.is_empty() { args["tags"] = serde_json::json!(tags); }
        if let Some(space_id) = space_id {
            args["spaces"] = serde_json::json!([space_id]);
        }
        let result = crate::services::mcp_client::call_tool(&server, &tool, args).await;
        match result {
            Ok(value) => {
                let text = crate::services::mcp_client::extract_text_content(&value);
                let msg = if text.trim().is_empty() { "Saved.".to_string() } else { text };
                chat_done.append_message("mcp/memory", &msg);
                log_chat(&project, conversation.as_deref(), "assistant", "mcp_save", &msg);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

async fn resolve_mcp_tool(server: &crate::services::mcp_client::McpServer, configured: Option<&str>, preferred: &[&str]) -> Result<String, String> {
    if let Some(name) = configured.map(str::trim).filter(|s| !s.is_empty()) {
        return Ok(name.to_string());
    }
    match crate::services::mcp_client::list_tools(server).await {
        Ok(tools) => crate::services::mcp_client::resolve_tool_name(&tools, None, preferred)
            .ok_or_else(|| format!("No matching MCP tool found. Available: {}", tools.iter().map(|t| t.name.as_str()).collect::<Vec<_>>().join(", "))),
        Err(_) => {
            // Fallback to first preferred name when list fails.
            preferred.first().map(|s| s.to_string()).ok_or_else(|| "No MCP tool configured".to_string())
        }
    }
}

fn start_mcp_memory_read(id: String, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => { chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured"))); return; }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let tool = match resolve_mcp_tool(&server, None, &["get_memory_by_id", "get_memory", "memory_get"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let result = crate::services::mcp_client::call_tool(&server, &tool, serde_json::json!({"id": id, "uuid": id})).await;
        match result {
            Ok(value) => {
                let text = crate::services::mcp_client::extract_text_content(&value);
                chat_done.append_message("mcp/memory", &text);
                log_chat(&project, conversation.as_deref(), "assistant", "mcp_read", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); }
        }
    });
}

fn start_mcp_memory_ask(question: String, project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => { chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured"))); return; }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let tool = match resolve_mcp_tool(&server, None, &["ask_memories", "ask_memory", "memory_ask"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let result = crate::services::mcp_client::call_tool(&server, &tool, serde_json::json!({"question": question, "query": question})).await;
        match result {
            Ok(value) => {
                let text = crate::services::mcp_client::extract_text_content(&value);
                chat_done.append_message("mcp/memory", &text);
                log_chat(&project, conversation.as_deref(), "assistant", "mcp_ask", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); }
        }
    });
}

fn start_mcp_memory_spaces(project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => { chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured"))); return; }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        let tool = match resolve_mcp_tool(&server, None, &["list_spaces", "spaces_list"]).await {
            Ok(v) => v,
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); return; }
        };
        let result = crate::services::mcp_client::call_tool(&server, &tool, serde_json::json!({})).await;
        match result {
            Ok(value) => {
                let text = format_spaces_result(&value);
                chat_done.append_message("mcp/memory", &text);
                log_chat(&project, conversation.as_deref(), "assistant", "mcp_spaces", &text);
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => { chat_done.append_message("error", &err); status_done.set_label(&crate::i18n::t(lang, "common-error")); }
        }
    });
}

fn format_spaces_result(value: &serde_json::Value) -> String {
    let v = unwrap_mcp_json(value);
    let arr = v.get("spaces").and_then(|v| v.as_array())
        .or_else(|| v.get("data").and_then(|v| v.as_array()))
        .or_else(|| v.as_array())
        .cloned();
    if let Some(arr) = arr {
        if arr.is_empty() { return "No spaces.".to_string(); }
        let mut out = String::new();
        for s in arr {
            let name = s.get("name").and_then(|v| v.as_str()).or_else(|| s.get("spaceName").and_then(|v| v.as_str())).unwrap_or("(unnamed)");
            let id = s.get("uuid").and_then(|v| v.as_str()).or_else(|| s.get("id").and_then(|v| v.as_str())).unwrap_or("");
            if id.is_empty() { out.push_str(&format!("- {name}\n")); }
            else { out.push_str(&format!("- {name} ({id})\n")); }
        }
        return out.trim_end().to_string();
    }
    crate::services::mcp_client::extract_text_content(value)
}

fn start_mcp_memory_tools(project: Option<String>, conversation: Option<String>, chat: ChatView, status: gtk4::Label, lang: Lang) {
    let (_settings_path, settings) = match load_mcp_settings() {
        Ok(v) => v,
        Err(err) => {
            chat.append_message("error", &format!("{}: {err}", &crate::i18n::t(lang, "chat-mcp-not-configured")));
            return;
        }
    };
    let server = mcp_server_from_settings(&settings);
    status.set_label(&crate::i18n::t(lang, "chat-mcp-searching"));
    let chat_done = chat.clone();
    let status_done = status.clone();
    gtk4::glib::MainContext::default().spawn_local(async move {
        match crate::services::mcp_client::list_tools(&server).await {
            Ok(tools) => {
                let mut out = String::new();
                for t in &tools {
                    out.push_str(&format!("- {}{}\n", t.name, if t.description.is_empty() { String::new() } else { format!(": {}", t.description) }));
                }
                if out.is_empty() { out = "No tools.".to_string(); }
                chat_done.append_message("mcp/tools", out.trim_end());
                log_chat(&project, conversation.as_deref(), "assistant", "mcp_tools", out.trim_end());
                status_done.set_label(&crate::i18n::t(lang, "common-ready"));
            }
            Err(err) => {
                chat_done.append_message("error", &err);
                status_done.set_label(&crate::i18n::t(lang, "common-error"));
            }
        }
    });
}

fn format_mcp_search_result(value: &serde_json::Value) -> String {
    // Prefer readable text content from MCP.
    let text = crate::services::mcp_client::extract_text_content(value);
    if !text.trim().is_empty() && text.trim() != "null" {
        // If it's JSON with results array, render a compact summary.
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&text) {
            if let Some(results) = v.get("results").and_then(|r| r.as_array()) {
                return format_search_results(results, ignored_fields(&v));
            }
        }
        if let Some(results) = value.get("results").and_then(|r| r.as_array()) {
            return format_search_results(results, ignored_fields(value));
        }
        return text;
    }
    if let Some(results) = value.get("results").and_then(|r| r.as_array()) {
        return format_search_results(results, ignored_fields(value));
    }
    serde_json::to_string_pretty(value).unwrap_or_else(|_| value.to_string())
}

fn ignored_fields(v: &serde_json::Value) -> Vec<String> {
    v.get("ignoredFields")
        .and_then(|v| v.as_array())
        .map(|arr| arr.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_default()
}

fn format_search_results(results: &[serde_json::Value], ignored: Vec<String>) -> String {
    let mut out = String::new();
    if !ignored.is_empty() {
        out.push_str(&format!("Warning: ignored fields: {}\n\n", ignored.join(", ")));
    }
    if results.is_empty() {
        out.push_str("No results.");
        return out;
    }
    for (i, r) in results.iter().take(10).enumerate() {
        let title = r.get("title").and_then(|v| v.as_str()).unwrap_or("(untitled)");
        let url = r.get("url").and_then(|v| v.as_str()).unwrap_or("");
        let snippet = r.get("content").and_then(|v| v.as_str())
            .or_else(|| r.get("description").and_then(|v| v.as_str()))
            .unwrap_or("");
        let snippet: String = snippet.chars().take(180).collect();
        out.push_str(&format!("{}. {}", i + 1, title));
        if !url.is_empty() { out.push_str(&format!("\n   {url}")); }
        if !snippet.trim().is_empty() { out.push_str(&format!("\n   {}", snippet.trim())); }
        out.push('\n');
    }
    out.trim_end().to_string()
}

fn start_runner(repo: &str, requests: Vec<RunRequest>, mut plan: Option<state_store::PlanRun>, temporary_config: Option<tempfile::NamedTempFile>, run_state: SharedRunState, chat: ChatView, status: gtk4::Label, lang: Lang, conversation: Option<String>, sidebar: gtk4::Widget) {
    sidebar.set_sensitive(false);
    let (tx, mut rx) = mpsc::unbounded_channel::<RunnerEvent>();
    let cancel = CancelToken::new();
    {
        let mut rs = run_state.borrow_mut();
        rs.running = true;
        rs.cancel = Some(cancel.clone());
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
            }, tx, cancel).await;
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
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Cancelled => {
                    chat.append_message("system", &crate::i18n::t(lang, "chat-run-cancelled"));
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(lang, "chat-project-prefix"), &crate::i18n::t(lang, "models-cancelled")));
                    log_chat(&project, conversation.as_deref(), "system", "run_cancelled", "cancelled");
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Failed(msg) => {
                    chat.append_message("error", &msg);
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(lang, "chat-project-prefix"), &crate::i18n::t(lang, "common-error")));
                    log_chat(&project, conversation.as_deref(), "system", "run_failed", &msg);
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Line(line) => chat.append_message("pytest", &line),
            }
        }
        glib::ControlFlow::Continue
    });
}

fn log_chat(project: &Option<String>, conversation: Option<&str>, role: &str, kind: &str, text: &str) {
    let _ = save_chat_message(project, conversation, role, kind, text);
}

fn save_chat_message(project: &Option<String>, conversation: Option<&str>, role: &str, kind: &str, text: &str) -> std::io::Result<()> {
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
    append_history(&entry)
}

trait ComposerClone {
    fn clone_parts(&self) -> ComposerParts;
}
impl ComposerClone for ComposerParts {
    fn clone_parts(&self) -> ComposerParts {
        ComposerParts {
            root: self.root.clone(),
            text_view: self.text_view.clone(),
            send_button: self.send_button.clone(),
            attach_button: self.attach_button.clone(),
        }
    }
}

#[cfg(all(test, unix))]
#[path = "tests/retry_history_test.rs"]
mod retry_history_test;
