use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;
use std::cell::RefCell;
use std::rc::Rc;

use crate::services::{cloud_profiles, settings};
use crate::ui::strings::Strings;

const PRESETS: [(&str, &str, bool); 11] = [
    ("custom", "Custom Provider", false),
    ("ollama_cloud", "Ollama Cloud", true),
    ("openrouter", "OpenRouter", true),
    ("groq", "Groq", true),
    ("openai", "OpenAI", true),
    ("anthropic", "Claude", true),
    ("gemini", "Gemini", true),
    ("mistral", "Mistral AI", true),
    ("deepseek", "DeepSeek", true),
    ("nvidia", "NVIDIA NIM", true),
    ("cloudflare", "Cloudflare Workers AI", false),
];

const FORMATS: [&str; 4] = ["openai_compatible", "anthropic", "gemini", "ollama"];
const AUTH: [&str; 3] = ["bearer_token", "api_key", "none"];
const SOURCES: [&str; 2] = ["env_file", "keyring"];
const SHARING: [&str; 2] = ["ask_each_chat", "allow_all_chats"];

pub fn present(parent: &adw::Window, s: &Strings) {
    let path = settings::default_settings_file();
    let saved = path
        .as_ref()
        .and_then(|path| settings::load_settings(path).cloud_profiles.pop());
    let window = adw::Window::builder()
        .title(s.custom_provider_title)
        .default_width(620)
        .default_height(720)
        .modal(true)
        .transient_for(parent)
        .destroy_with_parent(true)
        .build();
    let toolbar = adw::ToolbarView::new();
    toolbar.add_top_bar(&adw::HeaderBar::new());
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 18);
    page.set_margin_start(20);
    page.set_margin_end(20);
    page.set_margin_top(16);
    page.set_margin_bottom(20);
    let scroller = gtk4::ScrolledWindow::builder()
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&page)
        .build();
    toolbar.set_content(Some(&scroller));
    window.set_content(Some(&toolbar));

    page.append(
        &gtk4::Label::builder()
            .label(s.custom_provider_description)
            .xalign(0.0)
            .wrap(true)
            .css_classes(["dim-label"])
            .build(),
    );

    let connection = group(&page, s.connection_group);
    let mut preset_names = PRESETS.map(|(_, name, _)| name);
    preset_names[0] = s.custom_provider_option;
    let preset = combo(&connection, s.provider_field, &preset_names);
    preset.set_use_markup(true);
    preset.set_title(&format!(
        "<b>{}</b>",
        gtk4::glib::markup_escape_text(s.provider_field)
    ));
    let name = entry(&connection, s.provider_name);
    let url = entry(&connection, "Base URL");

    let compatibility = group(&page, s.api_compatibility);
    let format = combo(
        &compatibility,
        s.api_format,
        &[
            "OpenAI-compatible",
            "Anthropic Messages",
            "Gemini",
            "Ollama",
        ],
    );
    let auth = combo(
        &compatibility,
        s.authentication,
        &["Bearer Token", "API Token", s.no_authentication],
    );

    let credentials = group(&page, s.api_key_group);
    let source = combo(&credentials, s.key_source, &[s.env_file, s.keyring]);
    let env_file = entry(&credentials, s.env_file_path);
    let key = entry(&credentials, s.env_key_name);

    let models = group(&page, s.models);
    let add = gtk4::Button::with_label(s.add_model);
    add.set_valign(gtk4::Align::Center);
    models.set_header_suffix(Some(&add));
    let model_entries = Rc::new(RefCell::new(Vec::new()));
    let models_ref = models.downgrade();
    let entries_ref = Rc::downgrade(&model_entries);
    let strings = s.clone();
    add.connect_clicked(move |_| {
        if let (Some(models), Some(entries)) = (models_ref.upgrade(), entries_ref.upgrade()) {
            add_model(&models, &entries, &strings, "");
        }
    });
    let discover_group = group(&page, "");
    let discover = adw::SwitchRow::builder().title(s.discover_models).build();
    discover_group.add(&discover);

    let sharing = group(&page, s.sharing_permissions);
    sharing.set_description(Some(s.sharing_warning));
    let policy = combo(
        &sharing,
        s.message_sharing,
        &[s.ask_each_chat, s.allow_all_chats],
    );

    let status = gtk4::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .visible(false)
        .build();
    page.append(&status);
    let save = gtk4::Button::with_label(s.save_and_connect);
    save.add_css_class("suggested-action");
    page.append(&save);
    let cancel = gtk4::Button::with_label(s.cancel);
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
    let refresh_preset = move |preset: &adw::ComboRow| {
        let index = preset.selected() as usize;
        let supports_catalog = PRESETS[index].2;
        catalog.set_sensitive(supports_catalog || index == 0);
        catalog.set_active(supports_catalog);
        format_choice.set_selected(match PRESETS[index].0 {
            "anthropic" => 1,
            "gemini" => 2,
            "ollama_cloud" => 3,
            _ => 0,
        });
        auth_choice.set_selected(u32::from(matches!(
            PRESETS[index].0,
            "anthropic" | "gemini"
        )));
    };
    if let Some(saved) = saved {
        if let Some(index) = PRESETS.iter().position(|(id, _, _)| *id == saved.preset) {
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
        for model in saved.models {
            add_model(&models, &model_entries, s, &model);
        }
        discover.set_active(discover.is_sensitive() && saved.discover_models);
        select_id(&policy, &SHARING, &saved.message_sharing);
    } else {
        refresh_preset(&preset);
    }
    preset.connect_selected_notify(move |preset| refresh_preset(preset));

    let labels = (s.env_key_name, s.keyring_entry);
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
            key.set_title(if use_env { labels.0 } else { labels.1 });
        }
    };
    show_key_fields();
    let change_source = show_key_fields.clone();
    auth.connect_selected_notify(move |_| show_key_fields());
    source.connect_selected_notify(move |_| change_source());

    let strings = s.clone();
    save.connect_clicked(move |_| {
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

        let error = if name.is_empty() {
            Some(strings.provider_name_required)
        } else if !valid_base_url(base_url) {
            Some(strings.invalid_provider_url)
        } else if env_source && (file_ref.is_empty() || !valid_env_name(key_ref)) {
            Some(strings.env_reference_required)
        } else if key_type && key_ref.is_empty() {
            Some(strings.keyring_reference_required)
        } else {
            None
        };
        let result = if let Some(error) = error {
            Err(error.to_owned())
        } else {
            let mut selected_models = Vec::new();
            for entry in model_entries.borrow().iter() {
                let model = entry.text().trim().to_owned();
                if !model.is_empty() && !selected_models.contains(&model) {
                    selected_models.push(model);
                }
            }
            let profile = cloud_profiles::CloudProfile {
                preset: PRESETS[id].0.into(),
                name: name.into(),
                base_url: base_url.into(),
                api_format: FORMATS[format.selected() as usize].into(),
                authentication: AUTH[auth.selected() as usize].into(),
                key_source: key_type.then(|| SOURCES[source.selected() as usize].into()),
                env_file: env_source.then(|| file_ref.into()),
                key_reference: key_type.then(|| key_ref.into()),
                models: selected_models,
                discover_models: discover.is_sensitive() && discover.is_active(),
                message_sharing: SHARING[policy.selected() as usize].into(),
            };
            save_profile(path.as_ref(), profile)
                .map_err(|_| strings.provider_save_failed.to_owned())
        };
        let (text, is_error) = match result {
            Ok(()) => (strings.cloud_profile_saved.to_owned(), false),
            Err(err) => (err, true),
        };
        status.set_label(&text);
        if is_error {
            status.add_css_class("error");
        } else {
            status.remove_css_class("error");
        }
        status.set_visible(true);
    });

    window.present();
}

fn group(page: &gtk4::Box, title: &str) -> adw::PreferencesGroup {
    let group = adw::PreferencesGroup::builder().title(title).build();
    page.append(&group);
    group
}

fn combo(group: &adw::PreferencesGroup, title: &str, choices: &[&str]) -> adw::ComboRow {
    let row = adw::ComboRow::builder()
        .title(title)
        .model(&gtk4::StringList::new(choices))
        .build();
    group.add(&row);
    row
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

fn add_model(
    group: &adw::PreferencesGroup,
    entries: &Rc<RefCell<Vec<adw::EntryRow>>>,
    s: &Strings,
    value: &str,
) {
    let row = entry(group, s.model_id);
    row.set_text(value);
    entries.borrow_mut().push(row.clone());
    let remove = gtk4::Button::builder()
        .icon_name("user-trash-symbolic")
        .tooltip_text(s.remove_model)
        .valign(gtk4::Align::Center)
        .css_classes(["flat"])
        .build();
    row.add_suffix(&remove);
    let group = group.downgrade();
    let row = row.downgrade();
    let entries = Rc::downgrade(entries);
    remove.connect_clicked(move |_| {
        if let (Some(group), Some(row), Some(entries)) =
            (group.upgrade(), row.upgrade(), entries.upgrade())
        {
            entries.borrow_mut().retain(|entry| entry != &row);
            group.remove(&row);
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
) -> std::io::Result<()> {
    let path = path.ok_or_else(|| std::io::Error::other("Settings file path unavailable"))?;
    let mut current = settings::load_settings(path);
    cloud_profiles::save_profile(&mut current.cloud_profiles, profile);
    settings::save_settings(path, &current)
}
