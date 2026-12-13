use std::{collections::BTreeMap, path::Path};

use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::{
        project_settings::{self, ProviderMode, ProviderRole},
        router_drafts, settings,
    },
};

pub fn append_choices(
    page: &gtk4::Box,
    project: &str,
    saved: &project_settings::ProjectUiSettings,
    lang: Lang,
) -> impl Fn(&mut project_settings::ProjectUiSettings) {
    let t = i18n::I18n::new(lang);
    page.append(
        &gtk4::Label::builder()
            .label(t.text("ui-project-settings-roles-tab"))
            .xalign(0.0)
            .css_classes(["heading"])
            .build(),
    );
    page.append(
        &gtk4::Label::builder()
            .label(t.text("ui-project-cloud-mode-hint"))
            .xalign(0.0)
            .wrap(true)
            .build(),
    );

    let providers = catalog_providers(project);
    let categories = gtk4::Box::new(gtk4::Orientation::Horizontal, 0);
    categories.add_css_class("linked");
    let local_button = gtk4::ToggleButton::with_label(&t.text("ui-project-provider-local"));
    let cloud_button = gtk4::ToggleButton::with_label(&t.text("ui-project-provider-cloud"));
    cloud_button.set_group(Some(&local_button));
    cloud_button.set_active(true);
    categories.append(&local_button);
    categories.append(&cloud_button);
    page.append(&categories);

    let search = gtk4::SearchEntry::new();
    let selected_only = gtk4::CheckButton::with_label(&t.text("ui-project-provider-selected-only"));
    search.set_hexpand(true);
    selected_only.set_halign(gtk4::Align::End);
    page.append(&search);
    page.append(&selected_only);
    let list = gtk4::ListBox::new();
    list.set_selection_mode(gtk4::SelectionMode::None);
    list.set_placeholder(Some(&gtk4::Label::new(Some(
        &t.text("ui-router-source-empty"),
    ))));
    page.append(
        &gtk4::ScrolledWindow::builder()
            .vexpand(true)
            .min_content_height(180)
            .child(&list)
            .build(),
    );
    let options = [
        "ui-project-cloud-off",
        "ui-project-cloud-normal",
        "ui-project-cloud-node",
    ]
    .map(|key| t.text(key));
    let selectors = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
    let append_row = {
        let list = list.clone();
        let saved = saved.clone();
        let selectors = selectors.clone();
        move |id: String,
              label: String,
              local: bool,
              instance: Option<project_settings::LocalInstance>| {
            let t = i18n::I18n::new(lang);
            let row = adw::ActionRow::builder()
                .title(gtk4::glib::markup_escape_text(&label))
                .build();
            let mode = gtk4::DropDown::from_strings(&options.each_ref().map(String::as_str));
            mode.set_valign(gtk4::Align::Center);
            mode.update_property(&[gtk4::accessible::Property::Label(&label)]);
            mode.set_selected(match saved.provider_modes.get(&id) {
                Some(ProviderMode::Normal) => 1,
                Some(ProviderMode::Node) => 2,
                None => 0,
            });
            row.set_widget_name(if local { "local" } else { "cloud" });
            let role = gtk4::DropDown::from_strings(&ProviderRole::ALL.map(ProviderRole::label));
            role.set_valign(gtk4::Align::Center);
            role.update_property(&[gtk4::accessible::Property::Label(
                &t.text("ui-project-provider-role"),
            )]);
            let current_role = saved.provider_roles.get(&id).copied().unwrap_or_default();
            role.set_selected(
                ProviderRole::ALL
                    .iter()
                    .position(|value| *value == current_role)
                    .unwrap_or(0) as u32,
            );
            role.set_sensitive(mode.selected() != 0);
            let weak_row = row.downgrade();
            let weak_list = list.downgrade();
            if mode.selected() != 0 {
                row.add_css_class("project-provider-selected");
            }
            mode.connect_selected_notify(move |mode| {
                if let Some(row) = weak_row.upgrade() {
                    if mode.selected() == 0 {
                        row.remove_css_class("project-provider-selected");
                    } else {
                        row.add_css_class("project-provider-selected");
                    }
                    if let Some(list) = weak_list.upgrade() {
                        list.invalidate_filter();
                    }
                }
            });
            let weak_role = role.downgrade();
            mode.connect_selected_notify(move |mode| {
                if let Some(role) = weak_role.upgrade() {
                    role.set_sensitive(mode.selected() != 0);
                }
            });
            let address = instance.as_ref().map(|instance| {
                let entry = gtk4::Entry::builder()
                    .text(&instance.address)
                    .placeholder_text(t.text("ui-project-local-instance-address"))
                    .width_chars(24)
                    .build();
                entry.update_property(&[gtk4::accessible::Property::Label(
                    &t.text("ui-project-local-instance-address"),
                )]);
                row.add_suffix(&entry);
                entry
            });
            row.add_suffix(&mode);
            row.add_suffix(&role);
            list.append(&row);
            selectors
                .borrow_mut()
                .push((id, label, mode, role, instance.zip(address)));
        }
    };
    for (id, (label, local, _)) in &providers {
        if saved.local_instances.contains_key(id) {
            continue;
        }
        append_row(id.clone(), label.clone(), *local, None);
    }
    for (id, instance) in &saved.local_instances {
        append_row(
            id.clone(),
            instance_label(instance),
            true,
            Some(instance.clone()),
        );
    }
    let refresh = {
        let list = list.downgrade();
        let search = search.downgrade();
        let local_button = local_button.downgrade();
        let selected_only = selected_only.downgrade();
        move || {
            let (Some(list), Some(search), Some(local_button)) =
                (list.upgrade(), search.upgrade(), local_button.upgrade())
            else {
                return;
            };
            let selected_only = selected_only
                .upgrade()
                .is_some_and(|button| button.is_active());
            let query = search.text().trim().to_lowercase();
            let category = if local_button.is_active() {
                "local"
            } else {
                "cloud"
            };
            list.set_filter_func(move |row| {
                row.widget_name() == category
                    && (!selected_only || row.has_css_class("project-provider-selected"))
                    && row
                        .downcast_ref::<adw::ActionRow>()
                        .is_some_and(|row| row.title().to_lowercase().contains(&query))
            });
        }
    };
    refresh();
    let refresh_search = refresh.clone();
    search.connect_search_changed(move |_| refresh_search());
    let refresh_category = refresh.clone();
    local_button.connect_toggled(move |_| refresh_category());
    selected_only.connect_toggled(move |_| refresh());
    page.append(&gtk4::Label::builder()
        .label(t.text("ui-project-planner-service-help"))
        .wrap(true)
        .xalign(0.0)
        .build());
    let direct = gtk4::ComboBoxText::new();
    direct.update_property(&[gtk4::accessible::Property::Label(
        &t.text("ui-project-direct-provider"),
    )]);
    page.append(
        &gtk4::Label::builder()
            .label(t.text("ui-project-direct-provider"))
            .xalign(0.0)
            .build(),
    );
    page.append(&direct);

    let backup = gtk4::ComboBoxText::new();
    let backup_label = t.text("ui-project-planner-backup");
    backup.update_property(&[gtk4::accessible::Property::Label(&backup_label)]);
    page.append(
        &gtk4::Label::builder()
            .label(&backup_label)
            .xalign(0.0)
            .build(),
    );
    page.append(&backup);
    let refresh_backup = {
        let selectors = std::rc::Rc::downgrade(&selectors);
        let backup = backup.downgrade();
        let none = t.text("ui-project-planner-no-backup");
        move |primary: &str, previous: &str| {
            let (Some(selectors), Some(backup)) = (selectors.upgrade(), backup.upgrade()) else {
                return;
            };
            backup.remove_all();
            backup.append(Some(""), &none);
            for (id, label, mode, role, _) in selectors.borrow().iter() {
                if !primary.is_empty()
                    && id != primary
                    && mode.selected() == 1
                    && role.selected() == 0
                {
                    backup.append(Some(id), label);
                }
            }
            if !backup.set_active_id(Some(previous)) {
                backup.set_active(Some(0));
            }
            backup.set_sensitive(!primary.is_empty());
        }
    };
    let refresh_direct = {
        let selectors = std::rc::Rc::downgrade(&selectors);
        let direct = direct.downgrade();
        let fallback = t.text("ui-project-direct-default");
        let backup = backup.downgrade();
        let refresh_backup = refresh_backup.clone();
        move |previous: &str| {
            let (Some(selectors), Some(direct)) = (selectors.upgrade(), direct.upgrade()) else {
                return;
            };
            let previous_backup = backup
                .upgrade()
                .and_then(|picker| picker.active_id())
                .unwrap_or_default();
            direct.remove_all();
            direct.append(Some(""), &fallback);
            for (id, label, mode, role, _) in selectors.borrow().iter() {
                if mode.selected() == 1 && role.selected() == 0 {
                    direct.append(Some(id), label);
                }
            }
            if !direct.set_active_id(Some(previous)) {
                direct.set_active(Some(0));
            }
            refresh_backup(&direct.active_id().unwrap_or_default(), &previous_backup);
        }
    };
    refresh_direct(&saved.direct_provider);
    refresh_backup(
        &direct.active_id().unwrap_or_default(),
        &saved.fallback_provider,
    );
    {
        let backup = backup.downgrade();
        direct.connect_changed(move |direct| {
            if let Some(backup) = backup.upgrade() {
                refresh_backup(
                    &direct.active_id().unwrap_or_default(),
                    &backup.active_id().unwrap_or_default(),
                );
            }
        });
    }
    let bind = {
        let direct = direct.downgrade();
        let refresh = refresh_direct.clone();
        move |mode: &gtk4::DropDown, role: &gtk4::DropDown| {
            for picker in [mode, role] {
                let refresh = refresh.clone();
                let direct = direct.clone();
                picker.connect_selected_notify(move |_| {
                    if let Some(direct) = direct.upgrade() {
                        refresh(&direct.active_id().unwrap_or_default());
                    }
                });
            }
        }
    };
    for (_, _, mode, role, _) in selectors.borrow().iter() {
        bind(mode, role);
    }
    let engine_picker = gtk4::ComboBoxText::new();
    engine_picker.update_property(&[gtk4::accessible::Property::Label(&i18n::t(
        lang,
        "ui-project-local-instance-engine",
    ))]);
    let engines: BTreeMap<_, _> = providers
        .into_iter()
        .filter(|(id, (_, local, _))| *local && !id.starts_with("local:"))
        .collect();
    for (id, (label, _, _)) in &engines {
        engine_picker.append(Some(id), label);
    }
    engine_picker.set_active(Some(0));
    let add = gtk4::Button::with_label(&i18n::t(lang, "ui-project-local-instance-add"));
    add.set_sensitive(!engines.is_empty());
    let controls = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    controls.set_visible(false);
    controls.append(&engine_picker);
    controls.append(&add);
    page.insert_child_after(&controls, Some(&categories));
    let weak_controls = controls.downgrade();
    local_button.connect_toggled(move |button| {
        if let Some(controls) = weak_controls.upgrade() {
            controls.set_visible(button.is_active());
        }
    });
    let local_selectors = selectors.clone();
    add.connect_clicked(move |_| {
        let Some(engine) = engine_picker.active_id() else {
            return;
        };
        let Some((_, _, form)) = engines.get(engine.as_str()) else {
            return;
        };
        let number = local_selectors
            .borrow()
            .iter()
            .filter_map(|(_, _, _, _, instance)| instance.as_ref().map(|(instance, _)| instance))
            .filter(|instance| instance.engine == engine)
            .map(|instance| instance.number)
            .max()
            .unwrap_or(0)
            + 1;
        let instance = project_settings::LocalInstance {
            engine: engine.to_string(),
            number,
            address: form.base_url.clone(),
        };
        let id = format!("local:instance:{engine}:{number}");
        append_row(id, instance_label(&instance), true, Some(instance));
        if let Some((_, _, mode, role, _)) = local_selectors.borrow().last() {
            bind(mode, role);
        }
    });
    move |settings| {
        for (id, _, mode, role, instance) in selectors.borrow().iter() {
            settings.provider_modes.remove(id);
            settings.provider_roles.remove(id);
            let mode = match mode.selected() {
                1 => ProviderMode::Normal,
                2 => ProviderMode::Node,
                _ => {
                    if instance.is_some() {
                        settings.local_instances.remove(id);
                    }
                    continue;
                }
            };
            if let Some((instance, entry)) = instance {
                let mut instance = instance.clone();
                instance.address = entry.text().trim().to_owned();
                settings.local_instances.insert(id.clone(), instance);
            }
            settings.provider_modes.insert(id.clone(), mode);
            settings.provider_roles.insert(
                id.clone(),
                ProviderRole::ALL
                    .get(role.selected() as usize)
                    .copied()
                    .unwrap_or_default(),
            );
        }
        settings.direct_provider = direct.active_id().unwrap_or_default().into();
        settings.fallback_provider = backup.active_id().unwrap_or_default().into();
    }
}

pub fn catalog_providers(
    project: &str,
) -> BTreeMap<String, (String, bool, router_drafts::RouterForm)> {
    let catalog_dir = settings::default_settings_file()
        .and_then(|path| {
            settings::load_settings(&path)
                .provider_catalog_dir
                .map(|dir| settings::resolve_catalog_dir(&path, &dir))
        })
        .unwrap_or_else(|| router_drafts::catalog_directory(Path::new(project)));
    let mut providers = BTreeMap::new();
    for dir in [Some(catalog_dir), router_drafts::ui_drafts_dir()]
        .into_iter()
        .flatten()
    {
        for entry in router_drafts::list_directory(&dir).unwrap_or_default() {
            if let Ok((form, value)) = router_drafts::load_form(&entry.path) {
                if !matches!(
                    form.research_status.as_str(),
                    "checked" | "verified_with_account_limits"
                ) {
                    providers.remove(&form.id);
                    continue;
                }
                if !form.id.is_empty() {
                    let label = if form.name.is_empty() {
                        form.id.clone()
                    } else {
                        format!("{} ({})", form.name, form.id)
                    };
                    let local = form.tier.eq_ignore_ascii_case("local")
                        || value
                            .get("provider")
                            .and_then(|provider| provider.get("region"))
                            .and_then(toml::Value::as_str)
                            .is_some_and(|region| region.eq_ignore_ascii_case("local"));
                    providers.insert(form.id.clone(), (label, local, form));
                }
            }
        }
    }

    if let Some(path) = settings::default_settings_file() {
        let config = settings::load_settings(&path);
        for profile in config
            .cloud_profiles
            .iter()
            .filter(|profile| profile.local_engine && profile.preset == "ollama")
        {
            let id = local_ollama_id(profile);
            let form = providers
                .get("ollama")
                .map(|(_, _, form)| form.clone())
                .unwrap_or_default();
            providers.insert(
                id,
                (
                    format!("{} · {}", profile.name, profile.base_url),
                    true,
                    form,
                ),
            );
        }
    }

    for (id, instance) in project_settings::load_project_settings(project).local_instances {
        if let Some((_, true, template)) = providers.get(&instance.engine) {
            let mut form = template.clone();
            form.base_url.clone_from(&instance.address);
            providers.insert(id, (instance_label(&instance), true, form));
        }
    }
    providers
}

fn instance_label(instance: &project_settings::LocalInstance) -> String {
    let name = if instance.engine == "ollama" {
        "Ollama"
    } else {
        &instance.engine
    };
    format!("{name} {}", instance.number)
}

fn local_ollama_id(profile: &crate::services::cloud_profiles::CloudProfile) -> String {
    format!("local:ollama:{}", profile.base_url.trim_end_matches('/'))
}

pub fn planner_run_config(
    project: &str,
) -> Result<(Option<String>, Option<tempfile::NamedTempFile>), String> {
    use std::io::Write;
    use toml::Value;

    let saved = project_settings::load_project_settings(project);
    let explicit =
        (!saved.core_config_path.trim().is_empty()).then(|| saved.core_config_path.clone());
    if saved.direct_provider.is_empty() && saved.routing_state_db.is_empty() {
        return Ok((explicit, None));
    }
    let cwd = std::env::current_dir().map_err(|error| error.to_string())?;
    let source = if let Some(path) = &explicit {
        cwd.join(path)
    } else {
        let global = dirs::config_dir().map(|dir| dir.join("forgepath/config.toml"));
        [cwd, Path::new(project).to_owned()]
            .into_iter()
            .flat_map(|dir| [dir.join("config.toml"), dir.join("pyproject.toml")])
            .chain(global)
            .find(|path| {
                path.is_file()
                    && (path
                        .file_name()
                        .is_some_and(|name| name != "pyproject.toml")
                        || std::fs::read_to_string(path)
                            .ok()
                            .and_then(|text| text.parse::<Value>().ok())
                            .is_some_and(|value| {
                                value
                                    .get("tool")
                                    .and_then(|tool| tool.get("forgepath"))
                                    .is_some()
                            }))
            })
            .ok_or("No Forgepath configuration found for the Planner run")?
    };
    let text = std::fs::read_to_string(&source).map_err(|error| error.to_string())?;
    let mut config: Value = text
        .parse::<Value>()
        .map_err(|error: toml::de::Error| error.to_string())?;
    if source
        .file_name()
        .is_some_and(|name| name == "pyproject.toml")
    {
        config = config
            .get("tool")
            .and_then(|tool| tool.get("forgepath"))
            .cloned()
            .ok_or("Missing [tool.forgepath]")?;
    }
    let root = config
        .as_table_mut()
        .ok_or("Invalid Forgepath configuration")?;
    if let Some(value) = match saved.routing_state_db.as_str() {
        "auto" => Some(Value::String("auto".into())),
        "off" => Some(Value::Boolean(false)),
        "" => None,
        path => Some(Value::String(path.into())),
    } {
        root.entry("agent")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid agent configuration")?
            .insert("state_db".into(), value);
    }
    if !saved.direct_provider.is_empty() {
        let providers = root
            .entry("providers")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid providers table")?;
        let catalog = catalog_providers(project);
        let mut chain = Vec::new();
        for id in [&saved.direct_provider, &saved.fallback_provider] {
            if id.is_empty() || id == &saved.direct_provider && !chain.is_empty() {
                continue;
            }
            if saved.provider_modes.get(id) != Some(&ProviderMode::Normal)
                || saved.provider_roles.get(id).copied().unwrap_or_default() != ProviderRole::Planner
            {
                return Err(format!("{id}: select a normal Planner provider"));
            }
            let (_, local, form) = catalog
                .get(id)
                .ok_or_else(|| format!("{id}: provider is missing or unchecked"))?;
            if providers.contains_key(id) {
                chain.push(Value::String(id.clone()));
                continue;
            }
            if !matches!(form.auth_method.as_str(), "" | "bearer" | "none") {
                return Err(format!(
                    "{id}: configure a compatible Python provider first"
                ));
            }
            let address = if saved.local_instances.contains_key(id) || form.openai_base_url.is_empty() {
                &form.base_url
            } else {
                &form.openai_base_url
            };
            let address =
                project_settings::resolve_provider_url(address, saved.provider_addresses.get(id))
                    .map_err(|error| format!("{id}: {error:?}"))?;
            if form.model.trim().is_empty() {
                return Err(format!("{id}: no model configured"));
            }
            let parsed = gtk4::glib::Uri::parse(&address, gtk4::glib::UriFlags::NONE)
                .map_err(|_| format!("{id}: invalid API URL"))?;
            if parsed.host().is_none()
                || parsed.userinfo().is_some()
                || parsed.query().is_some()
                || parsed.fragment().is_some()
                || !(parsed.scheme() == "https" || (*local && parsed.scheme() == "http"))
            {
                return Err(format!("{id}: invalid API URL"));
            }
            let mut endpoint = toml::Table::new();
            endpoint.insert("base_url".into(), Value::String(address));
            endpoint.insert("model".into(), Value::String(form.model.clone()));
            endpoint.insert(
                "api_key_env".into(),
                Value::String(if *local || form.auth_method == "none" {
                    String::new()
                } else if form.api_key_env.is_empty() {
                    return Err(format!("{id}: no API key environment variable configured"));
                } else {
                    form.api_key_env.clone()
                }),
            );
            endpoint.insert(
                "tier".into(),
                Value::String(if *local { "local" } else { "paid" }.into()),
            );
            if let Ok(timeout) = form.timeout.parse::<i64>() {
                if timeout > 0 {
                    endpoint.insert("timeout".into(), Value::Integer(timeout));
                }
            }
            let engine = saved
                .local_instances
                .get(id)
                .map(|instance| instance.engine.as_str())
                .unwrap_or(if id.starts_with("local:ollama:") {
                    "ollama"
                } else {
                    id
                });
            let mut key = format!("gtk4-planner-{engine}-{}", chain.len() + 1);
            while providers.contains_key(&key) {
                key.push('-');
            }
            providers.insert(key.clone(), Value::Table(endpoint));
            chain.push(Value::String(key));
        }
        let roles = root
            .entry("roles")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid roles table")?;
        let planner = roles
            .entry("planner")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid Planner role configuration")?;
        planner.insert("chain".into(), Value::Array(chain));
    }
    let mut file = tempfile::Builder::new()
        .prefix("forgepath-gtk4-")
        .suffix(".toml")
        .tempfile()
        .map_err(|error| error.to_string())?;
    file.write_all(
        toml::to_string_pretty(&config)
            .map_err(|error| error.to_string())?
            .as_bytes(),
    )
    .map_err(|error| error.to_string())?;
    Ok((Some(file.path().to_string_lossy().into_owned()), Some(file)))
}
