use adw::prelude::*;
use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;
use std::cell::RefCell;
use std::rc::Rc;
use std::time::{SystemTime, UNIX_EPOCH};

use crate::services::projects::{self, ProjectEntry};
use crate::services::runner::CancelToken;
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
mod mcp;
mod chat;


mod prompts;
use prompts::DEFAULT_PLANNING_PROMPT;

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
                    chat::handle_user_input(format!("/run {plan}"), state.clone(), run_state.clone(),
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
                chat::present_planning_prompt(parent.upcast_ref(), state.borrow().lang);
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
            chat::handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone(), s2, &sidebar_root);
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
                    chat::handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone(), s2, &sidebar_root);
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
                    chat::save_chat_message(&project, conversation.as_deref(), "attachment", "attachment", &text)?;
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
