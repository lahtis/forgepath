use gtk4::prelude::*;

use crate::i18n::Lang;
use crate::ui;

pub(super) fn build_settings_page(lang: Lang, settings_path: Option<std::path::PathBuf>, ui_settings: &crate::services::settings::UiSettings, stack: Option<gtk4::Stack>, project: &str) -> gtk4::Box {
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
    let lang_combo = crate::ui::drop_down_strings(&lang_names);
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
        let picker = crate::ui::combo_box_text();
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
        let widget = crate::ui::combo_box_text();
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
    let window_adj = gtk4::Adjustment::new(0.0, 0.0, 2_000_000.0, 1024.0, 8192.0, 0.0);
    let window = crate::ui::spin_button(Some(&window_adj), 1024.0, 0);
    window.set_widget_name("ui-settings-model-windows-value");
    window.set_numeric(true);
    window.set_hexpand(true);
    window.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-settings-model-windows"))]);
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
                window.set_value(0.0);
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
    let saved_project = crate::services::project_settings::load_project_settings(project);
    let initial_context_windows = saved_project.model_context_windows;
    let mut choices = ui::project_providers::context_window_choices(project);
    provider.set_sensitive(!project.is_empty());
    for (id, models) in &initial_context_windows {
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
    let windows = std::rc::Rc::new(std::cell::RefCell::new(initial_context_windows.clone()));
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
            let manual = key.is_some() && value.is_some();
            window.set_sensitive(manual);
            window.set_value(value.unwrap_or(0) as f64);
            *selected.borrow_mut() = key;
        }
    });
    window.connect_value_changed({
        let windows = windows.clone();
        let selected = selected.clone();
        move |entry| {
            let key = selected.borrow();
            let Some((id, model)) = key.as_ref() else { return; };
            let value = entry.value() as u32;
            if value == 0 {
                let mut windows = windows.borrow_mut();
                if let Some(models) = windows.get_mut(id) {
                    models.remove(model);
                    if models.is_empty() {
                        windows.remove(id);
                    }
                }
            } else {
                windows.borrow_mut().entry(id.clone()).or_default().insert(model.clone(), value);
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

    let egui_row = setting_row("ui-settings-egui-bin");
    let egui_path = gtk4::Entry::builder()
        .text(ui_settings.egui_bin.as_deref().unwrap_or_default())
        .hexpand(true)
        .build();
    egui_path.set_widget_name("ui-settings-egui-bin");
    egui_path.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-settings-egui-bin"))]);
    let pick_egui = gtk4::Button::with_label(&t.text("common-browse"));
    let pick_title = t.text("ui-settings-egui-bin-browse");
    pick_egui.set_tooltip_text(Some(&pick_title));
    pick_egui.update_property(&[gtk4::accessible::Property::Label(&pick_title)]);
    {
        let path = egui_path.clone();
        let cancel = t.text("common-cancel");
        let open = t.text("common-open");
        pick_egui.connect_clicked(move |button| {
            let parent = button.root().and_downcast::<gtk4::Window>();
            let chooser = gtk4::FileChooserDialog::new(
                Some(&pick_title), parent.as_ref(), gtk4::FileChooserAction::Open,
                &[(&cancel, gtk4::ResponseType::Cancel), (&open, gtk4::ResponseType::Accept)],
            );
            chooser.set_modal(true);
            let current = path.text();
            if std::path::Path::new(current.as_str()).is_file() {
                let _ = chooser.set_file(&gtk4::gio::File::for_path(current.as_str()));
            }
            let path = path.clone();
            chooser.connect_response(move |chooser, response| {
                if response == gtk4::ResponseType::Accept {
                    if let Some(file) = chooser.file().and_then(|file| file.path()) {
                        if let Some(file) = file.to_str() {
                            path.set_text(file);
                        }
                    }
                }
                chooser.close();
            });
            chooser.present();
        });
    }
    egui_row.append(&egui_path);
    egui_row.append(&pick_egui);
    page.append(&egui_row);

    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    save.set_halign(gtk4::Align::Start);
    page.append(&save);

    let status = gtk4::Label::builder().label("").halign(gtk4::Align::Start).css_classes(["dim-label"]).build();
    page.append(&status);

    let settings_path_c = settings_path.clone();
    let invalid_catalog = t.text("providers-catalog-directory-unavailable");
    let project = project.to_owned();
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
            let window_value = window.value() as u32;
            if window_mode.active_id().as_deref() == Some("manual") && window_value == 0 {
                status.set_label(&crate::i18n::t(selected_lang, "ui-settings-response-invalid"));
                return;
            }
            settings.planner_response_tokens = planner_tokens;
            settings.coder_response_tokens = coder_tokens;

            settings.planner_repo_map_chars = planner;
            settings.coder_repo_map_chars = coder;
            settings.max_context_files = max_files;
            settings.provider_catalog_dir = directory;
            let egui_path = egui_path.text();
            settings.egui_bin = (!egui_path.trim().is_empty()).then(|| egui_path.to_string());

            settings.language = lang_code;
            settings.dry_run_default = dry_run.is_active();
            let result = (|| -> std::io::Result<()> {
                if !project.is_empty() && *windows.borrow() != initial_context_windows {
                    let mut next = crate::services::project_settings::load_project_settings(&project);
                    next.model_context_windows.clone_from(&windows.borrow());
                    crate::services::project_settings::save_project_settings(&next)?;
                }
                crate::services::settings::save_settings(path, &settings)
            })();
            match result {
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
