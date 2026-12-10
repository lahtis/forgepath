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
use crate::ui::strings::{self, Strings};
use crate::i18n::Lang;
use crate::ui::{self, SharedState};

#[derive(Clone, Default)]
struct RunState {
    running: bool,
    cancel: Option<CancelToken>,
}
type SharedRunState = Rc<RefCell<RunState>>;


fn demo_graph() -> crate::domain::graph::Graph {
    use crate::domain::graph::{Graph, Link, Node, Port, PortSide};
    Graph {
        nodes: vec![
            Node { id: "role:planner".into(), title: "planner".into(), x: 40.0, y: 60.0, ports: vec![
                Port { id: "role:planner.out".into(), side: PortSide::Out, label: "provider".into(), kind: "provider".into() },
            ]},
            Node { id: "role:coder".into(), title: "coder".into(), x: 40.0, y: 170.0, ports: vec![
                Port { id: "role:coder.out".into(), side: PortSide::Out, label: "provider".into(), kind: "provider".into() },
            ]},
            Node { id: "role:reviewer".into(), title: "reviewer".into(), x: 40.0, y: 280.0, ports: vec![
                Port { id: "role:reviewer.out".into(), side: PortSide::Out, label: "provider".into(), kind: "provider".into() },
            ]},
            Node { id: "prov:ollama".into(), title: "Ollama (local)".into(), x: 360.0, y: 60.0, ports: vec![
                Port { id: "prov:ollama.in".into(), side: PortSide::In, label: "role".into(), kind: "provider".into() },
            ]},
            Node { id: "prov:groq".into(), title: "Groq".into(), x: 360.0, y: 180.0, ports: vec![
                Port { id: "prov:groq.in".into(), side: PortSide::In, label: "role".into(), kind: "provider".into() },
            ]},
            Node { id: "prov:openrouter".into(), title: "OpenRouter".into(), x: 360.0, y: 300.0, ports: vec![
                Port { id: "prov:openrouter.in".into(), side: PortSide::In, label: "role".into(), kind: "provider".into() },
            ]},
        ],
        links: vec![
            Link { id: "l1".into(), from_port: "role:planner.out".into(), to_port: "prov:ollama.in".into(), order: Some(1) },
            Link { id: "l2".into(), from_port: "role:coder.out".into(), to_port: "prov:ollama.in".into(), order: Some(1) },
            Link { id: "l3".into(), from_port: "role:coder.out".into(), to_port: "prov:groq.in".into(), order: Some(2) },
            Link { id: "l4".into(), from_port: "role:reviewer.out".into(), to_port: "prov:openrouter.in".into(), order: Some(1) },
        ],
    }
}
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
    state.borrow_mut().lang = ui::strings::Lang::from_code(&ui_settings.language);
    let s = Rc::new(strings::strings(state.borrow().lang));

    let model_picker = ui::model_picker::build(
        s.lang,
        ui_settings.chat_model.as_deref(),
        settings_path.clone(),
    );
    let provider_picker = ui::provider_picker::build(
        s.lang,
        &model_picker,
        settings_path.clone(),
    );
    let sidebar = ui::sidebar::build(s.lang, &provider_picker);
    let chat = ui::chat_view::build();
    let composer = ui::composer::build(s.lang);

    refresh_sidebar(&sidebar, &state, s.lang);
    load_chat_history(&chat, &state, s.lang);

    let header = adw::HeaderBar::new();
    let status_label = gtk4::Label::builder()
        .label(&format!("{} ({})", &crate::i18n::t(s.lang, "chat-no-project-selected"), &crate::i18n::t(s.lang, "chat-dry-run")))
        .halign(gtk4::Align::Start)
        .ellipsize(gtk4::pango::EllipsizeMode::End)
        .build();
    header.set_title_widget(Some(&status_label));

    // Primary menu: project actions, settings, and help.
    let t_menu = crate::i18n::I18n::new(state.borrow().lang);
    let menu = gtk4::gio::Menu::new();
    let project_section = gtk4::gio::Menu::new();
    project_section.append(Some(&crate::i18n::t(s.lang, "chat-new-project")), Some("win.new-project"));
    project_section.append(Some(&crate::i18n::t(s.lang, "chat-open-project")), Some("win.open-project"));
    menu.append_section(None, &project_section);
    let program_section = gtk4::gio::Menu::new();
    program_section.append(Some(&crate::i18n::t(s.lang, "models-models")), Some("win.models"));
    program_section.append(Some(&t_menu.text("menu-chat")), Some("win.show-chat"));
    program_section.append(Some(&t_menu.text("menu-program-settings")), Some("win.program-settings"));
    program_section.append(Some(&t_menu.text("menu-project-settings")), Some("win.project-settings"));
    program_section.append(Some(&t_menu.text("menu-router-drafts")), Some("win.router-drafts"));
    program_section.append(Some(&t_menu.text("menu-graph")), Some("win.graph-view"));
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
    let settings_page = build_settings_page(&s, settings_path.clone(), &ui_settings, None);
    let settings_scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hexpand(true)
        .child(&settings_page)
        .build();

    let project_settings_holder = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    let project_settings_scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hexpand(true)
        .child(&project_settings_holder)
        .build();

    let stack = gtk4::Stack::new();
    stack.add_named(&chat_page, Some("chat"));
    stack.add_named(&settings_scroller, Some("settings"));
    stack.add_named(&project_settings_scroller, Some("project-settings"));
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
        .tooltip_text(&crate::i18n::t(s.lang, "chat-toggle-sidebar"))
        .active(true)
        .build();
    toggle_sidebar.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(s.lang, "chat-toggle-sidebar"))]);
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
        let lang = s.lang;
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
        action.connect_activate(move |_, _| { root_c.set_visible_child_name("main"); stack_c.set_visible_child_name("settings"); });
        window.add_action(&action);
    }
    {
        let window_c = window.clone();
        let state_c = state.clone();
        let action = gtk4::gio::SimpleAction::new("router-drafts", None);
        action.connect_activate(move |_, _| {
            let win = adw::Window::builder()
                .transient_for(&window_c)
                .title("Router-draftit")
                .default_width(1100)
                .default_height(760)
                .modal(false)
                .build();
            let win_for_back = win.clone();
            let (page, refresh) = build_router_drafts_page(move || win_for_back.close(), state_c.clone());
            refresh();
            let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
            let header = adw::HeaderBar::new();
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
            rebuild_project_settings_page(&holder, project, state_c.clone(), status_c.clone(), stack_c.clone());
            stack_c.set_visible_child_name("project-settings");
        });
        window.add_action(&action);
    }
    {
        let window_c = window.clone();
        let lang = s.lang;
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
        let action = gtk4::gio::SimpleAction::new("about", None);
        action.connect_activate(move |_, _| {
            let dialog = adw::AboutWindow::builder()
                .transient_for(&window_c)
                .application_name("Forgepath GTK4")
                .developer_name("Forgepath")
                .version("0.1.0")
                .comments("Opt-in GTK4 desktop UI for Forgepath. Core config.toml remains core-owned.")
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
        let s2 = s.clone();
        let action = gtk4::gio::SimpleAction::new("open-project", None);
        sidebar.root.bind_property("sensitive", &action, "enabled").sync_create().build();
        action.connect_activate(move |_, _| {
            choose_project_folder(window_clone.clone(), state.clone(), sidebar_c.clone(), status.clone(), chat_c.clone(), composer_c.clone_parts(), s2.clone());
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
        let s2 = s.clone();
        let action = gtk4::gio::SimpleAction::new("new-project", None);
        sidebar.root.bind_property("sensitive", &action, "enabled").sync_create().build();
        action.connect_activate(move |_, _| {
            open_new_project_window(window_clone.clone(), state.clone(), sidebar_c.clone(), status.clone(), chat_c.clone(), composer_c.clone_parts(), s2.clone());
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
            let s = s.clone();
            move |path: String| {
                status.set_label(&format!("{}: {path} ({})", &crate::i18n::t(s.lang, "chat-project-prefix"), &crate::i18n::t(s.lang, "chat-dry-run")));
                select_project(path, &state, &chat_list, &new_chat, &chat, s.lang);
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
        let s = s.clone();
        sidebar.chat_list.connect_row_activated(move |_, row| {
            let id = row.widget_name();
            state.borrow_mut().conversation_id = (!id.is_empty()).then(|| id.to_string());
            composer.clear();
            load_chat_history(&chat, &state, s.lang);
            stack.set_visible_child_name("chat");
        });
    }
    {
        let state = state.clone();
        let chat = chat.clone();
        let chat_list = sidebar.chat_list.downgrade();
        let composer = composer.clone_parts();
        let stack = stack.clone();
        let s = s.clone();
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
                refresh_conversations(&chat_list, &state, s.lang);
            }
            load_chat_history(&chat, &state, s.lang);
            stack.set_visible_child_name("chat");
        });
    }

    {
        let window = window.clone();
        let state = state.clone();
        let run_state = run_state.clone();
        let chat = chat.clone();
        let s = s.clone();
        composer.attach_button.connect_clicked(move |_| {
            if run_state.borrow().running {
                chat.append_message("system", &crate::i18n::t(s.lang, "chat-run-already-running"));
                return;
            }
            choose_chat_attachment(&window, &state, &chat, s.lang);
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
        let s2 = s.clone();
        composer.send_button.connect_clicked(move |_| {
            let text = composer_c.text();
            let text = text.trim().to_string();
            if text.is_empty() { return; }
            composer_c.clear();
            handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone(), s2.clone(), &sidebar_root);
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
        let s2 = s.clone();
        let controller = gtk4::EventControllerKey::new();
        controller.connect_key_pressed(move |_, key, _, modifiers| {
            let is_enter = matches!(key, gtk4::gdk::Key::Return | gtk4::gdk::Key::KP_Enter);
            let shift = modifiers.contains(gtk4::gdk::ModifierType::SHIFT_MASK);
            if is_enter && !shift {
                let text = composer_c.text();
                let text = text.trim().to_string();
                if !text.is_empty() {
                    composer_c.clear();
                    handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone(), s2.clone(), &sidebar_root);
                }
                return glib::Propagation::Stop;
            }
            glib::Propagation::Proceed
        });
        composer.text_view.add_controller(controller);
    }

    {
        let window_c = window.clone();
        let action = gtk4::gio::SimpleAction::new("graph-view", None);
        action.connect_activate(move |_, _| {
            let graph = demo_graph();
            let view = ui::graph_view::GraphView::new();
            view.set_graph(graph);
            view.widget.set_content_width(1000);
            view.widget.set_content_height(700);
            let scroller = gtk4::ScrolledWindow::builder().hexpand(true).vexpand(true).child(&view.widget).build();
            let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
            let header = adw::HeaderBar::new();
            content.append(&header);
            content.append(&scroller);
            let win = adw::Window::builder()
                .transient_for(&window_c)
                .title("Forgepath Graph (read-only)")
                .default_width(1000)
                .default_height(700)
                .content(&content)
                .build();
            win.present();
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
) {
    while let Some(child) = holder.first_child() {
        holder.remove(&child);
    }

    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_top(20);
    page.set_margin_bottom(20);
    page.set_margin_start(20);
    page.set_margin_end(20);

    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder()
        .label("Projektin asetukset / Project settings")
        .halign(gtk4::Align::Start)
        .hexpand(true)
        .css_classes(["title-2"])
        .build();
    top.append(&title);
    let back = gtk4::Button::with_label("Sulje / Close");
    {
        let stack = stack.clone();
        back.connect_clicked(move |_| stack.set_visible_child_name("chat"));
    }
    top.append(&back);
    page.append(&top);

    let Some(project_path) = project else {
        let msg = gtk4::Label::builder()
            .label("Valitse ensin projekti. / Select a project first.")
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
        .label("UI-projektiasetukset. Core config.toml on erillinen eikä tätä näkymää kirjoita siihen.")
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&hint);

    // Identity
    let id_title = gtk4::Label::builder().label("Identity").halign(gtk4::Align::Start).css_classes(["heading"]).build();
    page.append(&id_title);
    let name_entry = gtk4::Entry::builder().text(&cfg_init.name).placeholder_text("Projektin nimi / Project name").build();
    page.append(&name_entry);
    let path_entry = gtk4::Entry::builder().text(&cfg_init.path).placeholder_text("Projektin pääkansio (Git main)").build();
    path_entry.set_editable(false);
    page.append(&path_entry);
    let notes = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    notes.buffer().set_text(&cfg_init.notes);
    let notes_frame = gtk4::Frame::new(Some("Notes"));
    let notes_scroll = gtk4::ScrolledWindow::builder().min_content_height(80).child(&notes).build();
    notes_frame.set_child(Some(&notes_scroll));
    page.append(&notes_frame);

    // Run defaults
    let run_title = gtk4::Label::builder().label("Run defaults").halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    page.append(&run_title);
    let dry_run = gtk4::CheckButton::with_label("Dry-run oletuksena / Dry-run by default");
    dry_run.set_active(cfg_init.dry_run_default);
    let no_branch = gtk4::CheckButton::with_label("No branch (käytä nykyistä haaraa) / Use current branch");
    no_branch.set_active(cfg_init.no_branch_default);
    page.append(&dry_run);
    page.append(&no_branch);

    let core_cfg_label = gtk4::Label::builder().label("Core config path (read-only reference)").halign(gtk4::Align::Start).build();
    page.append(&core_cfg_label);
    let core_cfg = gtk4::Entry::builder().text(&cfg_init.core_config_path).placeholder_text("~/.config/forgepath/config.toml (optional reference)").build();
    page.append(&core_cfg);

    // Role overrides
    let model_title = gtk4::Label::builder().label("Role model overrides (empty = use config/default)").halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    page.append(&model_title);
    let planner = gtk4::Entry::builder().text(&cfg_init.planner_model).placeholder_text("planner model override").build();
    let coder = gtk4::Entry::builder().text(&cfg_init.coder_model).placeholder_text("coder model override").build();
    let reviewer = gtk4::Entry::builder().text(&cfg_init.reviewer_model).placeholder_text("reviewer model override").build();
    let tester = gtk4::Entry::builder().text(&cfg_init.tester_model).placeholder_text("tester model override").build();
    for (label, entry) in [("Planner", &planner), ("Coder", &coder), ("Reviewer", &reviewer), ("Tester", &tester)] {
        let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        row.append(&gtk4::Label::builder().label(label).width_chars(10).xalign(0.0).build());
        entry.set_hexpand(true);
        row.append(entry);
        page.append(&row);
    }

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let save = gtk4::Button::with_label("Tallenna / Save");
    save.add_css_class("suggested-action");
    let status_msg = gtk4::Label::builder().label("").halign(gtk4::Align::Start).hexpand(true).css_classes(["dim-label"]).build();
    actions.append(&save);
    actions.append(&status_msg);
    page.append(&actions);

    let project_path_c = project_path.clone();
    let cfg_c = cfg.clone();
    save.connect_clicked(move |_| {
        let (start, end) = notes.buffer().bounds();
        let notes_text = notes.buffer().text(&start, &end, false).to_string();
        let mut next = cfg_c.borrow().clone();
        next.name = name_entry.text().trim().to_string();
        if next.name.is_empty() { next.name = crate::services::project_settings::default_for(&project_path_c).name; }
        next.path = project_path_c.clone();
        next.notes = notes_text;
        next.dry_run_default = dry_run.is_active();
        next.no_branch_default = no_branch.is_active();
        next.core_config_path = core_cfg.text().trim().to_string();
        next.planner_model = planner.text().trim().to_string();
        next.coder_model = coder.text().trim().to_string();
        next.reviewer_model = reviewer.text().trim().to_string();
        next.tester_model = tester.text().trim().to_string();
        match crate::services::project_settings::save_project_settings(&next) {
            Ok(()) => {
                *cfg_c.borrow_mut() = next.clone();
                status_msg.set_label("Tallennettu / Saved");
                status.set_label(&format!("Projekti: {} (asetukset tallennettu)", next.path));
            }
            Err(e) => status_msg.set_label(&format!("Virhe / Error: {e}")),
        }
    });

    holder.append(&page);
}

fn build_router_drafts_page(on_back: impl Fn() + 'static, state: SharedState) -> (gtk4::Box, std::rc::Rc<dyn Fn()>) {
    use crate::services::router_drafts::{self, RouterForm};

    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    root.set_margin_top(12);
    root.set_margin_bottom(12);
    root.set_margin_start(12);
    root.set_margin_end(12);

    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder().label("Router-draftit / Router drafts").halign(gtk4::Align::Start).hexpand(true).css_classes(["title-2"]).build();
    let back = gtk4::Button::with_label("Sulje / Close");
    back.connect_clicked(move |_| on_back());
    top.append(&title);
    top.append(&back);
    root.append(&top);

    let hint = gtk4::Label::builder()
        .label("Choose a provider template from the project or your library, then preview a separate test configuration.")
        .halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    root.append(&hint);

    let paned = gtk4::Paned::new(gtk4::Orientation::Horizontal);
    paned.set_vexpand(true);
    paned.set_hexpand(true);
    paned.set_position(280);

    // Left: list
    let left = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let actions_top = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let new_btn = gtk4::Button::with_label("Luo uusi / New");
    let template_btn = gtk4::Button::with_label("Käytä pohjana / Use as template");
    let refresh = gtk4::Button::with_label("Lataa vaihtoehdot / Load");
    let import_provider = gtk4::Button::with_label("Import provider TOML");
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
    paned.set_start_child(Some(&left));

    // Right: form
    let form_box = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    form_box.set_margin_top(4);
    form_box.set_margin_bottom(8);
    form_box.set_margin_start(12);
    form_box.set_margin_end(12);
    let form_scroll = gtk4::ScrolledWindow::builder().vexpand(true).hexpand(true).child(&form_box).build();
    paned.set_end_child(Some(&form_scroll));

    let selected_path = std::rc::Rc::new(std::cell::RefCell::new(None::<std::path::PathBuf>));
    let original_value = std::rc::Rc::new(std::cell::RefCell::new(toml::Value::Table(Default::default())));

    let id_entry = gtk4::Entry::builder().placeholder_text("provider.id").build();
    let name_entry = gtk4::Entry::builder().placeholder_text("provider.name").build();
    let base_url_entry = gtk4::Entry::builder().placeholder_text("provider.base_url").build();
    let api_key_env_entry = gtk4::Entry::builder().placeholder_text("provider.api_key_env").build();
    let timeout_entry = gtk4::Entry::builder().placeholder_text("provider.timeout (numero tai tyhjä)").build();
    let tier_entry = gtk4::Entry::builder().placeholder_text("provider.tier").build();
    let num_ctx_entry = gtk4::Entry::builder().placeholder_text("provider.num_ctx (esim. 8192 paikalliselle Ollamalle)").build();
    let model_entry = gtk4::Entry::builder().placeholder_text("provider.model").build();
    let models_addr_entry = gtk4::Entry::builder().placeholder_text("provider.models_addr").build();
    let models_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    let models_frame = gtk4::Frame::new(Some("provider.models (one per line)"));
    models_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&models_view).build()));
    let status_entry = gtk4::Entry::builder().placeholder_text("research.status").build();
    let checked_entry = gtk4::Entry::builder().placeholder_text("research.checked_on").build();
    let notes_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    let notes_frame = gtk4::Frame::new(Some("research.notes"));
    notes_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&notes_view).build()));
    let sources_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    let sources_frame = gtk4::Frame::new(Some("research.sources (one per line)"));
    sources_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&sources_view).build()));

    fn add_row(parent: &gtk4::Box, label: &str, widget: &impl IsA<gtk4::Widget>) {
        let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        row.append(&gtk4::Label::builder().label(label).width_chars(18).xalign(0.0).build());
        let w: gtk4::Widget = widget.clone().upcast();
        w.set_hexpand(true);
        row.append(&w);
        parent.append(&row);
    }

    add_row(&form_box, "id", &id_entry);
    add_row(&form_box, "name", &name_entry);
    add_row(&form_box, "base_url", &base_url_entry);
    add_row(&form_box, "api_key_env", &api_key_env_entry);
    add_row(&form_box, "timeout", &timeout_entry);
    add_row(&form_box, "tier", &tier_entry);
    add_row(&form_box, "num_ctx", &num_ctx_entry);
    add_row(&form_box, "model", &model_entry);
    add_row(&form_box, "models_addr", &models_addr_entry);
    form_box.append(&models_frame);

    #[derive(Clone)]
    struct TierWidgets { row: gtk4::Box, id: gtk4::Entry, label: gtk4::Entry, rpm: gtk4::Entry, rpd: gtk4::Entry, tpm: gtk4::Entry, tpd: gtk4::Entry }

    let tiers_frame = gtk4::Frame::new(Some("Tiers / limiitit (kaikki)")); 
    let tiers_outer = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    tiers_outer.set_margin_top(6); tiers_outer.set_margin_bottom(6); tiers_outer.set_margin_start(6); tiers_outer.set_margin_end(6);
    let tiers_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let add_tier_btn = gtk4::Button::with_label("Lisää tier / Add tier");
    tiers_outer.append(&tiers_box);
    tiers_outer.append(&add_tier_btn);
    tiers_frame.set_child(Some(&tiers_outer));
    form_box.append(&tiers_frame);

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
                let id = gtk4::Entry::builder().placeholder_text("tier id (tier0)").text(&t.id).hexpand(true).build();
                let label = gtk4::Entry::builder().placeholder_text("label (free)").text(&t.label).hexpand(true).build();
                let remove = gtk4::Button::with_label("Poista");
                head.append(&id); head.append(&label); head.append(&remove);
                let limits = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
                let rpm = gtk4::Entry::builder().placeholder_text("rpm").text(&t.rpm).hexpand(true).build();
                let rpd = gtk4::Entry::builder().placeholder_text("rpd").text(&t.rpd).hexpand(true).build();
                let tpm = gtk4::Entry::builder().placeholder_text("tpm").text(&t.tpm).hexpand(true).build();
                let tpd = gtk4::Entry::builder().placeholder_text("tpd").text(&t.tpd).hexpand(true).build();
                limits.append(&rpm); limits.append(&rpd); limits.append(&tpm); limits.append(&tpd);
                row.append(&head);
                row.append(&limits);
                tiers_box.append(&row);
                let tw = TierWidgets { row: row.clone(), id, label, rpm, rpd, tpm, tpd };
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
            }).collect::<Vec<_>>()).unwrap_or_default()
        })
    };
    {
        let collect_tiers = collect_tiers.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        add_tier_btn.connect_clicked(move |_| {
            let mut tiers = collect_tiers();
            let n = tiers.len();
            tiers.push(crate::services::router_drafts::TierForm { id: format!("tier{n}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new() });
            rebuild_tiers(tiers);
        });
    }
    rebuild_tiers((0..=5).map(|i| crate::services::router_drafts::TierForm {
        id: format!("tier{i}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new()
    }).collect());
    add_row(&form_box, "status", &status_entry);
    add_row(&form_box, "checked_on", &checked_entry);
    form_box.append(&notes_frame);
    form_box.append(&sources_frame);

    let raw_frame = gtk4::Frame::new(Some("Koko draft (TOML) — muokattava / Full draft TOML (editable)")); 
    let raw_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::None).monospace(true).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    raw_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(220).vexpand(true).child(&raw_view).build()));
    form_box.append(&raw_frame);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let validate_btn = gtk4::Button::with_label("Validoi / Validate");
    let save_btn = gtk4::Button::with_label("Tallenna UI-draftiin / Save UI draft");
    let form_to_raw_btn = gtk4::Button::with_label("Lomake -> TOML");
    let raw_to_form_btn = gtk4::Button::with_label("TOML -> Lomake");
    let graph_btn = gtk4::Button::with_label("Graafi / Graph");
    let err_graph_btn = gtk4::Button::with_label("Open Error Blueprint");
    let error_catalog = gtk4::ComboBoxText::new();
    ui::templates::refresh_error_templates(&error_catalog, false);
    let import_error = gtk4::Button::with_label("Import error TOML");
    let export_provider = gtk4::Button::with_label("Export provider TOML");
    let prepare_provider = gtk4::Button::with_label("Prepare test configuration");
    let export_runtime = gtk4::Button::with_label("Vie ajokonfigi / Export runtime config");
    save_btn.add_css_class("suggested-action");
    actions.append(&validate_btn);
    actions.append(&save_btn);
    actions.append(&form_to_raw_btn);
    actions.append(&raw_to_form_btn);
    actions.append(&graph_btn);
    form_box.append(&actions);
    let sharing = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    sharing.append(&export_provider);
    sharing.append(&export_runtime);
    sharing.append(&prepare_provider);
    root.append(&sharing);
    let error_actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    error_actions.append(&error_catalog);
    error_actions.append(&err_graph_btn);
    error_actions.append(&import_error);
    root.append(&error_actions);

    let status_label = gtk4::Label::builder().label("").halign(gtk4::Align::Start).wrap(true).selectable(true).build();
    form_box.append(&status_label);

    let all_drafts = std::rc::Rc::new(std::cell::RefCell::new(Vec::<crate::services::router_drafts::RouterDraftSummary>::new()));
    let render_list = {
        let list = list.clone();
        let all_drafts = all_drafts.clone();
        let search_entry = search_entry.clone();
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
        })
    };
    let load_list = {
        let state = state.clone();
        let all_drafts = all_drafts.clone();
        let render_list = render_list.clone();
        std::rc::Rc::new(move || {
            let repo = state.borrow().active_project.clone().unwrap_or_else(|| ".".to_string());
            let drafts = router_drafts::list_drafts(std::path::Path::new(&repo));
            *all_drafts.borrow_mut() = drafts;
            render_list();
        })
    };
    {
        let load_list = load_list.clone();
        refresh.connect_clicked(move |_| load_list());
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
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let raw_view = raw_view.clone();
        new_btn.connect_clicked(move |_| {
            *selected_path.borrow_mut() = None;
            *original_value.borrow_mut() = toml::Value::Table(Default::default());
            id_entry.set_text("");
            name_entry.set_text("");
            base_url_entry.set_text("");
            api_key_env_entry.set_text("");
            timeout_entry.set_text("");
            tier_entry.set_text("");
            num_ctx_entry.set_text("");
            model_entry.set_text("");
            models_addr_entry.set_text("");
            models_view.buffer().set_text("");
            rebuild_tiers((0..=5).map(|i| crate::services::router_drafts::TierForm {
                id: format!("tier{i}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new()
            }).collect());
            status_entry.set_text("draft");
            checked_entry.set_text("");
            notes_view.buffer().set_text("");
            sources_view.buffer().set_text("");
            raw_view.buffer().set_text("schema_version = 1\n\n[provider]\nid = \"\"\nname = \"\"\nbase_url = \"\"\napi_key_env = \"\"\ntier = \"\"\n\n[research]\nstatus = \"draft\"\nchecked_on = \"\"\nnotes = \"\"\nsources = []\n");
            status_label.set_label("Uusi draft / New draft");
        });
    }

    // use current form as template for a new UI draft
    {
        let selected_path = selected_path.clone();
        let status_label = status_label.clone();
        template_btn.connect_clicked(move |_| {
            *selected_path.borrow_mut() = None;
            status_label.set_label("Pohja kopioitu: muuta id/nimi ja tallenna UI-draftiin / Template copied: change id/name and save as UI draft");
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
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let raw_view = raw_view.clone();
        list.connect_row_selected(move |_, row| {
            let Some(row) = row else { return; };
            let path = std::path::PathBuf::from(row.widget_name().to_string());
            match router_drafts::load_form(&path) {
                Ok((form, value)) => {
                    if let Ok(mut sp) = selected_path.try_borrow_mut() { *sp = Some(path.clone()); }
                    let raw = toml::to_string_pretty(&value).unwrap_or_default();
                    if let Ok(mut ov) = original_value.try_borrow_mut() { *ov = value; }
                    id_entry.set_text(&form.id);
                    name_entry.set_text(&form.name);
                    base_url_entry.set_text(&form.base_url);
                    api_key_env_entry.set_text(&form.api_key_env);
                    timeout_entry.set_text(&form.timeout);
                    tier_entry.set_text(&form.tier);
                    num_ctx_entry.set_text(&form.num_ctx);
                    model_entry.set_text(&form.model);
                    models_addr_entry.set_text(&form.models_addr);
                    models_view.buffer().set_text(&form.models);
                    rebuild_tiers(form.tiers.clone());
                    status_entry.set_text(&form.research_status);
                    checked_entry.set_text(&form.checked_on);
                    notes_view.buffer().set_text(&form.notes);
                    sources_view.buffer().set_text(&form.sources);
                    raw_view.buffer().set_text(&raw);
                    status_label.set_label(&format!("Ladattu: {}", path.display()));
                }
                Err(e) => status_label.set_label(&format!("Latausvirhe: {e}")),
            }
        });
    }

    let collect_form = std::rc::Rc::new({
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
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
                api_key_env: api_key_env_entry.text().to_string(),
                timeout: timeout_entry.text().to_string(),
                tier: tier_entry.text().to_string(),
                model: model_entry.text().to_string(),
                models,
                models_addr: models_addr_entry.text().to_string(),
                num_ctx: num_ctx_entry.text().to_string(),
                tiers: collect_tiers(),
                research_status: status_entry.text().to_string(),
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
                Ok(value) => match toml::to_string_pretty(&value) {
                    Ok(raw) => { raw_view.buffer().set_text(&raw); status_label.set_label("Lomake -> TOML ok."); }
                    Err(e) => status_label.set_label(&format!("TOML-serialisointi epäonnistui: {e}")),
                },
                Err(e) => status_label.set_label(&format!("Virhe: {e}")),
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
        let api_key_env_entry = api_key_env_entry.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        raw_to_form_btn.connect_clicked(move |_| {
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
                            api_key_env_entry.set_text(&form.api_key_env);
                            timeout_entry.set_text(&form.timeout);
                            tier_entry.set_text(&form.tier);
                            num_ctx_entry.set_text(&form.num_ctx);
                            model_entry.set_text(&form.model);
                            models_addr_entry.set_text(&form.models_addr);
                            models_view.buffer().set_text(&form.models);
                            rebuild_tiers(form.tiers.clone());
                            status_entry.set_text(&form.research_status);
                            checked_entry.set_text(&form.checked_on);
                            notes_view.buffer().set_text(&form.notes);
                            sources_view.buffer().set_text(&form.sources);
                            status_label.set_label("TOML -> Lomake ok.");
                        }
                        Err(err) => status_label.set_label(&format!("Virhe: {err}")),
                    }
                }
                Err(err) => status_label.set_label(&format!("TOML-virhe: {err}")),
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
                    if let Ok(raw) = toml::to_string_pretty(&value) { raw_view.buffer().set_text(&raw); }
                    let problems = router_drafts::validate_value(&value);
                    if problems.is_empty() {
                        status_label.set_label("OK: validi draft.");
                    } else {
                        status_label.set_label(&format!("Validointivirheet:\n- {}", problems.join("\n- ")));
                    }
                }
                Err(e) => status_label.set_label(&format!("Virhe: {e}")),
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
                        status.set_label(&format!("Imported {}", target.display()));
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
                    Ok(()) => status.set_label(&format!("Exported {}", path.display())),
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
                    Ok(path) => status.set_label(&format!("Ajokonfigi viety: {} (siirrä manuaalisesti configiin)", path.display())),
                    Err(err) => status.set_label(&format!("Vienti epäonnistui: {err}")),
                },
                None => status.set_label("Vienti epäonnistui: TOML ei kelpaa"),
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
                                ui::templates::refresh_error_templates(&catalog, false);
                                catalog.set_active_id(target.to_str());
                                status.set_label(&format!("Imported {}", target.display()));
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
            if let Some(reference) = error_catalog.active_id() {
                match crate::services::templates::load_error_template(&reference) {
                    Ok(value) => {
                        let parent = button.root().and_downcast::<gtk4::Window>();
                        open_error_blueprint(parent.as_ref(), &reference, value);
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
                    let editor = ui::graph_view::GraphEditor::new();
                    editor.view.set_graph(graph);
                    editor.view.widget.set_content_width(1400);
                    editor.view.widget.set_content_height(900);
                    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
                    toolbar.set_margin_start(8); toolbar.set_margin_end(8); toolbar.set_margin_top(6); toolbar.set_margin_bottom(6);
                    let del = gtk4::Button::with_label("Poista linkki");
                    let del_node = gtk4::Button::with_label("Poista laatikko");
                    let hint = gtk4::Label::builder().label("Vedä solmua = siirrä. Vedä vihreästä portista keltaiseen = yhdistä. Klikkaa kaapelia/laatikkoa = valitse. Lisää laatikoita vasemmalta.").halign(gtk4::Align::Start).hexpand(true).wrap(true).css_classes(["dim-label"]).build();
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
                None => status_label.set_label("Graafia ei voitu luoda: TOML/formaatti virheellinen"),
            }
        });
    }

    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        save_btn.connect_clicked(move |_| {
            let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                let form = collect_form();
                match router_drafts::apply_form(current_base_value(), &form) {
                    Ok(value) => {
                        if let Ok(raw) = toml::to_string_pretty(&value) { raw_view.buffer().set_text(&raw); }
                        match router_drafts::save_ui_draft_value(&value) {
                            Ok(path) => {
                                status_label.set_label(&format!("Tallennettu UI-draftiin: {}", path.display()));
                                // avoid list rebuild here; it can trigger row-selected re-entry
                            }
                            Err(e) => status_label.set_label(&format!("Tallennus epäonnistui:\n{e}")),
                        }
                    }
                    Err(e) => status_label.set_label(&format!("Virhe: {e}")),
                }
            }));
            if let Err(e) = result {
                let msg = if let Some(s) = e.downcast_ref::<&str>() { s.to_string() }
                    else if let Some(s) = e.downcast_ref::<String>() { s.clone() }
                    else { "tuntematon panic".to_string() };
                status_label.set_label(&format!("Sisäinen virhe tallennuksessa: {msg}"));
            }
        });
    }

    root.append(&paned);
    (root, load_list)
}
fn open_error_blueprint(parent: Option<&gtk4::Window>, reference: &str, value: toml::Value) {
    let original = std::rc::Rc::new(std::cell::RefCell::new(value.clone()));
    let graph = crate::services::router_graph::graph_from_toml(&value);
    let editor = ui::graph_view::GraphEditor::new();
    editor.view.set_graph(graph);
    editor.view.widget.set_content_width(1600);
    editor.view.widget.set_content_height(2400);

    // inspector
    let inspector = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    inspector.set_margin_top(8); inspector.set_margin_bottom(8); inspector.set_margin_start(8); inspector.set_margin_end(8);
    inspector.set_width_request(320);
    let insp_title = gtk4::Label::builder().label("Inspector").halign(gtk4::Align::Start).css_classes(["title-4"]).build();
    let insp_kind = gtk4::Label::builder().label("Valitse solmu").halign(gtk4::Align::Start).wrap(true).selectable(true).build();
    inspector.append(&insp_title);
    inspector.append(&insp_kind);

    let rule_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let rule_id = gtk4::Entry::builder().placeholder_text("rule id").build();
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
    let rule_when = gtk4::Entry::builder().placeholder_text("{ status = 429 }").build();
    let rule_apply = gtk4::Button::with_label("Käytä sääntöön / Apply rule");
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
    let policy_cooldown = gtk4::Entry::builder().placeholder_text("cooldown (none/transient/quota_24h/...)").build();
    let policy_failure = gtk4::ComboBoxText::new();
    for v in ["provider_transient","provider_permanent_model","provider_auth","provider_request_shape","provider_quota","provider_daily_limit","provider_rate_limit","provider_concurrency_limit","provider_unknown"] { policy_failure.append_text(v); }
    let policy_apply = gtk4::Button::with_label("Käytä policyyn / Apply policy");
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
            let Some(id) = sel else { insp_kind.set_label("Valitse solmu"); return; };
            let value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            if let Some(idx_str) = id.strip_prefix("rule:") {
                if let Ok(idx) = idx_str.parse::<usize>() {
                    if let Some(rule) = value.get("rule").and_then(|v| v.as_array()).and_then(|a| a.get(idx)) {
                        insp_kind.set_label(&format!("Sääntö: {}", id));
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
            let Some(sel) = view_c.selected_node_id() else { insp_kind.set_label("Ei valittua sääntöä"); return; };
            let Some(idx_str) = sel.strip_prefix("rule:") else { insp_kind.set_label("Valittu solmu ei ole sääntö"); return; };
            let Ok(idx) = idx_str.parse::<usize>() else { return; };
            let mut value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            let Some(rules) = value.get_mut("rule").and_then(|v| v.as_array_mut()) else { insp_kind.set_label("rules puuttuu"); return; };
            let Some(rule) = rules.get_mut(idx).and_then(|v| v.as_table_mut()) else { insp_kind.set_label("rule indeksi puuttuu"); return; };
            let new_id = rule_id.text().trim().to_string();
            if !new_id.is_empty() { rule.insert("id".into(), toml::Value::String(new_id)); }
            if let Some(code) = rule_code.active_text() { rule.insert("code".into(), toml::Value::String(code.to_string())); }
            let source = format!("when = {}", rule_when.text().trim());
            let Ok(mut entry) = toml::from_str::<toml::Table>(&source) else {
                insp_kind.set_label("Invalid TOML condition");
                return;
            };
            let Some(toml::Value::Table(when)) = entry.remove("when") else {
                insp_kind.set_label("The condition must be a TOML table");
                return;
            };
            rule.insert("when".into(), toml::Value::Table(when));
            let mut graph = crate::services::router_graph::graph_from_toml(&value);
            let old = view_c.graph();
            for n in &mut graph.nodes { if let Some(on) = old.nodes.iter().find(|x| x.id == n.id) { n.x = on.x; n.y = on.y; } }
            view_c.set_graph(graph);
            if let Ok(mut o) = original.try_borrow_mut() { *o = value; }
            insp_kind.set_label("Sääntö päivitetty graafiin (tallenna erikseen)");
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
            if code.is_empty() || code == "-" { insp_kind.set_label("Ei valittua policyä"); return; }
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
            insp_kind.set_label(&format!("Policy {} päivitetty graafiin (tallenna erikseen)", code));
        });
    }
    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    toolbar.set_margin_start(8); toolbar.set_margin_end(8); toolbar.set_margin_top(6); toolbar.set_margin_bottom(6);
    let del = gtk4::Button::with_label("Poista linkki");
    let del_node = gtk4::Button::with_label("Poista laatikko");
    let save = gtk4::Button::with_label("Export error TOML");
    let status = gtk4::Label::builder().label(reference).halign(gtk4::Align::Start).hexpand(true).wrap(true).selectable(true).css_classes(["dim-label"]).build();
    toolbar.append(&del); toolbar.append(&del_node); toolbar.append(&save); toolbar.append(&status);

    let sim_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    sim_row.set_margin_start(8); sim_row.set_margin_end(8); sim_row.set_margin_bottom(6);
    let sim_status = gtk4::Entry::builder().placeholder_text("status (esim. 429)").width_chars(10).build();
    let sim_provider = gtk4::Entry::builder().placeholder_text("provider ID").width_chars(14).build();
    let sim_code = gtk4::Entry::builder().placeholder_text("body code").width_chars(18).build();
    let sim_msg = gtk4::Entry::builder().placeholder_text("message contains").hexpand(true).build();
    let sim_btn = gtk4::Button::with_label("Simuloi");
    let sim_out = gtk4::Label::builder().label("Simulaatio: -").halign(gtk4::Align::Start).selectable(true).css_classes(["dim-label"]).build();
    sim_row.append(&gtk4::Label::new(Some("Sim:")));
    sim_row.append(&sim_status);
    sim_row.append(&sim_provider);
    sim_row.append(&sim_code);
    sim_row.append(&sim_msg);
    sim_row.append(&sim_btn);
    sim_row.append(&sim_out);
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    let header = adw::HeaderBar::new();
    content.append(&header); content.append(&toolbar); content.append(&sim_row); content.append(&editor.root);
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
                        sim_out.set_label("Invalid HTTP status");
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
            sim_out.set_label("Simulating…");
            button.set_sensitive(false);
            let button = button.clone();
            let sim_out = sim_out.clone();
            let view = view_c.clone();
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
                let Some(code) = outcome.code else {
                    sim_out.set_label("No matching rule");
                    return;
                };
                let rule_id = outcome.rule_id.as_deref().unwrap_or("fallback");
                let cooldown = outcome.cooldown.as_deref().unwrap_or("–");
                sim_out.set_label(&format!("{rule_id} → {code} | Cooldown: {cooldown}"));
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
                    Ok(()) => status.set_label(&format!("Exported {}", path.display())),
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    let win = adw::Window::builder().title("Virhesäännöt (graph)").default_width(1300).default_height(800).content(&content).build();
    if let Some(parent) = parent {
        win.set_transient_for(Some(parent));
    }
    win.present();
}

fn build_settings_page(s: &Strings, settings_path: Option<std::path::PathBuf>, ui_settings: &crate::services::settings::UiSettings, stack: Option<gtk4::Stack>) -> gtk4::Box {
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_top(20);
    page.set_margin_bottom(20);
    page.set_margin_start(20);
    page.set_margin_end(20);

    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let settings_title = crate::i18n::t(s.lang, "ui-settings");
    let title = gtk4::Label::builder()
        .label(&settings_title)
        .halign(gtk4::Align::Start)
        .hexpand(true)
        .css_classes(["title-2"])
        .build();
    top.append(&title);
    if let Some(stack) = stack.clone() {
        let back = gtk4::Button::with_label(&crate::i18n::t(s.lang, "common-close"));
        back.connect_clicked(move |_| stack.set_visible_child_name("chat"));
        top.append(&back);
    }
    page.append(&top);

    let hint = gtk4::Label::builder()
        .label(&crate::i18n::t(s.lang, "chat-settings-placeholder"))
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&hint);

    let path_label = gtk4::Label::builder()
        .label(&format!("Settings file: {}", settings_path.as_ref().map(|p| p.display().to_string()).unwrap_or_else(|| "-".into())))
        .halign(gtk4::Align::Start)
        .selectable(true)
        .wrap(true)
        .build();
    page.append(&path_label);

    let core_label = gtk4::Label::builder()
        .label("Core config (read-only): ~/.config/forgepath/config.toml")
        .halign(gtk4::Align::Start)
        .selectable(true)
        .wrap(true)
        .build();
    page.append(&core_label);

    let lang_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    lang_row.append(&gtk4::Label::builder().label("Kieli / Language").halign(gtk4::Align::Start).hexpand(true).build());
    let lang_names: Vec<&str> = crate::i18n::SUPPORTED_LANGS.iter().map(|l| l.native_name()).collect();
    let lang_combo = gtk4::DropDown::from_strings(&lang_names);
    let current_lang = crate::i18n::Lang::from_code(&ui_settings.language);
    if let Some(idx) = crate::i18n::SUPPORTED_LANGS.iter().position(|l| *l == current_lang) {
        lang_combo.set_selected(idx as u32);
    }
    lang_row.append(&lang_combo);
    page.append(&lang_row);

    let dry_run = gtk4::CheckButton::with_label("Dry-run oletuksena / Dry-run by default");
    dry_run.set_active(ui_settings.dry_run_default);
    page.append(&dry_run);

    let catalog_label = gtk4::Label::builder()
        .label(&crate::i18n::t(s.lang, "providers-catalog-directory"))
        .halign(gtk4::Align::Start)
        .build();
    page.append(&catalog_label);
    let catalog_directory = gtk4::Entry::builder()
        .placeholder_text("routers/")
        .text(ui_settings.provider_catalog_dir.as_deref().and_then(std::path::Path::to_str).unwrap_or_default())
        .build();
    catalog_directory.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(s.lang, "providers-catalog-directory"))]);
    page.append(&catalog_directory);

    let save = gtk4::Button::with_label("Tallenna / Save");
    save.add_css_class("suggested-action");
    save.set_halign(gtk4::Align::Start);
    page.append(&save);

    let status = gtk4::Label::builder().label("").halign(gtk4::Align::Start).css_classes(["dim-label"]).build();
    page.append(&status);

    let settings_path_c = settings_path.clone();
    let invalid_catalog = crate::i18n::t(s.lang, "providers-catalog-directory-unavailable");
    save.connect_clicked(move |_| {
        let lang = crate::i18n::SUPPORTED_LANGS.get(lang_combo.selected() as usize).copied().unwrap_or(crate::i18n::Lang::Fi).code().to_string();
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
            settings.provider_catalog_dir = directory;
            settings.language = lang;
            settings.dry_run_default = dry_run.is_active();
            match crate::services::settings::save_settings(path, &settings) {
                Ok(()) => status.set_label(&format!("Tallennettu: {}", path.display())),
                Err(e) => status.set_label(&format!("Tallennus epäonnistui: {e}")),
            }
        } else {
            status.set_label("Asetustiedoston polkua ei löytynyt.");
        }
    });

    let note = gtk4::Label::builder()
        .label("Kielen vaihto tulee voimaan uudelleenkäynnistyksessä (ei kielinappia).")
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
            state.active_project = Some(path);
            state.conversation_id = None;
        }
    }
    new_chat.set_sensitive(true);
    refresh_conversations(chat_list, state, lang);
    load_chat_history(chat, state, lang);
}

fn refresh_conversations(list: &gtk4::ListBox, state: &SharedState, lang: Lang) {
    while let Some(child) = list.first_child() {
        list.remove(&child);
    }
    let Ok(entries) = read_history() else { return; };
    let state = state.borrow();
    let project = state.active_project.as_deref();
    let add_row = |id: Option<&str>, title: &str| {
        let row = gtk4::ListBoxRow::new();
        row.set_widget_name(id.unwrap_or_default());
        let label = gtk4::Label::builder()
            .label(title)
            .xalign(0.0)
            .ellipsize(gtk4::pango::EllipsizeMode::End)
            .margin_top(8)
            .margin_bottom(8)
            .margin_start(8)
            .margin_end(8)
            .build();
        row.set_child(Some(&label));
        list.append(&row);
        if state.conversation_id.as_deref() == id {
            list.select_row(Some(&row));
        }
    };
    add_row(None, &crate::i18n::t(lang, "chat-previous-chat"));
    for (index, entry) in state_store::project_entries(&entries, project)
        .filter(|entry| entry.kind == "conversation")
        .enumerate()
    {
        if let Some(id) = entry.conversation_id.as_deref() {
            add_row(Some(id), &format!("{} {}", &crate::i18n::t(lang, "chat-planning-chat"), index + 1));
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
    s: Rc<Strings>,
) {
    let win = adw::Window::builder()
        .transient_for(&parent)
        .modal(true)
        .title(&crate::i18n::t(s.lang, "chat-new-project-window-title"))
        .default_width(560)
        .default_height(360)
        .build();

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    content.set_margin_top(16);
    content.set_margin_bottom(16);
    content.set_margin_start(16);
    content.set_margin_end(16);

    let title = gtk4::Label::builder()
        .label(&crate::i18n::t(s.lang, "chat-new-project-heading"))
        .halign(gtk4::Align::Start)
        .css_classes(["title-3"])
        .build();
    content.append(&title);

    let path_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let path_entry = gtk4::Entry::builder()
        .hexpand(true)
        .placeholder_text("Projektin kansio (polku)")
        .build();
    let t_common = crate::i18n::I18n::new(s.lang);
    let browse = gtk4::Button::with_label(&crate::i18n::t(s.lang, "chat-browse"));
    browse.set_tooltip_text(Some(&t_common.text("common-browse-hint")));
    browse.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(s.lang, "chat-browse"))]);
    browse.update_property(&[gtk4::accessible::Property::Description(&t_common.text("common-browse-hint"))]);
    path_row.append(&path_entry);
    path_row.append(&browse);
    content.append(&path_row);

    let name_entry = gtk4::Entry::builder()
        .placeholder_text(&crate::i18n::t(s.lang, "chat-project-name-placeholder"))
        .build();
    content.append(&name_entry);

    let init_git = gtk4::CheckButton::with_label(&crate::i18n::t(s.lang, "ui-init-git"));
    init_git.set_active(true);
    let create_config = gtk4::CheckButton::with_label(&crate::i18n::t(s.lang, "ui-create-config"));
    create_config.set_active(false);
    content.append(&init_git);
    content.append(&create_config);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    actions.set_halign(gtk4::Align::End);
    let cancel = gtk4::Button::with_label(&t_common.text("common-cancel"));
    cancel.set_tooltip_text(Some(&t_common.text("common-cancel-hint")));
    cancel.update_property(&[gtk4::accessible::Property::Label(&t_common.text("common-cancel"))]);
    cancel.update_property(&[gtk4::accessible::Property::Description(&t_common.text("common-cancel-hint"))]);
    let create = gtk4::Button::with_label(&crate::i18n::t(s.lang, "chat-create-project"));
    create.set_tooltip_text(Some(&t_common.text("common-add-hint")));
    create.update_property(&[gtk4::accessible::Property::Label(&crate::i18n::t(s.lang, "chat-create-project"))]);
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
        let s_browse = s.clone();
        browse.connect_clicked(move |_| {
            let dialog = gtk4::FileChooserDialog::new(
                Some(crate::i18n::t(s_browse.lang, "chat-choose-project-folder")),
                Some(&parent2),
                gtk4::FileChooserAction::SelectFolder,
                &[
                    (&crate::i18n::t(s_browse.lang, "common-cancel"), gtk4::ResponseType::Cancel),
                    (&crate::i18n::t(s_browse.lang, "chat-choose-folder-accept"), gtk4::ResponseType::Accept),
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
        let s_create = s.clone();
        create.connect_clicked(move |_| {
            let path = path_entry.text().trim().to_string();
            if path.is_empty() {
                return;
            }
            let project_path = std::path::PathBuf::from(&path);
            if let Err(e) = std::fs::create_dir_all(&project_path) {
                chat.append_message("error", &format!("{}: {e}", crate::i18n::t(s_create.lang, "chat-project-folder-create-failed")));
                return;
            }

            let git_dir = project_path.join(".git");
            if init_git.is_active() && !git_dir.exists() {
                let out = std::process::Command::new("git")
                    .arg("init")
                    .current_dir(&project_path)
                    .output();
                match out {
                    Ok(o) if o.status.success() => chat.append_message("system", &crate::i18n::t(s_create.lang, "chat-git-initialized")),
                    Ok(o) => chat.append_message("error", &format!("{}: {}", &crate::i18n::t(s_create.lang, "chat-git-init-failed"), String::from_utf8_lossy(&o.stderr))),
                    Err(e) => chat.append_message("error", &format!("{}: {e}", &crate::i18n::t(s_create.lang, "chat-git-init-failed"))),
                }
            }

            if create_config.is_active() {
                let cfg = project_path.join("config.toml");
                if !cfg.exists() {
                    let _ = std::fs::write(&cfg, "# Forgepath project config\n# Lisää provider- ja rooliasetukset tähän.\n");
                    chat.append_message("system", &crate::i18n::t(s_create.lang, "chat-config-created"));
                }
            }

            let display_name = {
                let n = name_entry.text().trim().to_string();
                if n.is_empty() { projects::project_name_from_path(&path) } else { n }
            };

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

            status.set_label(&format!("{}: {path} ({})", crate::i18n::t(s_create.lang, "chat-project-prefix"), crate::i18n::t(s_create.lang, "chat-dry-run")));
            select_project(path.clone(), &state, &sidebar.chat_list, &sidebar.new_chat_button, &chat, s_create.lang);
            composer.clear();
            chat.append_message("system", &format!("{}: {display_name} ({path})", crate::i18n::t(s_create.lang, "chat-new-project-created")));
            refresh_sidebar(&sidebar, &state, s_create.lang);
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
    s: Rc<Strings>,
) {
    let dialog = gtk4::FileChooserDialog::new(
        Some(&crate::i18n::t(s.lang, "chat-open-project")),
        Some(&window),
        gtk4::FileChooserAction::SelectFolder,
        &[
            (&crate::i18n::t(s.lang, "common-cancel"), gtk4::ResponseType::Cancel),
            (&crate::i18n::t(s.lang, "chat-choose-folder-accept"), gtk4::ResponseType::Accept),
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
                    status.set_label(&format!("{}: {path_str} ({})", &crate::i18n::t(s.lang, "chat-project-prefix"), &crate::i18n::t(s.lang, "chat-dry-run")));
                    select_project(path_str, &state, &sidebar.chat_list, &sidebar.new_chat_button, &chat, s.lang);
                    composer.clear();
                    refresh_sidebar(&sidebar, &state, s.lang);
                }
            }
        }
        d.close();
    });
    dialog.show();
}

fn handle_user_input(text: String, state: SharedState, run_state: SharedRunState, chat: ChatView, status: gtk4::Label, s: Rc<Strings>, sidebar: &gtk4::Widget) {
    let (project, conversation) = {
        let state = state.borrow();
        (state.active_project.clone(), state.conversation_id.clone())
    };
    log_chat(&project, conversation.as_deref(), "user", "chat", &text);
    chat.append_message(&crate::i18n::t(s.lang, "ui-you"), &text);

    if let Some(cmd) = commands::parse_command(&text) {
        match cmd {
            Command::Plan => {
                let msg = &crate::i18n::t(s.lang, "chat-plan-draft");
                chat.append_message("agent", msg);
                log_chat(&project, conversation.as_deref(), "assistant", "plan", msg);
            }
            Command::Run { name } => {
                let Some(repo) = project.clone() else {
                    chat.append_message("system", &crate::i18n::t(s.lang, "chat-select-project-first"));
                    return;
                };
                if run_state.borrow().running {
                    chat.append_message("system", &crate::i18n::t(s.lang, "chat-run-already-running"));
                    return;
                }
                let prompt = name.clone().unwrap_or_else(|| "Toteuta viimeisin suunnitelma".to_string());
                let req = RunRequest::new(prompt.clone(), repo.clone());
                chat.append_message("system", &format!("{}: {prompt} ({})", &crate::i18n::t(s.lang, "chat-run-started"), &crate::i18n::t(s.lang, "chat-dry-run")));
                status.set_label(&format!("{}: {repo}", &crate::i18n::t(s.lang, "chat-run-started")));
                start_runner(req, run_state, chat, status, s.clone(), conversation, sidebar.clone());
            }
            Command::Cancel => {
                let token = run_state.borrow().cancel.clone();
                if let Some(token) = token {
                    token.cancel();
                    chat.append_message("system", &crate::i18n::t(s.lang, "chat-cancel-requested"));
                    log_chat(&project, conversation.as_deref(), "system", "cancel_requested", "cancel requested");
                } else {
                    chat.append_message("system", &crate::i18n::t(s.lang, "chat-no-active-run"));
                }
            }
            Command::ShowDiff => {
                chat.append_message("system", &crate::i18n::t(s.lang, "chat-diff-later"));
            }
            Command::Merge => {
                chat.append_message("system", &crate::i18n::t(s.lang, "chat-merge-requires-confirmation"));
                log_chat(&project, conversation.as_deref(), "system", "merge_request", "merge requested by user; requires explicit confirmation");
            }
        }
        return;
    }

    // Plain chat: planning mode only, no code changes.
    let reply = &crate::i18n::t(s.lang, "chat-planning-mode-reply");
    chat.append_message("agent", reply);
    log_chat(&project, conversation.as_deref(), "assistant", "chat", reply);
}

fn start_runner(req: RunRequest, run_state: SharedRunState, chat: ChatView, status: gtk4::Label, s: Rc<Strings>, conversation: Option<String>, sidebar: gtk4::Widget) {
    sidebar.set_sensitive(false);
    let (tx, mut rx) = mpsc::unbounded_channel::<RunnerEvent>();
    let cancel = CancelToken::new();
    {
        let mut rs = run_state.borrow_mut();
        rs.running = true;
        rs.cancel = Some(cancel.clone());
    }

    let repo = req.repo.clone();
    std::thread::spawn(move || {
        let rt = tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .build();
        let Ok(rt) = rt else {
            let _ = tx.send(RunnerEvent::Failed("failed to create tokio runtime".into()));
            return;
        };
        rt.block_on(async {
            let runner = ForgepathRunner::default();
            runner.run_stream_cancellable(&req, tx, cancel).await;
        });
    });
    let project = Some(repo.clone());
    let run_state_done = run_state.clone();
    glib::timeout_add_local(Duration::from_millis(100), move || {
        while let Ok(ev) = rx.try_recv() {
            match ev {
                RunnerEvent::Started { prompt, repo } => {
                    chat.append_message("system", &format!("{}: {prompt} ({repo})", &crate::i18n::t(s.lang, "chat-run-started")));
                }
                RunnerEvent::Event(e) => {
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
                RunnerEvent::ParseError(err) => {
                    chat.append_message("system", &format!("JSONL parse error: {err}"));
                }
                RunnerEvent::Stderr(line) => {
                    chat.append_message("stderr", &line);
                }
                RunnerEvent::Finished { status_code } => {
                    let ok = status_code == Some(0);
                    chat.append_message("system", &format!("{}: exit={:?}", &crate::i18n::t(s.lang, "chat-run-finished"), status_code));
                    let ready = crate::i18n::t(s.lang, "common-ready");
                    let err = crate::i18n::t(s.lang, "common-error");
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(s.lang, "chat-project-prefix"), if ok { &ready } else { &err }));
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
                    chat.append_message("system", &crate::i18n::t(s.lang, "chat-run-cancelled"));
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(s.lang, "chat-project-prefix"), &crate::i18n::t(s.lang, "models-cancelled")));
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
                    status.set_label(&format!("{}: {repo} ({})", &crate::i18n::t(s.lang, "chat-project-prefix"), &crate::i18n::t(s.lang, "common-error")));
                    log_chat(&project, conversation.as_deref(), "system", "run_failed", &msg);
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    sidebar.set_sensitive(true);
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Line(_) => {}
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
