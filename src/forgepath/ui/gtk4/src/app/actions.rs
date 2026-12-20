use adw::prelude::*;
use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;
use std::rc::Rc;

use crate::i18n::Lang;
use crate::services::state_store::LogEntry;
use crate::ui;
use crate::ui::chat_view::ChatView;
use crate::ui::composer::ComposerParts;
use crate::ui::sidebar::SidebarParts;
use crate::ui::SharedState;

use super::chat;
use super::project_settings;
use super::router_drafts_page;
use super::settings_page;
use super::{
    append_history, choose_chat_attachment, choose_project_folder, load_chat_history, now_ts,
    open_new_project_window, refresh_conversations, select_project, ComposerClone ,
    SharedRunState,
};

pub(super) struct ActionContext {
    pub window: adw::ApplicationWindow,
    pub state: SharedState,
    pub run_state: SharedRunState,
    pub chat: ChatView,
    pub composer: ComposerParts,
    pub sidebar: SidebarParts,
    pub status_label: gtk4::Label,
    pub stack: gtk4::Stack,
    pub root_stack: gtk4::Stack,
    pub settings_scroller: gtk4::ScrolledWindow,
    pub project_settings_holder: gtk4::Box,
    pub model_picker: gtk4::MenuButton,
    pub settings_path: Option<std::path::PathBuf>,
    pub lang: Lang,
}

pub(super) fn install(ctx: ActionContext) {
    let ActionContext {
        window,
        state,
        run_state,
        chat,
        composer,
        sidebar,
        status_label,
        stack,
        root_stack,
        settings_scroller,
        project_settings_holder,
        model_picker,
        settings_path,
        lang: s,
    } = ctx;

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
        let parent = window.downgrade();
        let path = settings_path.clone();
        let state = state.clone();
        let help_window = std::cell::OnceCell::new();
        let action = gtk4::gio::SimpleAction::new("cloud-model-help", None);
        action.set_enabled(path.is_some());
        action.connect_activate(move |_, _| {
            if let (Some(parent), Some(path)) = (parent.upgrade(), path.as_ref()) {
                let help = help_window.get_or_init(|| {
                    let state = state.clone();
                    ui::project_providers::build_cloud_model_help(parent.upcast_ref(), path, s, move || {
                        state.borrow().active_project.clone()
                    })
                });
                help.present();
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
            let node_menu = crate::ui::combo_box_text();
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


}
