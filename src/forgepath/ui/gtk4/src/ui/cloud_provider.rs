use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;
use std::cell::RefCell;
use std::rc::Rc;

use crate::services::{cloud_profiles, provider_catalog, settings};
use crate::ui::{
    provider_form::{self, combo, group},
    strings::Strings,
};

const PRESETS: [(&str, &str); 11] = [
    ("custom", "Custom Provider"),
    ("ollama_cloud", "Ollama Cloud"),
    ("openrouter", "OpenRouter"),
    ("groq", "Groq"),
    ("openai", "OpenAI"),
    ("anthropic", "Claude"),
    ("gemini", "Gemini"),
    ("mistral", "Mistral AI"),
    ("deepseek", "DeepSeek"),
    ("nvidia", "NVIDIA NIM"),
    ("cloudflare", "Cloudflare Workers AI"),
];

const FORMATS: [&str; 4] = ["openai_compatible", "anthropic", "gemini", "ollama"];
const AUTH: [&str; 3] = ["bearer_token", "api_key", "none"];
const SOURCES: [&str; 2] = ["env_file", "keyring"];
const SHARING: [&str; 2] = ["ask_each_chat", "allow_all_chats"];

pub fn present(
    parent: &gtk4::Window,
    s: &Strings,
    profile_name: Option<String>,
    close_parent: bool,
    on_saved: impl Fn() + Clone + 'static,
) {
    let path = settings::default_settings_file();
    let ui_settings = path
        .as_ref()
        .map(settings::load_settings)
        .unwrap_or_default();
    let directory = path
        .as_ref()
        .zip(ui_settings.provider_catalog_dir.as_ref())
        .map(|(path, directory)| settings::resolve_catalog_dir(path, directory));
    let saved = profile_name.as_ref().and_then(|name| {
        ui_settings
            .cloud_profiles
            .into_iter()
            .find(|profile| &profile.name == name)
    });
    if profile_name.is_some() && saved.is_none() {
        return;
    }
    let editing = Rc::new(RefCell::new(profile_name));
    let t = crate::i18n::I18n::new(s.lang);
    let (window, page) = provider_form::window(
        parent,
        &t.text("providers-custom-provider-title"),
        &t.text("providers-custom-provider-description"),
        720,
    );

    let connection = group(&page, &t.text("providers-connection-group"));
    let catalog = provider_catalog::load(directory.as_deref());
    if let Err(error) = &catalog {
        connection.set_description(Some(&format!(
            "{} {error}",
            &t.text("providers-catalog-directory-unavailable")
        )));
    }
    let providers = Rc::new(catalog.unwrap_or_default());
    let mut choices: Vec<(String, String)> = PRESETS
        .iter()
        .map(|(id, label)| ((*id).into(), (*label).into()))
        .collect();
    choices[0].1 = t.text("providers-custom-provider-option");
    for (id, provider) in providers.iter() {
        if !PRESETS.iter().any(|(preset_id, _)| *preset_id == id) {
            let label = if provider.name.is_empty() {
                id
            } else {
                &provider.name
            };
            choices.push((id.clone(), label.clone()));
        }
    }
    let presets = Rc::new(choices);
    let preset_names: Vec<_> = presets.iter().map(|(_, label)| label.as_str()).collect();
    let preset = combo(&connection, &t.text("providers-provider-field"), &preset_names);
    preset.set_use_markup(true);
    preset.set_title(&format!(
        "<b>{}</b>",
        gtk4::glib::markup_escape_text(&t.text("providers-provider-field"))
    ));
    let name = entry(&connection, &t.text("providers-provider-name"));
    let url = entry(&connection, "Base URL");

    let compatibility = group(&page, &t.text("providers-api-compatibility"));
    let format = combo(
        &compatibility,
        &t.text("providers-api-format"),
        &[
            "OpenAI-compatible",
            "Anthropic Messages",
            "Gemini",
            "Ollama",
        ],
    );
    let auth = combo(
        &compatibility,
        &t.text("providers-authentication"),
        &["Bearer Token", "API Token", &t.text("providers-no-authentication")],
    );

    let credentials = group(&page, &t.text("providers-api-key-group"));
    let source = combo(&credentials, &t.text("providers-key-source"), &[&t.text("providers-env-file"), &t.text("providers-keyring")]);
    let env_file = entry(&credentials, &t.text("providers-env-file-path"));
    let key = entry(&credentials, &t.text("providers-env-key-name"));

    let t_models = crate::i18n::I18n::new(s.lang);
    let models = group(&page, &t.text("models-models"));
    let add = gtk4::Button::with_label(&t.text("models-add-model"));
    add.set_tooltip_text(Some(&t_models.text("common-add-hint")));
    add.update_property(&[gtk4::accessible::Property::Label(&t.text("models-add-model"))]);
    add.update_property(&[gtk4::accessible::Property::Description(&t_models.text("common-add-hint"))]);
    add.set_valign(gtk4::Align::Center);
    models.set_header_suffix(Some(&add));
    let discover_group = group(&page, "");
    let discover = adw::SwitchRow::builder().title(&t.text("models-discover-models")).build();
    discover_group.add(&discover);

    let fallbacks = group(&page, &t.text("providers-fallback-models"));
    let add_fallback = gtk4::Button::with_label(&t.text("providers-add-fallback-model"));
    add_fallback.set_tooltip_text(Some(&t_models.text("common-add-hint")));
    add_fallback.update_property(&[gtk4::accessible::Property::Label(&t.text("providers-add-fallback-model"))]);
    add_fallback.update_property(&[gtk4::accessible::Property::Description(&t_models.text("common-add-hint"))]);
    add_fallback.set_valign(gtk4::Align::Center);
    fallbacks.set_header_suffix(Some(&add_fallback));
    let model_choices = Rc::new(ModelChoices {
        primary: combo(&discover_group, &t.text("models-primary-model"), &[&t.text("providers-select-model")]),
        fallback_group: fallbacks,
        fallback_rows: RefCell::new(Vec::new()),
        fallback_title: Box::leak(crate::i18n::t(s.lang, "providers-fallback-model").into_boxed_str()),
        remove_fallback_label: Box::leak(crate::i18n::t(s.lang, "models-remove-model").into_boxed_str()),
        drag_fallback_label: Box::leak(crate::i18n::t(s.lang, "providers-drag-fallback-model").into_boxed_str()),
        first_label: Box::leak(crate::i18n::t(s.lang, "providers-select-model").into_boxed_str()),
        catalog: RefCell::new(Vec::new()),
        entries: RefCell::new(Vec::new()),
    });
    model_choices.primary.set_enable_search(true);
    let choices_ref = Rc::downgrade(&model_choices);
    add_fallback.connect_clicked(move |_| {
        if let Some(choices) = choices_ref.upgrade() {
            choices.add_fallback(None);
        }
    });

    let models_ref = models.downgrade();
    let choices_ref = Rc::downgrade(&model_choices);
    let strings = s.clone();
    add.connect_clicked(move |_| {
        if let (Some(models), Some(choices)) = (models_ref.upgrade(), choices_ref.upgrade()) {
            add_model(&models, &choices, &strings, "");
        }
    });

    let sharing = group(&page, &t.text("providers-sharing-permissions"));
    sharing.set_description(Some(&t.text("providers-sharing-warning")));
    let policy = combo(
        &sharing,
        &t.text("providers-message-sharing"),
        &[&t.text("chat-ask-each-chat"), &t.text("chat-allow-all-chats")],
    );

    let status = gtk4::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .visible(false)
        .build();
    page.append(&status);
    let t = crate::i18n::I18n::new(s.lang);
    let save = gtk4::Button::with_label(&t.text("ui-save-and-connect"));
    save.set_tooltip_text(Some(&t.text("common-save-hint")));
    save.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-save-and-connect"))]);
    save.update_property(&[gtk4::accessible::Property::Description(&t.text("common-save-hint"))]);
    save.add_css_class("suggested-action");
    page.append(&save);
    let cancel = gtk4::Button::with_label(&t.text("common-cancel"));
    cancel.set_tooltip_text(Some(&t.text("common-cancel-hint")));
    cancel.update_property(&[gtk4::accessible::Property::Label(&t.text("common-cancel"))]);
    cancel.update_property(&[gtk4::accessible::Property::Description(&t.text("common-cancel-hint"))]);
    page.append(&cancel);
    let close = window.downgrade();
    cancel.connect_clicked(move |_| {
        if let Some(window) = close.upgrade() {
            window.close();
        }
    });

    let catalog = discover.clone();
    let format_choice = format.clone();
    let auth_choice = auth.clone();
    let refresh_preset = {
        let providers = providers.clone();
        let presets = presets.clone();
        let name = name.clone();
        let url = url.clone();
        let key = key.clone();
        let model_choices = model_choices.clone();
        move |preset: &adw::ComboRow| {
            let Some((id, label)) = presets.get(preset.selected() as usize) else {
                return;
            };
            let metadata = providers.get(id);
            let supports_catalog =
                id == "openrouter" && metadata.is_some_and(|entry| !entry.models_url.is_empty());
            catalog.set_sensitive(supports_catalog);
            catalog.set_active(supports_catalog);
            model_choices.primary.set_selected(0);
            model_choices.clear_fallbacks();
            model_choices.set_catalog(
                metadata
                    .map(|entry| entry.models.clone())
                    .unwrap_or_default(),
            );
            if let Some(metadata) = metadata {
                name.set_text(label);
                url.set_text(&metadata.base_url);
                key.set_text(&metadata.api_key_env);
            }
            let protocol = metadata
                .map(|entry| entry.protocol.as_str())
                .unwrap_or_default();
            let native_format = match (protocol, id.as_str()) {
                ("anthropic_messages", _) | ("", "anthropic") => 1,
                ("gemini", _) | ("", "gemini") => 2,
                ("ollama", _) | ("", "ollama_cloud") => 3,
                _ => 0,
            };
            format_choice.set_selected(native_format);
            auth_choice.set_selected(
                if metadata.is_some_and(|entry| entry.api_key_env.is_empty()) {
                    2
                } else {
                    u32::from(matches!(native_format, 1 | 2))
                },
            );
        }
    };
    if let Some(saved) = saved {
        if let Some(index) = presets.iter().position(|(id, _)| *id == saved.preset) {
            preset.set_selected(index as u32);
        }
        refresh_preset(&preset);
        name.set_text(&saved.name);
        url.set_text(&saved.base_url);
        select_id(&format, &FORMATS, &saved.api_format);
        select_id(&auth, &AUTH, &saved.authentication);
        if let Some(source_id) = &saved.key_source {
            select_id(&source, &SOURCES, source_id);
        }
        env_file.set_text(saved.env_file.as_deref().unwrap_or_default());
        key.set_text(saved.key_reference.as_deref().unwrap_or_default());
        for model in &saved.models {
            add_model(&models, &model_choices, s, model);
        }
        let saved_choices = saved
            .primary_model
            .iter()
            .chain(&saved.fallback_models)
            .cloned();
        let initial_catalog = model_choices.catalog.borrow().clone();
        model_choices.set_catalog(provider_catalog::merge_models(
            initial_catalog.into_iter().chain(saved.discovered_models),
            saved_choices,
        ));
        set_model_choice(&model_choices.primary, saved.primary_model.as_deref());
        for model in &saved.fallback_models {
            model_choices.add_fallback(Some(model));
        }
        discover.set_active(discover.is_sensitive() && saved.discover_models);
        select_id(&policy, &SHARING, &saved.message_sharing);
    } else {
        refresh_preset(&preset);
    }
    preset.connect_selected_notify(move |preset| refresh_preset(preset));

    let label_env = t.text("providers-env-key-name");
    let label_keyring = t.text("providers-keyring-entry");
    let show_key_fields = {
        let auth = auth.downgrade();
        let source = source.downgrade();
        let credentials = credentials.downgrade();
        let env_file = env_file.downgrade();
        let key = key.downgrade();
        move || {
            let (Some(auth), Some(source), Some(credentials), Some(env_file), Some(key)) = (
                auth.upgrade(),
                source.upgrade(),
                credentials.upgrade(),
                env_file.upgrade(),
                key.upgrade(),
            ) else {
                return;
            };
            let use_env = source.selected() == 0;
            credentials.set_visible(auth.selected() != 2);
            env_file.set_visible(use_env);
            key.set_title(if use_env { &label_env } else { &label_keyring });
        }
    };
    show_key_fields();
    let change_source = show_key_fields.clone();
    auth.connect_selected_notify(move |_| show_key_fields());
    source.connect_selected_notify(move |_| change_source());

    let strings = s.clone();
    let dialog = window.downgrade();
    let setup = parent.downgrade();
    let finish = move || {
        let dialog = dialog.clone();
        let setup = setup.clone();
        let on_saved = on_saved.clone();
        gtk4::glib::idle_add_local_once(move || {
            on_saved();
            if let Some(dialog) = dialog.upgrade() {
                dialog.close();
            }
            if close_parent {
                if let Some(setup) = setup.upgrade() {
                    setup.close();
                }
            }
        });
    };
    let dialog = window.downgrade();
    save.connect_clicked(move |save| {
        let profile_name = editing.borrow().clone();
        let id = preset.selected() as usize;
        let input_name = name.text();
        let name = input_name.trim();
        let base_url = url.text();
        let base_url = base_url.trim();
        let key_type = auth.selected() != 2;
        let env_source = key_type && source.selected() == 0;
        let key_ref = key.text();
        let key_ref = key_ref.trim();
        let file_ref = env_file.text();
        let file_ref = file_ref.trim();

        let primary_model = selected_model(&model_choices.primary);
        let fallback_models = model_choices.selected_fallbacks();
        let error = if name.is_empty() {
            Some(crate::i18n::t(strings.lang, "providers-provider-name-required"))
        } else if !valid_base_url(base_url) {
            Some(crate::i18n::t(strings.lang, "providers-invalid-provider-url"))
        } else if env_source && (file_ref.is_empty() || !valid_env_name(key_ref)) {
            Some(crate::i18n::t(strings.lang, "providers-env-reference-required"))
        } else if key_type && key_ref.is_empty() {
            Some(crate::i18n::t(strings.lang, "providers-keyring-reference-required"))
        } else if !fallback_models.is_empty() && primary_model.is_none() {
            Some(crate::i18n::t(strings.lang, "models-primary-model-required"))
        } else if fallback_models.iter().enumerate().any(|(index, id)| {
            primary_model.as_ref() == Some(id) || fallback_models[..index].contains(id)
        }) {
            Some(crate::i18n::t(strings.lang, "providers-fallback-must-differ"))
        } else {
            None
        };
        if let Some(error) = error {
            show_status(&status, &error, true);
            return;
        }
        let mut profile = cloud_profiles::CloudProfile {
            preset: presets[id].0.clone(),
            local_engine: false,
            name: name.into(),
            base_url: base_url.into(),
            api_format: FORMATS[format.selected() as usize].into(),
            authentication: AUTH[auth.selected() as usize].into(),
            key_source: key_type.then(|| SOURCES[source.selected() as usize].into()),
            env_file: env_source.then(|| file_ref.into()),
            key_reference: key_type.then(|| key_ref.into()),
            models: model_choices.manual_models(),
            primary_model,
            fallback_models,
            discover_models: discover.is_sensitive() && discover.is_active(),
            discovered_models: Vec::new(),
            message_sharing: SHARING[policy.selected() as usize].into(),
        };
        if let Some(entry) = providers
            .get(&profile.preset)
            .filter(|_| profile.preset == "openrouter" && profile.discover_models)
            .cloned()
        {
            show_status(&status, &crate::i18n::t(strings.lang, "models-loading-models"), false);
            save.set_sensitive(false);
            preset.set_sensitive(false);
            let status = status.clone();
            let model_choices = model_choices.clone();
            let save = save.clone();
            let preset = preset.clone();
            let strings = strings.clone();
            let path = path.clone();
            let editing = editing.clone();
            let dialog = dialog.clone();
            let finish = finish.clone();
            gtk4::glib::MainContext::default().spawn_local(async move {
                let outcome = provider_catalog::refresh_openrouter(&entry, &profile.base_url).await;
                if !dialog.upgrade().is_some_and(|window| window.is_visible()) {
                    return;
                }
                save.set_sensitive(true);
                preset.set_sensitive(true);
                if let Ok(models) = &outcome {
                    profile.discovered_models.clone_from(models);
                } else if let Some(path) = &path {
                    let current = settings::load_settings(path);
                    if let Some(saved) = current.cloud_profiles.into_iter().find(|saved| {
                        saved.name == profile_name.as_deref().unwrap_or(&profile.name)
                            && saved.preset == profile.preset
                            && saved.base_url == profile.base_url
                    }) {
                        profile.discovered_models = saved.discovered_models;
                    }
                }
                let cached = profile.discovered_models.clone();
                let saved_name = profile.name.clone();
                if save_profile(
                    path.as_ref(),
                    profile,
                    profile_name.as_deref(),
                    close_parent && outcome.is_ok(),
                )
                .is_err()
                {
                    show_status(&status, &crate::i18n::t(strings.lang, "providers-provider-save-failed"), true);
                    return;
                }
                *editing.borrow_mut() = Some(saved_name);
                if outcome.is_ok() {
                    finish();
                    return;
                }
                let chosen = selected_model(&model_choices.primary)
                    .into_iter()
                    .chain(model_choices.selected_fallbacks());
                model_choices.set_catalog(provider_catalog::merge_models(
                    entry.models.into_iter().chain(cached),
                    chosen,
                ));
                show_status(&status, &crate::i18n::t(strings.lang, "providers-cloud-catalog-fallback"), true);
            });
        } else if save_profile(
            path.as_ref(),
            profile,
            profile_name.as_deref(),
            close_parent,
        )
        .is_ok()
        {
            finish();
        } else {
            show_status(&status, &crate::i18n::t(strings.lang, "providers-provider-save-failed"), true);
        }
    });

    window.present();
}

fn show_status(status: &gtk4::Label, text: &str, is_error: bool) {
    status.set_label(text);
    if is_error {
        status.add_css_class("error");
    } else {
        status.remove_css_class("error");
    }
    status.set_visible(true);
}

struct ModelChoices {
    primary: adw::ComboRow,
    fallback_group: adw::PreferencesGroup,
    fallback_rows: RefCell<Vec<adw::ComboRow>>,
    fallback_title: &'static str,
    remove_fallback_label: &'static str,
    drag_fallback_label: &'static str,
    first_label: &'static str,
    catalog: RefCell<Vec<String>>,
    entries: RefCell<Vec<adw::EntryRow>>,
}

impl ModelChoices {
    fn set_catalog(&self, models: Vec<String>) {
        *self.catalog.borrow_mut() = models;
        self.refresh();
    }

    fn manual_models(&self) -> Vec<String> {
        provider_catalog::merge_models(
            self.entries
                .borrow()
                .iter()
                .map(|row| row.text().trim().to_owned()),
            [],
        )
    }

    fn selected_fallbacks(&self) -> Vec<String> {
        self.fallback_rows
            .borrow()
            .iter()
            .filter_map(selected_model)
            .collect()
    }

    fn clear_fallbacks(&self) {
        for row in self.fallback_rows.borrow_mut().drain(..) {
            self.fallback_group.remove(&row);
        }
    }

    fn add_fallback(self: &Rc<Self>, model: Option<&str>) {
        let row = combo(
            &self.fallback_group,
            self.fallback_title,
            &[self.first_label],
        );
        row.set_enable_search(true);
        self.fallback_rows.borrow_mut().push(row.clone());
        self.renumber_fallbacks();
        self.refresh();
        set_model_choice(&row, model);

        let handle = gtk4::Image::from_icon_name("list-drag-handle-symbolic");
        handle.set_tooltip_text(Some(self.drag_fallback_label));
        handle.set_cursor_from_name(Some("grab"));
        row.add_prefix(&handle);

        let drag = gtk4::DragSource::builder()
            .actions(gtk4::gdk::DragAction::MOVE)
            .build();
        let source_row = row.downgrade();
        drag.connect_prepare(move |_, _, _| {
            source_row
                .upgrade()
                .map(|row| gtk4::gdk::ContentProvider::for_value(&row.to_value()))
        });
        let source_row = row.downgrade();
        drag.connect_drag_begin(move |drag, _| {
            if let Some(row) = source_row.upgrade() {
                let preview = gtk4::WidgetPaintable::new(Some(&row));
                drag.set_icon(Some(&preview), 12, 12);
            }
        });
        handle.add_controller(drag);

        let drop = gtk4::DropTarget::new(adw::ComboRow::static_type(), gtk4::gdk::DragAction::MOVE);
        let target_row = row.downgrade();
        let choices = Rc::downgrade(self);
        drop.connect_drop(move |_, value, _, y| {
            let (Ok(source), Some(target), Some(choices)) = (
                value.get::<adw::ComboRow>(),
                target_row.upgrade(),
                choices.upgrade(),
            ) else {
                return false;
            };
            let after = y > f64::from(target.height()) / 2.0;
            choices.move_fallback(&source, &target, after)
        });
        row.add_controller(drop);

        let remove = gtk4::Button::builder()
            .icon_name("user-trash-symbolic")
            .tooltip_text(self.remove_fallback_label)
            .valign(gtk4::Align::Center)
            .css_classes(["flat"])
            .build();
        remove.update_property(&[gtk4::accessible::Property::Label(
            self.remove_fallback_label,
        )]);
        row.add_suffix(&remove);
        let row = row.downgrade();
        let choices = Rc::downgrade(self);
        remove.connect_clicked(move |_| {
            if let (Some(row), Some(choices)) = (row.upgrade(), choices.upgrade()) {
                choices
                    .fallback_rows
                    .borrow_mut()
                    .retain(|item| item != &row);
                choices.fallback_group.remove(&row);
                choices.renumber_fallbacks();
            }
        });
    }

    fn move_fallback(&self, source: &adw::ComboRow, target: &adw::ComboRow, after: bool) -> bool {
        let rows = self.fallback_rows.borrow();
        let (Some(from), Some(to)) = (
            rows.iter().position(|row| row == source),
            rows.iter().position(|row| row == target),
        ) else {
            return false;
        };

        // Move the model selections between the numbered slots without rebuilding the rows.
        let boundary = to + usize::from(after);
        let insertion = boundary - usize::from(from < boundary);
        if insertion != from {
            let mut selected: Vec<_> = rows.iter().map(selected_model).collect();
            let moved = selected.remove(from);
            selected.insert(insertion, moved);
            for (row, model) in rows.iter().zip(selected) {
                set_model_choice(row, model.as_deref());
            }
        }
        true
    }

    fn renumber_fallbacks(&self) {
        for (index, row) in self.fallback_rows.borrow().iter().enumerate() {
            row.set_title(&format!("{} {}", self.fallback_title, index + 1));
        }
    }

    fn refresh(&self) {
        let models =
            provider_catalog::merge_models(self.manual_models(), self.catalog.borrow().clone());
        let labels: Vec<_> = std::iter::once(self.first_label)
            .chain(models.iter().map(String::as_str))
            .collect();
        let items = gtk4::StringList::new(&labels);
        let fallbacks = self.fallback_rows.borrow();
        for row in std::iter::once(&self.primary).chain(fallbacks.iter()) {
            let selected = selected_model(row);
            row.set_model(Some(&items));
            set_model_choice(row, selected.as_deref());
        }
    }
}

fn selected_model(row: &adw::ComboRow) -> Option<String> {
    if row.selected() == 0 {
        return None;
    }
    row.selected_item()
        .and_downcast::<gtk4::StringObject>()
        .map(|item| item.string().to_string())
}

fn set_model_choice(row: &adw::ComboRow, model: Option<&str>) {
    let list = row.model().and_downcast::<gtk4::StringList>();
    let index = list.zip(model).and_then(|(list, model)| {
        (1..list.n_items()).find(|index| list.string(*index).is_some_and(|id| id == model))
    });
    row.set_selected(index.unwrap_or(0));
}

fn entry(group: &adw::PreferencesGroup, title: &str) -> adw::EntryRow {
    let row = adw::EntryRow::builder().title(title).build();
    group.add(&row);
    row
}

fn select_id(row: &adw::ComboRow, ids: &[&str], id: &str) {
    if let Some(index) = ids.iter().position(|candidate| *candidate == id) {
        row.set_selected(index as u32);
    }
}

fn add_model(group: &adw::PreferencesGroup, choices: &Rc<ModelChoices>, s: &Strings, value: &str) {
    let t = crate::i18n::I18n::new(s.lang);
    let row = entry(group, &t.text("models-model-id"));
    row.set_text(value);
    choices.entries.borrow_mut().push(row.clone());
    choices.refresh();
    let choices_ref = Rc::downgrade(choices);
    row.connect_changed(move |_| {
        if let Some(choices) = choices_ref.upgrade() {
            choices.refresh();
        }
    });
    let remove = gtk4::Button::builder()
        .icon_name("user-trash-symbolic")
        .tooltip_text(&t.text("models-remove-model"))
        .valign(gtk4::Align::Center)
        .css_classes(["flat"])
        .build();
    row.add_suffix(&remove);
    let group = group.downgrade();
    let row = row.downgrade();
    let choices = Rc::downgrade(choices);
    remove.connect_clicked(move |_| {
        if let (Some(group), Some(row), Some(choices)) =
            (group.upgrade(), row.upgrade(), choices.upgrade())
        {
            choices.entries.borrow_mut().retain(|entry| entry != &row);
            group.remove(&row);
            choices.refresh();
        }
    });
}

fn valid_base_url(value: &str) -> bool {
    gtk4::glib::Uri::parse(value, gtk4::glib::UriFlags::NONE).is_ok_and(|uri| {
        matches!(uri.scheme().as_str(), "http" | "https")
            && uri.host().is_some_and(|host| !host.is_empty())
            && uri.userinfo().is_none()
            && uri.query().is_none()
            && uri.fragment().is_none()
    })
}

fn valid_env_name(value: &str) -> bool {
    let mut chars = value.chars();
    chars
        .next()
        .is_some_and(|c| c == '_' || c.is_ascii_alphabetic())
        && chars.all(|c| c == '_' || c.is_ascii_alphanumeric())
}

fn save_profile(
    path: Option<&std::path::PathBuf>,
    profile: cloud_profiles::CloudProfile,
    original_name: Option<&str>,
    activate_new: bool,
) -> std::io::Result<()> {
    let path = path.ok_or_else(|| std::io::Error::other("Settings file path unavailable"))?;
    let mut current = settings::load_settings(path);
    cloud_profiles::update_profile(
        &mut current.cloud_profiles,
        &mut current.active_provider_profile,
        profile,
        original_name,
        activate_new,
    )?;
    settings::save_settings(path, &current)
}
