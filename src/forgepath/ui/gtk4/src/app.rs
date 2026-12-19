use adw::prelude::*;
use gtk4::prelude::*;
use libadwaita as adw;
use std::cell::RefCell;
use std::rc::Rc;
use std::time::{SystemTime, UNIX_EPOCH};

use crate::services::runner::{CancelToken, PauseToken};
use crate::ui::composer::ComposerParts;
use crate::i18n::Lang;
use crate::ui::{self};

#[derive(Clone, Default)]
struct RunState {
    running: bool,
    cancel: Option<CancelToken>,
    pause: Option<PauseToken>,
}
type SharedRunState = Rc<RefCell<RunState>>;

mod router_drafts_page;
mod project_settings;
mod settings_page;
mod mcp;
mod chat;
mod actions;
mod error_blueprint;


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
    program_section.append(
        Some(&crate::i18n::t(s, "ui-project-cloud-model-help")),
        Some("win.cloud-model-help"),
    );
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

    actions::install(actions::ActionContext {
        window: window.clone(),
        state: state.clone(),
        run_state: run_state.clone(),
        chat: chat.clone(),
        composer: composer.clone_parts(),
        sidebar: sidebar.clone(),
        status_label: status_label.clone(),
        stack: stack.clone(),
        root_stack: root_stack.clone(),
        settings_scroller: settings_scroller.clone(),
        project_settings_holder: project_settings_holder.clone(),
        model_picker: model_picker.clone(),
        settings_path: settings_path.clone(),
        lang: s,
    });

    window.set_content(Some(&root_stack));
    window.present();
}

mod util;
pub(super) use util::{
    append_history, choose_chat_attachment, choose_project_folder, load_chat_history,
    load_recent_into_state, open_new_project_window, read_history,
    refresh_conversations, refresh_sidebar, save_chat_plan, select_project,
};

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
