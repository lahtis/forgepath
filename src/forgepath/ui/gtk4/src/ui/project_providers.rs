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
    page.append(&search);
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
    let mut selectors = Vec::new();
    for (id, (label, local, _)) in providers {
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
        let weak_role = role.downgrade();
        mode.connect_selected_notify(move |mode| {
            if let Some(role) = weak_role.upgrade() {
                role.set_sensitive(mode.selected() != 0);
            }
        });
        row.add_suffix(&mode);
        row.add_suffix(&role);
        list.append(&row);
        selectors.push((id, label, mode, role));
    }
    let refresh = {
        let list = list.downgrade();
        let search = search.downgrade();
        let local_button = local_button.downgrade();
        move || {
            let (Some(list), Some(search), Some(local_button)) =
                (list.upgrade(), search.upgrade(), local_button.upgrade())
            else {
                return;
            };
            let query = search.text().trim().to_lowercase();
            let category = if local_button.is_active() {
                "local"
            } else {
                "cloud"
            };
            list.set_filter_func(move |row| {
                row.widget_name() == category
                    && row
                        .downcast_ref::<adw::ActionRow>()
                        .is_some_and(|row| row.title().to_lowercase().contains(&query))
            });
        }
    };
    refresh();
    let refresh_search = refresh.clone();
    search.connect_search_changed(move |_| refresh_search());
    local_button.connect_toggled(move |_| refresh());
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
    let selectors = std::rc::Rc::new(selectors);
    let refresh_direct = {
        let selectors = std::rc::Rc::downgrade(&selectors);
        let direct = direct.downgrade();
        let fallback = t.text("ui-project-direct-default");
        move |previous: &str| {
            let (Some(selectors), Some(direct)) = (selectors.upgrade(), direct.upgrade()) else {
                return;
            };
            direct.remove_all();
            direct.append(Some(""), &fallback);
            for (id, label, mode, role) in selectors.iter() {
                if mode.selected() == 1 && role.selected() == 0 {
                    direct.append(Some(id), label);
                }
            }
            if !direct.set_active_id(Some(previous)) {
                direct.set_active(Some(0));
            }
        }
    };
    refresh_direct(&saved.direct_provider);
    for (_, _, mode, role) in selectors.iter() {
        for picker in [mode, role] {
            let refresh = refresh_direct.clone();
            let direct = direct.downgrade();
            picker.connect_selected_notify(move |_| {
                if let Some(direct) = direct.upgrade() {
                    let current = direct.active_id().unwrap_or_default();
                    refresh(&current);
                }
            });
        }
    }
    move |settings| {
        for (id, _, mode, role) in selectors.iter() {
            settings.provider_modes.remove(id);
            settings.provider_roles.remove(id);
            let mode = match mode.selected() {
                1 => ProviderMode::Normal,
                2 => ProviderMode::Node,
                _ => continue,
            };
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

    providers
}

fn local_ollama_id(profile: &crate::services::cloud_profiles::CloudProfile) -> String {
    format!("local:ollama:{}", profile.base_url.trim_end_matches('/'))
}

pub fn planning_target(
    project: &str,
    settings: &settings::UiSettings,
) -> Result<Option<crate::services::chat_client::ChatTarget>, String> {
    use crate::services::chat_client::{ChatTarget, TargetKind};

    let saved = project_settings::load_project_settings(project);
    let id = &saved.direct_provider;
    if id.is_empty() {
        return Ok(None);
    }
    if saved.provider_modes.get(id) != Some(&ProviderMode::Normal)
        || saved.provider_roles.get(id).copied().unwrap_or_default() != ProviderRole::Planner
    {
        return Err(format!("{id}: select a normal Planner provider"));
    }
    let providers = catalog_providers(project);
    let (label, local, form) = providers
        .get(id)
        .ok_or_else(|| format!("{id}: provider is missing or unchecked"))?;
    let profile = settings.cloud_profiles.iter().find(|profile| {
        if id.starts_with("local:ollama:") {
            profile.local_engine && profile.preset == "ollama" && local_ollama_id(profile) == *id
        } else {
            id != "ollama" && profile.preset == *id
        }
    });
    let model = if !saved.planner_model.is_empty() {
        Some(saved.planner_model.clone())
    } else {
        profile
            .and_then(|profile| profile.primary_model.clone())
            .or_else(|| {
                if id == "ollama" {
                    settings.chat_model.clone()
                } else {
                    None
                }
            })
            .or_else(|| profile.and_then(|profile| profile.discovered_models.first().cloned()))
            .or_else(|| (!form.model.is_empty()).then(|| form.model.clone()))
    }
    .ok_or_else(|| format!("{id}: no model selected"))?;
    let url = if id == "ollama" {
        settings.ollama_host.as_deref().unwrap_or(&form.base_url)
    } else if let Some(profile) = profile {
        profile.base_url.as_str()
    } else if !form.openai_base_url.is_empty() {
        &form.openai_base_url
    } else {
        &form.base_url
    };
    let url = project_settings::resolve_provider_url(url, saved.provider_addresses.get(id))
        .map_err(|error| format!("{id}: {error:?}"))?;
    let base_url = url.trim_end_matches('/').to_owned();
    let valid_url =
        gtk4::glib::Uri::parse(&base_url, gtk4::glib::UriFlags::NONE).is_ok_and(|uri| {
            uri.host().is_some()
                && uri.userinfo().is_none()
                && uri.query().is_none()
                && uri.fragment().is_none()
                && (uri.scheme() == "https" || (*local && uri.scheme() == "http"))
        });
    if !valid_url {
        return Err(format!("{id}: invalid API URL"));
    }
    let kind = if *local && (id == "ollama" || id.starts_with("local:ollama:")) {
        let base_url = base_url
            .strip_suffix("/v1")
            .or_else(|| base_url.strip_suffix("/api"))
            .unwrap_or(&base_url)
            .to_owned();
        TargetKind::Ollama { base_url }
    } else {
        if profile.is_some_and(|profile| {
            !profile.local_engine && profile.api_format != "openai_compatible"
        }) || !matches!(form.auth_method.as_str(), "" | "bearer" | "none")
        {
            return Err(format!(
                "{id}: this connection requires a different chat adapter"
            ));
        }
        let bearer_env = (form.auth_method != "none" && !*local && !form.api_key_env.is_empty())
            .then(|| form.api_key_env.clone());
        TargetKind::OpenAiCompatible {
            base_url,
            bearer_env,
        }
    };
    Ok(Some(ChatTarget {
        provider_name: label.clone(),
        model,
        kind,
    }))
}
