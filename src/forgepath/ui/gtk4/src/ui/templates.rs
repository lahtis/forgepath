use std::cell::RefCell;
use std::path::{Path, PathBuf};
use std::rc::Rc;

use gtk4::{glib, prelude::*};
use serde::Deserialize;

use crate::services::{
    router_drafts, router_graph,
    runner::forgepath_json,
    templates::{self, BUILTIN_CLOUDFLARE_ERROR_ID, BUILTIN_ERROR_ID, BUILTIN_MISTRAL_ERROR_ID},
};

pub fn choose_toml(
    parent: Option<&gtk4::Window>,
    title: &str,
    action: gtk4::FileChooserAction,
    filename: Option<&str>,
    selected: impl Fn(PathBuf) + 'static,
) {
    let accept = if action == gtk4::FileChooserAction::Save {
        "Export"
    } else {
        "Open"
    };
    let chooser = gtk4::FileChooserDialog::new(
        Some(title),
        parent,
        action,
        &[
            ("Cancel", gtk4::ResponseType::Cancel),
            (accept, gtk4::ResponseType::Accept),
        ],
    );
    let filter = gtk4::FileFilter::new();
    filter.set_name(Some("TOML files"));
    filter.add_pattern("*.toml");
    chooser.add_filter(&filter);
    if let Some(filename) = filename {
        chooser.set_current_name(filename);
    }
    chooser.set_modal(true);
    chooser.connect_response(move |chooser, response| {
        if response == gtk4::ResponseType::Accept {
            if let Some(path) = chooser.file().and_then(|file| file.path()) {
                selected(path);
            }
        }
        chooser.close();
    });
    chooser.show();
}

pub(crate) fn egui_button(
    lang: crate::i18n::Lang,
    status: &gtk4::Label,
    selected_path: impl Fn() -> Option<PathBuf> + 'static,
) -> gtk4::Button {
    use crate::{i18n::{t, tf}, services::settings};
    use std::ffi::OsStr;

    let button = gtk4::Button::with_label(&t(lang, "ui-error-open-egui"));
    button.set_widget_name("open-error-in-egui");
    button.set_tooltip_text(Some(&t(lang, "ui-error-open-egui-hint")));
    let status = status.clone();
    button.connect_clicked(move |_| {
        let Some(path) = selected_path() else {
            status.set_text(&t(lang, "ui-error-open-egui-hint"));
            return;
        };
        let Some((settings_file, executable)) = settings::default_settings_file().and_then(|file| {
            let path = settings::load_settings(&file).egui_bin.filter(|path| !path.trim().is_empty())?;
            Some((file, path))
        }) else {
            status.set_text(&t(lang, "ui-error-egui-path-unset"));
            return;
        };
        if !path.is_file() {
            status.set_text(&tf(lang, "ui-error-egui-file-missing", &[("path", &path.display().to_string())]));
            return;
        }
        let executable = if let Some(rest) = executable.strip_prefix("~/") {
            dirs::home_dir().map(|home| home.join(rest))
        } else {
            settings_file.parent().map(|dir| dir.join(&executable))
        };
        let Some(executable) = executable else {
            status.set_text(&t(lang, "ui-error-egui-path-unset"));
            return;
        };
        let result = gtk4::gio::Subprocess::newv(
            &[executable.as_os_str(), OsStr::new("--"), path.as_os_str()],
            gtk4::gio::SubprocessFlags::NONE,
        );
        match result {
            Ok(_) => status.set_text(""),
            Err(error) => status.set_text(&tf(lang, "ui-error-egui-start-failed", &[("error", &error.to_string())])),
        }
    });
    button
}

pub fn select_error_template(combo: &gtk4::ComboBoxText, reference: &str) {
    if !combo.set_active_id(Some(reference)) {
        combo.append(Some(reference), reference);
        combo.set_active_id(Some(reference));
    }
}

pub fn refresh_error_templates(combo: &gtk4::ComboBoxText, include_none: bool, project: &Path) {
    let selected = combo.active_id();
    combo.remove_all();
    if include_none {
        combo.append(Some(""), "No error template");
    }
    combo.append(Some(BUILTIN_ERROR_ID), "OpenAI-compatible (built-in)");
    combo.append(Some(BUILTIN_MISTRAL_ERROR_ID), "Mistral (built-in)");
    combo.append(Some(BUILTIN_CLOUDFLARE_ERROR_ID), "Cloudflare Workers AI (built-in)");
    for path in templates::error_template_files(project) {
        if let (Some(id), Some(name)) = (
            path.to_str(),
            path.file_name().and_then(|name| name.to_str()),
        ) {
            combo.append(Some(id), name);
        }
    }
    if let Some(id) = selected {
        select_error_template(combo, &id);
    } else {
        if !combo.set_active_id(Some(BUILTIN_ERROR_ID)) {
            combo.set_active(Some(0));
        }
    }
}

pub fn import_provider(path: &Path) -> Result<PathBuf, String> {
    let raw = std::fs::read_to_string(path).map_err(|error| error.to_string())?;
    let profile = raw
        .parse::<toml::Value>()
        .map_err(|error| error.to_string())?;
    let id = templates::provider_template_id(&profile)?;
    let dir = router_drafts::ui_drafts_dir().ok_or("Configuration directory is unavailable")?;
    std::fs::create_dir_all(&dir).map_err(|error| error.to_string())?;
    let target = dir.join(format!("{id}.toml"));
    templates::write_new(&target, &raw)?;
    Ok(target)
}

pub async fn import_error(path: &Path) -> Result<PathBuf, String> {
    let raw = std::fs::read_to_string(path).map_err(|error| error.to_string())?;
    let rules = templates::parse_error_template(&raw)?;
    router_graph::simulate_error_rules(
        &rules,
        &router_graph::SimInput {
            status: None,
            provider: None,
            body_code: String::new(),
            text: String::new(),
        },
    )
    .await?;
    let dir = templates::error_templates_dir().ok_or("Configuration directory is unavailable")?;
    std::fs::create_dir_all(&dir).map_err(|error| error.to_string())?;
    let filename = path
        .file_name()
        .ok_or("Expected a named error template file")?;
    if !path.extension().is_some_and(|ext| ext == "toml") {
        return Err("The error template filename must end in .toml".into());
    }
    let target = dir.join(filename);
    templates::write_new(&target, &raw)?;
    Ok(target)
}

#[derive(Deserialize)]
struct RouterPreview {
    source: String,
    fingerprint: String,
    providers: serde_json::Value,
    roles: serde_json::Value,
    template: serde_json::Value,
    path: Option<String>,
}

fn entry_row(form: &gtk4::Box, label: &str, value: &str, placeholder: &str) -> gtk4::Entry {
    let label = gtk4::Label::builder().label(label).xalign(0.0).build();
    let entry = gtk4::Entry::builder()
        .text(value)
        .placeholder_text(placeholder)
        .hexpand(true)
        .build();
    label.set_mnemonic_widget(Some(&entry));
    form.append(&label);
    form.append(&entry);
    entry
}

pub fn show_router_setup(parent: Option<&gtk4::Window>, profile: toml::Value, repo: &str) {
    let provider = profile.get("provider");
    let field = |key| {
        provider
            .and_then(|table| table.get(key))
            .and_then(toml::Value::as_str)
            .unwrap_or("")
    };
    let model_list: Vec<_> = provider
        .and_then(|table| table.get("models"))
        .and_then(toml::Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(toml::Value::as_str)
        .collect();
    let default_model = [field("model"), field("example_model")]
        .into_iter()
        .find(|value| !value.is_empty())
        .or_else(|| model_list.first().copied())
        .unwrap_or("");

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    content.append(&libadwaita::HeaderBar::new());
    let form = gtk4::Box::builder()
        .orientation(gtk4::Orientation::Vertical)
        .spacing(8)
        .margin_top(12)
        .margin_bottom(12)
        .margin_start(16)
        .margin_end(16)
        .build();
    content.append(&form);
    let config = entry_row(
        &form,
        "Base configuration",
        "",
        "Use the active project's configuration",
    );
    let browse_config = gtk4::Button::with_label("Choose base configuration…");
    browse_config.set_halign(gtk4::Align::Start);
    {
        let config = config.clone();
        browse_config.connect_clicked(move |button| {
            let parent = button.root().and_downcast::<gtk4::Window>();
            let config = config.clone();
            choose_toml(
                parent.as_ref(),
                "Choose base configuration",
                gtk4::FileChooserAction::Open,
                None,
                move |path| config.set_text(&path.to_string_lossy()),
            );
        });
    }
    form.append(&browse_config);
    let base_url = entry_row(
        &form,
        "API base URL",
        field("base_url"),
        "https://provider.example/v1",
    );
    let key_env = entry_row(
        &form,
        "API key environment variable",
        field("api_key_env"),
        "Environment variable name",
    );
    let models = entry_row(
        &form,
        "Model IDs",
        default_model,
        "Separate multiple models with commas",
    );
    if !model_list.is_empty() {
        let available = gtk4::Label::builder()
            .label(format!("From the template: {}", model_list.join(", ")))
            .xalign(0.0)
            .wrap(true)
            .selectable(true)
            .build();
        form.append(&available);
        let use_models = gtk4::Button::with_label("Use all listed models");
        use_models.set_halign(gtk4::Align::Start);
        let all_models = model_list.join(", ");
        let models = models.clone();
        use_models.connect_clicked(move |_| models.set_text(&all_models));
        form.append(&use_models);
    }
    let roles = entry_row(
        &form,
        "Existing roles",
        "planner,coder,reviewer,tester",
        "Separate multiple roles with commas",
    );
    let account_tier = crate::ui::combo_box_text();
    if let Some(tiers) = provider
        .and_then(|table| table.get("tiers"))
        .and_then(toml::Value::as_table)
        .filter(|tiers| !tiers.is_empty())
    {
        account_tier.append(Some(""), "Select an account tier");
        for (id, label) in tiers {
            if let Some(label) = label.as_str() {
                account_tier.append(Some(id), &format!("{label} ({id})"));
            }
        }
        account_tier.set_active(Some(0));
        form.append(&gtk4::Label::builder().label("Account tier").xalign(0.0).build());
        form.append(&account_tier);
    }
    let error_template = crate::ui::combo_box_text();
    refresh_error_templates(&error_template, true, Path::new(repo));
    if let Some(reference) = router_drafts::error_template_reference(&profile) {
        select_error_template(&error_template, reference);
    }
    form.append(
        &gtk4::Label::builder()
            .label("Error template")
            .xalign(0.0)
            .build(),
    );
    form.append(&error_template);

    let buttons = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let preview_btn = gtk4::Button::with_label("Preview");
    let write_btn = gtk4::Button::with_label("Write test configuration");
    write_btn.set_sensitive(false);
    buttons.append(&preview_btn);
    buttons.append(&write_btn);
    form.append(&buttons);
    let status = gtk4::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .selectable(true)
        .build();
    form.append(&status);
    let output = gtk4::TextView::builder()
        .monospace(true)
        .editable(false)
        .cursor_visible(false)
        .wrap_mode(gtk4::WrapMode::WordChar)
        .build();
    form.append(
        &gtk4::ScrolledWindow::builder()
            .vexpand(true)
            .min_content_height(180)
            .child(&output)
            .build(),
    );

    let pending = Rc::new(RefCell::new(None::<serde_json::Value>));
    for field in [&config, &base_url, &key_env, &models, &roles] {
        let pending = pending.clone();
        let write_btn = write_btn.clone();
        field.connect_changed(move |_| {
            pending.borrow_mut().take();
            write_btn.set_sensitive(false);
        });
    }
    for selector in [&error_template, &account_tier] {
        let pending = pending.clone();
        let write_btn = write_btn.clone();
        selector.connect_changed(move |_| {
            pending.borrow_mut().take();
            write_btn.set_sensitive(false);
        });
    }
    {
        let pending = pending.clone();
        let write_btn = write_btn.clone();
        let status = status.clone();
        let output = output.clone();
        let repo = repo.to_owned();
        let form = form.clone();
        preview_btn.connect_clicked(move |button| {
            let Some(profile) = serde_json::to_value(&profile).ok() else {
                status.set_label("Cannot serialize the provider template");
                return;
            };
            let split = |entry: &gtk4::Entry| {
                entry
                    .text()
                    .split(',')
                    .map(str::trim)
                    .filter(|value| !value.is_empty())
                    .map(str::to_owned)
                    .collect::<Vec<_>>()
            };
            let chosen_config = config.text().trim().to_owned();
            let request = serde_json::json!({
                "repo": repo,
                "config": (!chosen_config.is_empty()).then_some(chosen_config),
                "profile": profile,
                "base_url": base_url.text().trim(),
                "api_key_env": key_env.text().trim(),
                "models": split(&models),
                "roles": split(&roles),
                "tier": account_tier.active_id().map(|value| value.to_string()),
                "error_template": error_template.active_id().map(|value| value.to_string()),
            });
            pending.replace(None);
            write_btn.set_sensitive(false);
            button.set_sensitive(false);
            form.set_sensitive(false);
            output.buffer().set_text("");
            status.set_label("Preparing preview…");
            let (button, form, write_btn, pending, status, output) = (
                button.clone(),
                form.clone(),
                write_btn.clone(),
                pending.clone(),
                status.clone(),
                output.clone(),
            );
            glib::MainContext::default().spawn_local(async move {
                let result = forgepath_json::<RouterPreview>("routers", "prepare", &request).await;
                form.set_sensitive(true);
                button.set_sensitive(true);
                match result {
                    Ok(preview) => {
                        let changes = serde_json::json!({
                            "providers": preview.providers,
                            "roles": preview.roles,
                            "router_template": preview.template,
                        });
                        output
                            .buffer()
                            .set_text(&serde_json::to_string_pretty(&changes).unwrap_or_default());
                        status.set_label(&format!("Base configuration: {}", preview.source));
                        let mut confirmed = request;
                        confirmed["confirm"] = preview.fingerprint.into();
                        pending.replace(Some(confirmed));
                        write_btn.set_sensitive(true);
                    }
                    Err(error) => status.set_label(&error),
                }
            });
        });
    }
    write_btn.connect_clicked(move |button| {
        let Some(request) = pending.borrow_mut().take() else {
            return;
        };
        button.set_sensitive(false);
        preview_btn.set_sensitive(false);
        status.set_label("Writing test configuration…");
        let preview_btn = preview_btn.clone();
        let status = status.clone();
        glib::MainContext::default().spawn_local(async move {
            let result = forgepath_json::<RouterPreview>("routers", "prepare", &request).await;
            preview_btn.set_sensitive(true);
            match result {
                Ok(RouterPreview {
                    path: Some(path), ..
                }) => status.set_label(&format!(
                    "Test configuration: {path}\nSelect this file with --config for a test run."
                )),
                Ok(_) => status.set_label("Forgepath returned no test configuration path"),
                Err(error) => status.set_label(&error),
            }
        });
    });

    let window = libadwaita::Window::builder()
        .title("Prepare router template")
        .modal(parent.is_some())
        .default_width(740)
        .default_height(720)
        .content(&content)
        .build();
    if let Some(parent) = parent {
        window.set_transient_for(Some(parent));
    }
    window.present();
}
