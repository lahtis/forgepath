use adw::prelude::*;
use gtk4::prelude::*;
use libadwaita as adw;

use crate::i18n::Lang;
use crate::services::projects::{self, ProjectEntry};
use crate::services::state_store::{self, LogEntry};
use crate::ui::chat_view::ChatView;
use crate::ui::composer::ComposerParts;
use crate::ui::sidebar::SidebarParts;
use crate::ui::SharedState;

pub(crate) fn load_recent_into_state(state: &SharedState) {
    if let Some(path) = projects::default_state_file() {
        let recent = projects::load_recent_projects(&path)
            .into_iter()
            .map(|p| p.path)
            .collect::<Vec<_>>();
        state.borrow_mut().recent_projects = recent;
    }
}

pub(crate) fn refresh_sidebar(sidebar: &SidebarParts, state: &SharedState, lang: Lang) {
    let recent = state.borrow().recent_projects.clone();
    sidebar.set_recent_projects(&recent, &crate::i18n::t(lang, "chat-no-recent-projects"));
}

pub(crate) fn read_history() -> std::io::Result<Vec<LogEntry>> {
    match state_store::default_log_file() {
        Some(path) => state_store::read_jsonl(&path),
        None => Ok(Vec::new()),
    }
}

pub(crate) fn append_history(entry: &LogEntry) -> std::io::Result<()> {
    let path = state_store::default_log_file()
        .ok_or_else(|| std::io::Error::other("Chat history directory is unavailable"))?;
    state_store::append_jsonl(&path, entry)
}

pub(crate) fn choose_chat_attachment(parent: &adw::ApplicationWindow, state: &SharedState, chat: &ChatView, lang: Lang) {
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
                    crate::app::chat::save_chat_message(&project, conversation.as_deref(), "attachment", "attachment", &text)?;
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

pub(crate) fn select_project(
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

pub(crate) fn refresh_conversations(list: &gtk4::ListBox, state: &SharedState, lang: Lang, chat: &ChatView) {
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

pub(crate) fn load_chat_history(chat: &ChatView, state: &SharedState, lang: Lang) {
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

pub(crate) fn open_new_project_window(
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
    let structure_picker = crate::ui::drop_down_strings(&profile_names.each_ref().map(String::as_str));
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
                    ProjectEntry { path: path.clone(), name: display_name.clone(), last_opened: Some(crate::app::now_ts()) },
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
pub(crate) fn choose_project_folder(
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
                            ProjectEntry { path: path_str.clone(), name: projects::project_name_from_path(&path_str), last_opened: Some(crate::app::now_ts()) },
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

pub(crate) fn save_chat_plan(state: &SharedState, lang: Lang) -> Result<String, String> {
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
