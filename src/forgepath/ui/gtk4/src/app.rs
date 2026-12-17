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

mod router_drafts_page;
mod project_settings;
mod settings_page;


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
    let settings_page = settings_page::build_settings_page(s, settings_path.clone(), &ui_settings, None, ".");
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
            let page = settings_page::build_settings_page(state.lang, settings_path.clone(), &current, None,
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
            let (page, refresh) = router_drafts_page::build_router_drafts_page(move || {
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
            project_settings::rebuild_project_settings_page(&holder, project, state_c.clone(), status_c.clone(), stack_c.clone(), lang);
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


pub(super) fn open_error_blueprint(parent: Option<&gtk4::Window>, reference: &str, value: toml::Value, lang: Lang) {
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
