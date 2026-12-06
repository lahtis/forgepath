use adw::prelude::*;
use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;
use std::cell::RefCell;
use std::rc::Rc;
use std::sync::mpsc;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::domain::commands::{self, Command};
use crate::domain::events::ChatMessage;
use crate::services::projects::{self, ProjectEntry};
use crate::services::runner::{CancelToken, ForgepathRunner, RunRequest, RunnerEvent};
use crate::services::state_store::{self, LogEntry};
use crate::ui::chat_view::ChatView;
use crate::ui::composer::ComposerParts;
use crate::ui::sidebar::SidebarParts;
use crate::ui::{self, SharedState};

#[derive(Clone, Default)]
struct RunState {
    running: bool,
    cancel: Option<CancelToken>,
}
type SharedRunState = Rc<RefCell<RunState>>;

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

    let sidebar = ui::sidebar::build();
    let chat = ui::chat_view::build();
    let composer = ui::composer::build();

    refresh_sidebar(&sidebar, &state);
    load_chat_history(&chat);

    let header = adw::HeaderBar::new();
    let status_label = gtk4::Label::builder()
        .label("Ei projektia valittuna (dry-run)")
        .halign(gtk4::Align::Start)
        .ellipsize(gtk4::pango::EllipsizeMode::End)
        .build();
    header.set_title_widget(Some(&status_label));

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    content.append(&header);
    content.append(&chat.root);
    content.append(&composer.root);

    let split = adw::OverlaySplitView::builder()
        .sidebar_width_fraction(0.28)
        .min_sidebar_width(240.0)
        .max_sidebar_width(360.0)
        .content(&content)
        .sidebar(&sidebar.root)
        .build();

    // Wire open project.
    {
        let window_clone = window.clone();
        let state = state.clone();
        let sidebar_c = sidebar.clone_refs();
        let status = status_label.clone();
        let chat_c = chat.clone();
        sidebar.open_project_button.connect_clicked(move |_| {
            choose_project_folder(window_clone.clone(), state.clone(), sidebar_c.clone_refs(), status.clone(), chat_c.clone());
        });
    }
    // Wire new project.
    {
        let window_clone = window.clone();
        let state = state.clone();
        let sidebar_c = sidebar.clone_refs();
        let status = status_label.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        sidebar.new_project_button.connect_clicked(move |_| {
            open_new_project_window(window_clone.clone(), state.clone(), sidebar_c.clone_refs(), status.clone(), chat_c.clone(), composer_c.clone_parts());
        });
    }
    // Wire settings (placeholder).
    {
        let chat_c = chat.clone();
        sidebar.settings_button.connect_clicked(move |_| {
            chat_c.append_message("system", "Asetukset: tulossa (config/provider/sandbox).");
        });
    }
    // Wire recent selection.
    {
        let state = state.clone();
        let status = status_label.clone();
        let chat_c = chat.clone();
        sidebar.recent_list.connect_row_activated(move |_, row| {
            let path = row.widget_name().to_string();
            if path.is_empty() { return; }
            state.borrow_mut().active_project = Some(path.clone());
            status.set_label(&format!("Projekti: {path} (dry-run)"));
            chat_c.append_message("system", &format!("Aktiivinen projekti: {path}"));
        });
    }

    // Wire send.
    {
        let state = state.clone();
        let run_state = run_state.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        let status = status_label.clone();
        composer.send_button.connect_clicked(move |_| {
            let text = composer_c.text();
            let text = text.trim().to_string();
            if text.is_empty() { return; }
            composer_c.clear();
            handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone());
        });
    }

    // Enter sends, Shift+Enter inserts newline.
    {
        let state = state.clone();
        let run_state = run_state.clone();
        let chat_c = chat.clone();
        let composer_c = composer.clone_parts();
        let status = status_label.clone();
        let controller = gtk4::EventControllerKey::new();
        controller.connect_key_pressed(move |_, key, _, modifiers| {
            let is_enter = matches!(key, gtk4::gdk::Key::Return | gtk4::gdk::Key::KP_Enter);
            let shift = modifiers.contains(gtk4::gdk::ModifierType::SHIFT_MASK);
            if is_enter && !shift {
                let text = composer_c.text();
                let text = text.trim().to_string();
                if !text.is_empty() {
                    composer_c.clear();
                    handle_user_input(text, state.clone(), run_state.clone(), chat_c.clone(), status.clone());
                }
                return glib::Propagation::Stop;
            }
            glib::Propagation::Proceed
        });
        composer.text_view.add_controller(controller);
    }

    window.set_content(Some(&split));
    window.present();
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

fn refresh_sidebar(sidebar: &SidebarParts, state: &SharedState) {
    let recent = state.borrow().recent_projects.clone();
    sidebar.set_recent_projects(&recent);
}

fn load_chat_history(chat: &ChatView) {
    let Some(path) = state_store::default_log_file() else { return; };
    let Ok(entries) = state_store::read_jsonl(&path) else { return; };
    let start = entries.len().saturating_sub(100);
    for entry in entries.into_iter().skip(start) {
        if let Some(msg) = entry.payload.as_object() {
            let role = msg.get("role").and_then(|v| v.as_str()).unwrap_or(&entry.kind);
            let text = msg.get("text").and_then(|v| v.as_str()).unwrap_or("");
            if !text.is_empty() {
                chat.append_message(role, text);
            }
        }
    }
}


fn open_new_project_window(
    parent: adw::ApplicationWindow,
    state: SharedState,
    sidebar: SidebarParts,
    status: gtk4::Label,
    chat: ChatView,
    composer: ComposerParts,
) {
    let win = adw::Window::builder()
        .transient_for(&parent)
        .modal(true)
        .title("Uusi projekti")
        .default_width(560)
        .default_height(360)
        .build();

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    content.set_margin_top(16);
    content.set_margin_bottom(16);
    content.set_margin_start(16);
    content.set_margin_end(16);

    let title = gtk4::Label::builder()
        .label("Luo uusi Forgepath-projekti")
        .halign(gtk4::Align::Start)
        .css_classes(["title-3"])
        .build();
    content.append(&title);

    let path_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let path_entry = gtk4::Entry::builder()
        .hexpand(true)
        .placeholder_text("Projektin kansio (polku)")
        .build();
    let browse = gtk4::Button::with_label("Selaa...");
    path_row.append(&path_entry);
    path_row.append(&browse);
    content.append(&path_row);

    let name_entry = gtk4::Entry::builder()
        .placeholder_text("Projektin nimi (valinnainen)")
        .build();
    content.append(&name_entry);

    let init_git = gtk4::CheckButton::with_label("Alusta Git-repo jos puuttuu");
    init_git.set_active(true);
    let create_config = gtk4::CheckButton::with_label("Luo config.toml jos puuttuu");
    create_config.set_active(false);
    content.append(&init_git);
    content.append(&create_config);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    actions.set_halign(gtk4::Align::End);
    let cancel = gtk4::Button::with_label("Peru");
    let create = gtk4::Button::with_label("Luo projekti");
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
        browse.connect_clicked(move |_| {
            let dialog = gtk4::FileChooserNative::builder()
                .title("Valitse projektikansio")
                .transient_for(&parent2)
                .action(gtk4::FileChooserAction::SelectFolder)
                .accept_label("Valitse")
                .cancel_label("Peru")
                .build();
            let pe = path_entry2.clone();
            dialog.connect_response(move |d, response| {
                if response == gtk4::ResponseType::Accept {
                    if let Some(file) = d.file() {
                        if let Some(path) = file.path() {
                            pe.set_text(&path.display().to_string());
                        }
                    }
                }
                d.destroy();
            });
            dialog.show();
        });
    }
    {
        let win2 = win.clone();
        create.connect_clicked(move |_| {
            let path = path_entry.text().trim().to_string();
            if path.is_empty() {
                return;
            }
            let project_path = std::path::PathBuf::from(&path);
            if let Err(e) = std::fs::create_dir_all(&project_path) {
                chat.append_message("error", &format!("Projektikansion luonti epäonnistui: {e}"));
                return;
            }

            let git_dir = project_path.join(".git");
            if init_git.is_active() && !git_dir.exists() {
                let out = std::process::Command::new("git")
                    .arg("init")
                    .current_dir(&project_path)
                    .output();
                match out {
                    Ok(o) if o.status.success() => chat.append_message("system", "Git-repo alustettu."),
                    Ok(o) => chat.append_message("error", &format!("git init epäonnistui: {}", String::from_utf8_lossy(&o.stderr))),
                    Err(e) => chat.append_message("error", &format!("git init epäonnistui: {e}")),
                }
            }

            if create_config.is_active() {
                let cfg = project_path.join("config.toml");
                if !cfg.exists() {
                    let _ = std::fs::write(&cfg, "# Forgepath project config\n# Lisää provider- ja rooliasetukset tähän.\n");
                    chat.append_message("system", "Luotiin config.toml.");
                }
            }

            let display_name = {
                let n = name_entry.text().trim().to_string();
                if n.is_empty() { projects::project_name_from_path(&path) } else { n }
            };

            state.borrow_mut().active_project = Some(path.clone());
            {
                let mut s = state.borrow_mut();
                s.recent_projects.retain(|p| p != &path);
                s.recent_projects.insert(0, path.clone());
                s.recent_projects.truncate(20);
            }
            if let Some(state_file) = projects::default_state_file() {
                let _ = projects::add_recent_project(
                    &state_file,
                    ProjectEntry { path: path.clone(), name: display_name.clone(), last_opened: Some(now_ts()) },
                    20,
                );
            }

            status.set_label(&format!("Projekti: {path} (dry-run)"));
            chat.clear();
            composer.clear();
            chat.append_message("system", &format!("Uusi projekti luotu: {display_name} ({path})"));
            log_chat(&Some(path.clone()), "system", "project_created", &format!("new project: {display_name}"), None);
            refresh_sidebar(&sidebar, &state);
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
) {
    let dialog = gtk4::FileChooserNative::builder()
        .title("Avaa projekti")
        .transient_for(&window)
        .action(gtk4::FileChooserAction::SelectFolder)
        .accept_label("Avaa")
        .cancel_label("Peru")
        .build();
    dialog.connect_response(move |d, response| {
        if response == gtk4::ResponseType::Accept {
            if let Some(file) = d.file() {
                if let Some(path) = file.path() {
                    let path_str = path.display().to_string();
                    state.borrow_mut().active_project = Some(path_str.clone());
                    {
                        let mut s = state.borrow_mut();
                        s.recent_projects.retain(|p| p != &path_str);
                        s.recent_projects.insert(0, path_str.clone());
                        s.recent_projects.truncate(20);
                    }
                    if let Some(state_file) = projects::default_state_file() {
                        let _ = projects::add_recent_project(
                            &state_file,
                            ProjectEntry { path: path_str.clone(), name: projects::project_name_from_path(&path_str), last_opened: Some(now_ts()) },
                            20,
                        );
                    }
                    status.set_label(&format!("Projekti: {path_str} (dry-run)"));
                    chat.append_message("system", &format!("Projekti valittu: {path_str}"));
                    refresh_sidebar(&sidebar, &state);
                }
            }
        }
        d.destroy();
    });
    dialog.show();
}

fn handle_user_input(text: String, state: SharedState, run_state: SharedRunState, chat: ChatView, status: gtk4::Label) {
    let project = state.borrow().active_project.clone();
    log_chat(&project, "user", "chat", &text, None);
    chat.append_message("sinä", &text);

    if let Some(cmd) = commands::parse_command(&text) {
        match cmd {
            Command::Plan => {
                let msg = "Suunnitelmaluonnos: kerää päätökset chatista ja aja /toteuta kun haluat käynnistää ajon.";
                chat.append_message("agent", msg);
                log_chat(&project, "assistant", "plan", msg, None);
            }
            Command::Run { name } => {
                let Some(repo) = project.clone() else {
                    chat.append_message("system", "Valitse ensin projekti.");
                    return;
                };
                if run_state.borrow().running {
                    chat.append_message("system", "Ajo on jo käynnissä. Käytä /peru tai odota.");
                    return;
                }
                let prompt = name.clone().unwrap_or_else(|| "Toteuta viimeisin suunnitelma".to_string());
                let req = RunRequest::new(prompt.clone(), repo.clone());
                chat.append_message("system", &format!("Käynnistetään ajo (dry-run): {prompt}"));
                status.set_label(&format!("Ajo käynnissä: {repo}"));
                start_runner(req, run_state, chat, status);
            }
            Command::Cancel => {
                let token = run_state.borrow().cancel.clone();
                if let Some(token) = token {
                    token.cancel();
                    chat.append_message("system", "Peruutuspyyntö lähetetty käynnissä olevalle ajolle.");
                    log_chat(&project, "system", "cancel_requested", "cancel requested", None);
                } else {
                    chat.append_message("system", "Ei käynnissä olevaa ajoa.");
                }
            }
            Command::ShowDiff => {
                chat.append_message("system", "Diff-näkymä tulee vaiheessa 3 (käytä toistaiseksi --save-diff / git diff).");
            }
            Command::Merge => {
                chat.append_message("system", "Yhdistäminen vaatii käyttäjän vahvistuksen. Automaattista mergeä ei tehdä.");
                log_chat(&project, "system", "merge_request", "merge requested by user; requires explicit confirmation", None);
            }
        }
        return;
    }

    // Plain chat: planning mode only, no code changes.
    let reply = "Suunnittelutila: viesti tallennettu. Käytä /toteuta kun haluat käynnistää ajon (dry-run oletuksena).";
    chat.append_message("agent", reply);
    log_chat(&project, "assistant", "chat", reply, None);
}

fn start_runner(req: RunRequest, run_state: SharedRunState, chat: ChatView, status: gtk4::Label) {
    let (tx, rx) = mpsc::channel::<RunnerEvent>();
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
            runner.run_stream_cancellable(&req, {
                let (atx, mut arx) = tokio::sync::mpsc::unbounded_channel();
                let tx2 = tx.clone();
                tokio::spawn(async move {
                    while let Some(ev) = arx.recv().await {
                        if tx2.send(ev).is_err() { break; }
                    }
                });
                atx
            }, cancel).await;
        });
    });
    let project = Some(repo.clone());
    let run_state_done = run_state.clone();
    glib::timeout_add_local(Duration::from_millis(100), move || {
        while let Ok(ev) = rx.try_recv() {
            match ev {
                RunnerEvent::Started { prompt, repo } => {
                    chat.append_message("system", &format!("Runner käynnistetty: {prompt} ({repo})"));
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
                    log_chat(&project, "assistant", &e.kind, &msg, None);
                }
                RunnerEvent::ParseError(err) => {
                    chat.append_message("system", &format!("JSONL parse error: {err}"));
                }
                RunnerEvent::Stderr(line) => {
                    chat.append_message("stderr", &line);
                }
                RunnerEvent::Finished { status_code } => {
                    let ok = status_code == Some(0);
                    chat.append_message("system", &format!("Ajo päättyi: exit={:?}", status_code));
                    status.set_label(&format!("Projekti: {repo} ({})", if ok { "valmis" } else { "virhe" }));
                    log_chat(&project, "system", "run_finished", &format!("exit={:?}", status_code), None);
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Cancelled => {
                    chat.append_message("system", "Ajo peruttu.");
                    status.set_label(&format!("Projekti: {repo} (peruttu)"));
                    log_chat(&project, "system", "run_cancelled", "cancelled", None);
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Failed(msg) => {
                    chat.append_message("error", &msg);
                    status.set_label(&format!("Projekti: {repo} (virhe)"));
                    log_chat(&project, "system", "run_failed", &msg, None);
                    {
                        let mut rs = run_state_done.borrow_mut();
                        rs.running = false;
                        rs.cancel = None;
                    }
                    return glib::ControlFlow::Break;
                }
                RunnerEvent::Line(_) => {}
            }
        }
        glib::ControlFlow::Continue
    });
}

fn log_chat(project: &Option<String>, role: &str, kind: &str, text: &str, run_id: Option<String>) {
    let Some(path) = state_store::default_log_file() else { return; };
    let msg = ChatMessage {
        id: format!("msg-{}-{}", now_ts(), role),
        role: role.to_string(),
        kind: kind.to_string(),
        text: state_store::redact_basic(text),
        created_at: now_ts(),
        run_id,
        project: project.clone(),
    };
    let _ = state_store::append_jsonl(&path, &LogEntry::chat(msg));
}

// Small helper traits to clone parts without making GTK types weird.
trait SidebarClone {
    fn clone_refs(&self) -> SidebarParts;
}
impl SidebarClone for SidebarParts {
    fn clone_refs(&self) -> SidebarParts {
        SidebarParts {
            root: self.root.clone(),
            new_project_button: self.new_project_button.clone(),
            open_project_button: self.open_project_button.clone(),
            settings_button: self.settings_button.clone(),
            recent_list: self.recent_list.clone(),
        }
    }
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
        }
    }
}
