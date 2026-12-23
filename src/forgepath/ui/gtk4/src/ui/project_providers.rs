use std::{collections::{BTreeMap, BTreeSet}, path::Path};

use gtk4::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::{
        project_settings::{self, ProviderMode, ProviderRole},
        router_drafts, settings,
    },
};

fn provider_fields(title: &str) -> gtk4::Box {
    let fields = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    fields.set_margin_top(6);
    fields.set_margin_bottom(6);
    fields.append(&gtk4::Label::builder().label(title).xalign(0.0).wrap(true)
        .wrap_mode(gtk4::pango::WrapMode::WordChar).css_classes(["heading"]).build());
    fields
}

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
            .wrap_mode(gtk4::pango::WrapMode::WordChar)
            .max_width_chars(40)
            .build(),
    );

    let mut pool_rows = Vec::new();
    if let Some(nodes) = &saved.node_pool_selection {
        let group = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
        let global = crate::services::settings::load_global_settings();
        let core_config_path = if !saved.core_config_path.trim().is_empty() {
            saved.core_config_path.trim().to_string()
        } else {
            global.core_config_path.trim().to_string()
        };
        let config = core_config_source(project, (!core_config_path.is_empty()).then_some(core_config_path.as_str()))
            .ok().and_then(|path| {
                let text = std::fs::read_to_string(&path).ok()?;
                let config = text.parse::<toml::Value>().ok()?;
                if path.file_name().is_some_and(|name| name == "pyproject.toml") {
                    config.get("tool")?.get("forgepath").cloned()
                } else {
                    Some(config)
                }
            });
        for id in nodes {
            let row = provider_fields(id);
            if let Some(node) = config.as_ref().and_then(|config| config.get("nodes")?.get(id)) {
                let address = node.get("endpoint").or_else(|| node.get("base_url"))
                    .and_then(toml::Value::as_str).unwrap_or_default();
                let tags = super::node_pool::inferred_tags(
                    address, node.get("tier").and_then(toml::Value::as_str),
                    node.get("rpm_limit").and_then(toml::Value::as_integer),
                );
                row.append(&gtk4::Label::builder().label(tags.join(" · ")).xalign(0.0).wrap(true).build());
            }
            let role = crate::ui::combo_box_text();
            role.set_widget_name(&format!("pool-role-{id}"));
            role.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-project-provider-role"))]);
            role.append(Some("all"), &t.text("ui-project-pool-all-roles"));
            for choice in ProviderRole::ALL {
                role.append(Some(&choice.label().to_ascii_lowercase()), choice.label());
            }
            if let Some(selected) = saved.node_pool_roles.get(id) {
                role.set_active_id(Some(&selected.label().to_ascii_lowercase()));
            } else {
                role.set_active_id(Some("all"));
            }
            let priority = crate::ui::combo_box_text();
            priority.set_widget_name(&format!("pool-priority-{id}"));
            priority.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-project-pool-priority"))]);
            priority.append(Some("primary"), &t.text("ui-project-pool-primary"));
            priority.append(Some("fallback"), &t.text("ui-project-pool-fallback"));
            priority.set_active_id(Some(if saved.node_pool_fallbacks.contains(id) { "fallback" } else { "primary" }));
            let detach = gtk4::Button::with_label(&t.text("ui-project-pool-detach"));
            detach.set_widget_name(&format!("pool-detach-{id}"));
            detach.set_valign(gtk4::Align::Center);
            let attached = std::rc::Rc::new(std::cell::Cell::new(true));
            detach.connect_clicked({
                let attached = attached.clone();
                let row = row.downgrade();
                move |_| {
                    attached.set(false);
                    if let Some(row) = row.upgrade() {
                        row.set_visible(false);
                    }
                }
            });
            row.append(&super::settings_row(&t.text("ui-project-provider-role"), &role));
            row.append(&super::settings_row(&t.text("ui-project-pool-priority"), &priority));
            detach.set_halign(gtk4::Align::End);
            row.append(&detach);
            group.append(&row);
            pool_rows.push((id.clone(), role, priority, attached));
        }
        if !pool_rows.is_empty() {
            let expander = gtk4::Expander::new(Some(&t.text("ui-node-pool")));
            expander.set_expanded(true);
            expander.set_child(Some(&group));
            page.append(&expander);
        }
    }

    let providers = catalog_providers(project);
    let categories = gtk4::Box::new(gtk4::Orientation::Horizontal, 0);
    categories.add_css_class("linked");
    let local_button = gtk4::ToggleButton::with_label(&t.text("ui-project-provider-local"));
    let cloud_button = gtk4::ToggleButton::with_label(&t.text("ui-project-provider-cloud"));
    cloud_button.set_group(Some(&local_button));
    cloud_button.set_active(true);
    categories.append(&local_button);
    categories.append(&cloud_button);
    let active_button = gtk4::ToggleButton::with_label(&t.text("ui-project-provider-active"));
    active_button.set_group(Some(&local_button));
    categories.append(&active_button);
    page.append(&categories);
    let browse = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    page.append(&browse);
    let active_list = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    let active_scroll = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .min_content_height(180)
        .child(&active_list)
        .visible(false)
        .build();
    page.append(&active_scroll);
    let mut role_backups_init = saved.role_backup_services.clone();
    if role_backups_init.is_empty() && !saved.backup_services.is_empty() {
        // Backward compat: old global backup list is treated as planner backups.
        role_backups_init.insert("planner".to_owned(), saved.backup_services.clone());
    }
    let backups = std::rc::Rc::new(std::cell::RefCell::new(role_backups_init));
    let search = gtk4::SearchEntry::new();
    let selected_only = gtk4::CheckButton::with_label(&t.text("ui-project-provider-selected-only"));
    search.set_hexpand(true);
    selected_only.set_halign(gtk4::Align::End);
    let search_row = super::settings_row(&t.text("common-search"), &search);
    browse.append(&search_row);
    browse.append(&selected_only);
    let list = gtk4::ListBox::new();
    list.set_selection_mode(gtk4::SelectionMode::None);
    list.set_placeholder(Some(&gtk4::Label::new(Some(
        &t.text("ui-router-source-empty"),
    ))));
    browse.append(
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
    let model_entries = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
    let append_row = {
        let list = list.clone();
        let saved = saved.clone();
        let selectors = selectors.clone();
        let model_entries = model_entries.clone();
        move |id: String,
              label: String,
              local: bool,
              instance: Option<project_settings::LocalInstance>,
              default_model: Option<String>,
              initial_model: Option<String>,
              error_file: Option<std::path::PathBuf>| {
            let t = i18n::I18n::new(lang);
            let controls = provider_fields(&label);
            let row = gtk4::ListBoxRow::builder().activatable(false).child(&controls).build();
            let mode = crate::ui::drop_down_strings(&options.each_ref().map(String::as_str));
            mode.set_valign(gtk4::Align::Center);
            mode.update_property(&[gtk4::accessible::Property::Label(&label)]);
            mode.set_selected(match saved.provider_modes.get(&id) {
                Some(ProviderMode::Normal) => 1,
                Some(ProviderMode::Node) => 2,
                None => 0,
            });
            row.set_widget_name(if local { "local" } else { "cloud" });
            let role = crate::ui::drop_down_strings(&ProviderRole::ALL.map(ProviderRole::label));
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
            let fields = instance.map(|instance| {
                let address_label = t.text("ui-project-local-instance-address");
                let address_entry = gtk4::Entry::builder()
                    .text(&instance.address)
                    .placeholder_text(&address_label)
                    .width_chars(24)
                    .build();
                address_entry.update_property(&[
                    gtk4::accessible::Property::Label(&address_label),
                ]);
                controls.append(&super::settings_row(&address_label, &address_entry));
                (instance, address_entry)
            });
            if local {
                let model_label = t.text("ui-project-local-instance-model");
                let model_hint = match default_model.as_deref().map(str::trim) {
                    Some(model) if !model.is_empty() => t.format(
                        "ui-project-local-instance-model-default",
                        &[("model", model)],
                    ),
                    _ => t.text("ui-project-local-instance-model-hint"),
                };
                let current_model = initial_model
                    .or_else(|| saved.provider_models.get(&id).cloned())
                    .unwrap_or_default();
                let model_entry = gtk4::Entry::builder()
                    .text(&current_model)
                    .placeholder_text(&model_label)
                    .width_chars(18)
                    .build();
                model_entry.update_property(&[
                    gtk4::accessible::Property::Label(&model_label),
                    gtk4::accessible::Property::Description(&model_hint),
                ]);
                model_entry.set_tooltip_text(Some(&model_hint));
                controls.append(&super::settings_row(&model_label, &model_entry));
                model_entries
                    .borrow_mut()
                    .push((id.clone(), model_entry));
            }
            controls.append(&super::settings_row(&t.text("ui-project-provider-mode"), &mode));
            controls.append(&super::settings_row(&t.text("ui-project-provider-role"), &role));
            if let Some(path) = error_file {
                let status = gtk4::Label::builder().wrap(true).selectable(true).xalign(0.0).build();
                status.set_accessible_role(gtk4::AccessibleRole::Status);
                let label = format!("{} · {}", t.text("ui-error-provider-file"), path.display());
                controls.append(&gtk4::Label::builder().label(label).wrap(true).selectable(true).xalign(0.0).build());
                controls.append(&super::templates::egui_button(lang, &status, move || Some(path.clone())));
                controls.append(&status);
            }
            list.append(&row);
            selectors
                .borrow_mut()
                .push((id, label, mode, role, fields));
        }
    };
    for (id, (label, local, form)) in &providers {
        if saved.local_instances.contains_key(id) {
            continue;
        }
        let default_model = if *local {
            Some(form.model.clone())
        } else {
            None
        };
        append_row(
            id.clone(),
            label.clone(),
            *local,
            None,
            default_model,
            None,
            catalog_error_file(form),
        );
    }
    for (id, instance) in &saved.local_instances {
        let default_model = providers
            .get(id)
            .map(|(_, _, form)| form.model.clone());
        append_row(
            id.clone(),
            providers
                .get(id)
                .map(|(label, _, _)| label.clone())
                .unwrap_or_else(|| instance_label(&instance.engine, instance.number)),
            true,
            Some(instance.clone()),
            default_model,
            None,
            providers.get(id).and_then(|(_, _, form)| catalog_error_file(form)),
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
            let (category, query) = if local_button.is_active() {
                ("local", String::new())
            } else {
                ("cloud", search.text().trim().to_lowercase())
            };
            list.set_filter_func(move |row| {
                row.widget_name() == category
                    && (!selected_only || row.has_css_class("project-provider-selected"))
                    && row.child().and_then(|content| content.first_child())
                        .and_downcast::<gtk4::Label>()
                        .is_some_and(|title| title.text().to_lowercase().contains(&query))
            });
        }
    };
    refresh();
    let refresh_search = refresh.clone();
    search.connect_search_changed(move |_| refresh_search());
    let refresh_category = refresh.clone();
    local_button.connect_toggled(move |_| refresh_category());
    selected_only.connect_toggled(move |_| refresh());
    let engines: BTreeMap<_, _> = providers
        .into_iter()
        .filter(|(id, (_, local, _))| *local && !id.starts_with("local:"))
        .collect();
    let engine_choices: Vec<_> = engines
        .iter()
        .map(|(id, (label, _, _))| (id.clone(), label.clone()))
        .collect();
    let engine_labels: Vec<_> = engine_choices.iter().map(|(_, label)| label.as_str()).collect();
    let engine_picker = crate::ui::drop_down_strings(&engine_labels);
    engine_picker.set_expression(Some(gtk4::PropertyExpression::new(
        gtk4::StringObject::static_type(),
        None::<gtk4::Expression>,
        "string",
    )));
    engine_picker.set_enable_search(true);
    engine_picker.set_hexpand(true);
    engine_picker.update_property(&[gtk4::accessible::Property::Label(&i18n::t(
        lang,
        "ui-project-local-instance-engine",
    ))]);
    let add = gtk4::Button::with_label(&i18n::t(lang, "ui-project-local-instance-add"));
    add.set_sensitive(!engines.is_empty());
    let controls = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    controls.set_visible(false);
    controls.append(&super::settings_row(&t.text("ui-project-local-instance-engine"), &engine_picker));
    add.set_halign(gtk4::Align::End);
    controls.append(&add);
    page.insert_child_after(&controls, Some(&categories));
    let weak_controls = controls.downgrade();
    local_button.connect_toggled(move |button| {
        search_row.set_visible(!button.is_active());
        if let Some(controls) = weak_controls.upgrade() {
            controls.set_visible(button.is_active());
        }
    });
    let local_selectors = selectors.clone();
    let create_connection =
        std::rc::Rc::new(move |engine: &str, address: &str, model: &str, role: Option<u32>| {
            let Some((label, _, form)) = engines.get(engine) else {
                return None;
            };
            let number = local_selectors
                .borrow()
                .iter()
                .filter_map(|row| row.4.as_ref().map(|(instance, _)| instance))
                .filter(|instance| instance.engine == engine)
                .map(|instance| instance.number)
                .max()
                .unwrap_or(0)
                + 1;
            let instance = project_settings::LocalInstance {
                engine: engine.to_owned(),
                number,
                address: if address.trim().is_empty() {
                    form.base_url.clone()
                } else {
                    address.trim().to_owned()
                },
            };
            let id = format!("local:instance:{engine}:{number}");
            append_row(
                id.clone(),
                instance_label(label, number),
                true,
                Some(instance),
                Some(form.model.clone()),
                Some(model.trim().to_owned()),
                catalog_error_file(form),
            );
            if let Some(index) = role {
                if let Some((_, _, mode, assigned, _)) = local_selectors.borrow().last() {
                    assigned.set_selected(index);
                    mode.set_selected(1);
                }
            }
            Some(id)
        });
    let picker_choices = engine_choices.clone();
    let local_filter = selected_only.downgrade();
    let create = create_connection.clone();

    add.connect_clicked(move |_| {
        if let Some((engine, _)) = picker_choices.get(engine_picker.selected() as usize) {
            if let Some(filter) = local_filter.upgrade() {
                filter.set_active(false);
            }
            create(engine, "", "", None);
        }
    });
    let show_active = {
        let selectors = selectors.clone();
        let backups = backups.clone();
        let active_list = active_list.clone();
        move || {
            while let Some(child) = active_list.first_child() {
                active_list.remove(&child);
            }
            for index in [0, 1, 3, 2, 4] {
                let role = ProviderRole::ALL[index];
                let t = i18n::I18n::new(lang);
                let heading = t.text(match role {
                    ProviderRole::Planner => "ui-project-active-planner",
                    ProviderRole::Coder => "ui-project-active-coder",
                    ProviderRole::Reviewer => "ui-project-active-reviewer",
                    ProviderRole::Tester => "ui-project-active-tester",
                    ProviderRole::Security => "ui-project-active-security",
                });
                let section = gtk4::Box::builder()
                    .orientation(gtk4::Orientation::Vertical)
                    .spacing(8)
                    .margin_top(8)
                    .margin_bottom(8)
                    .margin_start(12)
                    .margin_end(12)
                    .build();
                let frame = gtk4::Frame::builder()
                    .label(&heading)
                    .child(&section)
                    .build();
                active_list.append(&frame);
                let rows = selectors.borrow();
                let role_key = match role {
                    ProviderRole::Planner => "planner",
                    ProviderRole::Coder => "coder",
                    ProviderRole::Reviewer => "reviewer",
                    ProviderRole::Tester => "tester",
                    ProviderRole::Security => "security",
                }.to_owned();
                let order = backups.borrow().get(&role_key).cloned().unwrap_or_default();
                let mut enabled: Vec<_> = rows
                    .iter()
                    .filter(|(id, _, mode, assigned, _)| {
                        (mode.selected() != 0 && assigned.selected() == index as u32)
                            || order.iter().any(|backup| backup == id)
                    })
                    .collect();
                enabled.sort_by_key(|(id, _, _, _, _)| {
                    order
                        .iter()
                        .position(|name| name == id)
                        .map_or(0, |position| position + 1)
                });
                for (id, name, mode, _, _) in enabled {
                    let is_backup = order.contains(id);
                    let row = provider_fields(name);
                    let backup_toggle =
                        gtk4::CheckButton::with_label(&t.text("ui-project-active-backup"));
                    backup_toggle.set_valign(gtk4::Align::Center);
                    backup_toggle.set_active(is_backup);
                    let backup_ids = backups.clone();
                    let service_id = id.clone();
                    let backup_role_key = role_key.clone();
                    let list = active_list.downgrade();
                    backup_toggle.connect_toggled(move |toggle| {
                        let mut all = backup_ids.borrow_mut();
                        let ids = all.entry(backup_role_key.clone()).or_default();
                        ids.retain(|id| id != &service_id);
                        if toggle.is_active() {
                            ids.push(service_id.clone());
                        }
                        if let Some(list) = list.upgrade() {
                            gtk4::glib::idle_add_local_once(move || list.notify("visible"));
                        }
                    });
                    row.append(&backup_toggle);
                    let options = [
                        "ui-project-cloud-off",
                        "ui-project-cloud-normal",
                        "ui-project-cloud-node",
                    ]
                    .map(|key| t.text(key));
                    let choice =
                        crate::ui::drop_down_strings(&options.each_ref().map(String::as_str));
                    mode.bind_property("selected", &choice, "selected")
                        .bidirectional()
                        .sync_create()
                        .build();
                    let list = active_list.downgrade();
                    choice.connect_selected_notify(move |_| {
                        if let Some(list) = list.upgrade() {
                            gtk4::glib::idle_add_local_once(move || list.notify("visible"));
                        }
                    });
                    row.append(&super::settings_row(&t.text("ui-project-provider-mode"), &choice));
                    section.append(&row);
                }
                let (available_ids, names): (Vec<_>, Vec<_>) = rows
                    .iter()
                    .filter(|(id, _, _mode, _assigned, instance)| {
                        // Allow any provider not already in this backup list and not a base engine
                        // that is represented by a local-instance row.
                        !order.contains(id)
                            && (instance.is_some()
                                || !rows.iter().any(|row| {
                                    row.4
                                        .as_ref()
                                        .is_some_and(|(connection, _)| connection.engine == *id)
                                }))
                    })
                    .map(|(id, name, _, _, _)| (id.clone(), name.as_str()))
                    .unzip();
                let picker = crate::ui::drop_down_strings(&names);
                picker.set_expression(Some(gtk4::PropertyExpression::new(
                    gtk4::StringObject::static_type(),
                    None::<gtk4::Expression>,
                    "string",
                )));
                picker.set_enable_search(true);
                picker.set_hexpand(true);
                let search_label = t.text("ui-project-active-search");
                picker.update_property(&[gtk4::accessible::Property::Label(&search_label)]);
                let controls = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
                controls.append(&super::settings_row(&search_label, &picker));
                let add = gtk4::Button::with_label(&t.text("ui-project-active-add"));
                add.set_sensitive(!available_ids.is_empty());
                let selectors = selectors.clone();
                let selected_backups = backups.clone();
                let selected = picker.clone();
                let list = active_list.downgrade();
                let backup_role_key = role_key.clone();
                add.connect_clicked(move |_| {
                    let Some(id) = available_ids.get(selected.selected() as usize) else {
                        return;
                    };
                    if let Some((_, _, mode, assigned, _)) =
                        selectors.borrow().iter().find(|row| row.0 == id.as_str())
                    {
                        // Only set primary role/mode if the provider is not active yet.
                        if mode.selected() == 0 {
                            assigned.set_selected(index as u32);
                            mode.set_selected(1);
                        }
                        let mut all = selected_backups.borrow_mut();
                        let ids = all.entry(backup_role_key.clone()).or_default();
                        ids.retain(|existing| existing != id.as_str());
                        ids.push(id.clone());
                        if let Some(list) = list.upgrade() {
                            gtk4::glib::idle_add_local_once(move || list.notify("visible"));
                        }
                    }
                });
                add.set_halign(gtk4::Align::End);
                controls.append(&add);
                let cloud_setup =
                    gtk4::Expander::new(Some(&t.text("ui-project-open-cloud-backup")));
                cloud_setup.set_child(Some(&controls));
                section.append(&cloud_setup);
                let setup = gtk4::Expander::new(Some(&t.text("ui-project-open-local-setup")));
                let form = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
                let engines = crate::ui::combo_box_text();
                for (id, name) in &engine_choices {
                    engines.append(Some(id), name);
                }
                engines.set_active(Some(0));
                engines.update_property(&[gtk4::accessible::Property::Label(
                    &t.text("ui-project-local-instance-engine"),
                )]);
                let address_label = t.text("ui-project-local-instance-address");
                let address = gtk4::Entry::builder()
                    .placeholder_text(&address_label)
                    .hexpand(true)
                    .build();
                address.update_property(&[gtk4::accessible::Property::Label(&address_label)]);
                let model_label = t.text("ui-project-local-instance-model");
                let model_hint = t.text("ui-project-local-instance-model-hint");
                let model = gtk4::Entry::builder()
                    .placeholder_text(&model_label)
                    .width_chars(16)
                    .build();
                model.update_property(&[
                    gtk4::accessible::Property::Label(&model_label),
                    gtk4::accessible::Property::Description(&model_hint),
                ]);
                model.set_tooltip_text(Some(&model_hint));
                let add_local = gtk4::Button::with_label(&t.text("ui-project-local-instance-add"));
                add_local.set_sensitive(!engine_choices.is_empty());
                form.append(&super::settings_row(&t.text("ui-project-local-instance-engine"), &engines));
                form.append(&super::settings_row(&address_label, &address));
                form.append(&super::settings_row(&model_label, &model));
                add_local.set_halign(gtk4::Align::End);
                form.append(&add_local);
                setup.set_child(Some(&form));
                section.append(&setup);
                let create = create_connection.clone();
                let backups = backups.clone();
                let list = active_list.downgrade();
                let local_role_key = role_key.clone();
                add_local.connect_clicked(move |_| {
                    let Some(engine) = engines.active_id() else {
                        return;
                    };
                    let created =
                        create(&engine, &address.text(), &model.text(), Some(index as u32));
                    if let Some(id) = created {
                        let mut all = backups.borrow_mut();
                        let ids = all.entry(local_role_key.clone()).or_default();
                        if !ids.iter().any(|existing| existing == &id) {
                            ids.push(id);
                        }
                        if let Some(list) = list.upgrade() {
                            gtk4::glib::idle_add_local_once(move || list.notify("visible"));
                        }
                    }
                });
            }
        }
    };
    let refresh_active = std::rc::Rc::new(show_active);
    let weak_refresh = std::rc::Rc::downgrade(&refresh_active);
    active_list.connect_visible_notify(move |_| {
        if let Some(refresh) = weak_refresh.upgrade() {
            refresh();
        }
    });
    {
        let refresh = refresh_active.clone();
        active_button.connect_toggled(move |button| {
            let active = button.is_active();
            browse.set_visible(!active);
            active_scroll.set_visible(active);
            if active {
                refresh();
            }
        });
    }
    move |settings| {
        if let Some(selection) = settings.node_pool_selection.as_mut() {
            for (id, role, priority, attached) in &pool_rows {
                settings.node_pool_fallbacks.retain(|node| node != id);
                if attached.get() && priority.active_id().as_deref() == Some("fallback") {
                    settings.node_pool_fallbacks.push(id.clone());
                }
                settings.node_pool_roles.remove(id);
                if !attached.get() {
                    selection.retain(|node| node != id);
                } else if let Some(choice) = ProviderRole::ALL.into_iter()
                    .find(|choice| role.active_id().is_some_and(|active| active.eq_ignore_ascii_case(choice.label())))
                {
                    settings.node_pool_roles.insert(id.clone(), choice);
                }
            }
        }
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
        settings.provider_models = model_entries
            .borrow()
            .iter()
            .filter_map(|(id, entry)| {
                let model = entry.text().trim().to_owned();
                (!model.is_empty()).then_some((id.clone(), model))
            })
            .collect();
        settings.role_backup_services = backups
            .borrow()
            .iter()
            .filter_map(|(role, ids)| {
                let filtered: Vec<String> = ids
                    .iter()
                    .filter(|id| settings.provider_modes.contains_key(*id))
                    .cloned()
                    .collect();
                (!filtered.is_empty()).then_some((role.clone(), filtered))
            })
            .collect();
        // Keep flattened legacy list for compatibility with existing readers.
        let mut flat = Vec::new();
        for ids in settings.role_backup_services.values() {
            for id in ids {
                if !flat.iter().any(|existing: &String| existing == id) {
                    flat.push(id.clone());
                }
            }
        }
        settings.backup_services = flat;
    }
}

fn catalog_error_file(form: &router_drafts::RouterForm) -> Option<std::path::PathBuf> {
    crate::services::templates::local_error_template_path(&form.error_template, Path::new("."))
        .and_then(|path| std::path::absolute(path).ok())
}

type CloudTagStore = std::rc::Rc<std::cell::RefCell<crate::services::model_help_tags::ModelHelpTags>>;

const CLOUD_MODEL_TAG_GROUPS: [(&str, &[&str]); 5] = [
    (
        "purpose",
        &[
            "coding", "text", "images", "audio", "video", "data_analysis", "chat",
            "architecture", "security", "security_review", "auditing", "content_generation",
            "embeddings", "summarization", "translation", "question_answering", "text_to_speech",
            "speech_recognition",
        ],
    ),
    (
        "audit",
        &[
            "basic_audit", "deep_audit", "low_audit_quality", "fast_audit",
            "classification", "code_review", "risk_assessment", "compliance_review",
        ],
    ),
    (
        "features",
        &[
            "multimodal", "long_context", "fast", "slow", "reasoning", "balanced", "strong", "weak",
            "tool_calling", "structured_output", "image_input", "image_output",
            "audio_input", "audio_output", "video_input", "video_output",
        ],
    ),
    ("pricing", &["free_tier", "paid", "api_pricing", "cheap", "affordable", "expensive"]),
    ("origin", &["european", "open_source", "open_weights", "local"]),
];

fn cloud_model_question_tags(lang: Lang) -> String {
    let mut groups: Vec<_> = CLOUD_MODEL_TAG_GROUPS.iter().map(|(group, ids)| {
        let label = i18n::t(lang, &format!("ui-cloud-model-tag-group-{group}"));
        format!("- {label}: {}", ids.join(", "))
    }).collect();
    let role_label = i18n::t(lang, "ui-cloud-model-role-tags");
    let roles: Vec<_> = ProviderRole::ALL.iter()
        .map(|role| format!("role:{}", role.label().to_ascii_lowercase()))
        .collect();
    groups.push(format!("- {role_label}: {}", roles.join(", ")));
    groups.join("\n")
}

fn cloud_model_tag_label(lang: Lang, tag: &str) -> String {
    if let Some(role) = tag.strip_prefix("role:") {
        return i18n::t(lang, &format!("ui-project-active-{role}"));
    }
    i18n::t(lang, &format!("ui-cloud-model-tag-{}", tag.replace('_', "-")))
}

fn cloud_model_tag_text(lang: Lang, tags: &[String]) -> String {
    tags.iter()
        .map(|tag| cloud_model_tag_label(lang, tag))
        .collect::<Vec<_>>()
        .join(" · ")
}

fn show_cloud_model_tags(summary: &gtk4::Label, lang: Lang, tags: &[String]) {
    let labels = cloud_model_tag_text(lang, tags);
    let escaped = gtk4::glib::markup_escape_text(&labels);
    summary.set_markup(&format!("<small>{escaped}</small>"));
    summary.set_visible(!tags.is_empty());
}

fn cloud_model_loading_window(parent: &gtk4::Window, lang: Lang) -> (gtk4::Window, gtk4::Label) {
    let t = i18n::I18n::new(lang);
    let window = gtk4::Window::builder()
        .title(t.text("ui-cloud-model-loading-title"))
        .transient_for(parent)
        .modal(true)
        .default_width(420)
        .default_height(120)
        .resizable(false)
        .deletable(false)
        .build();
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    content.set_margin_top(16);
    content.set_margin_bottom(16);
    content.set_margin_start(16);
    content.set_margin_end(16);
    let spinner = gtk4::Spinner::new();
    spinner.start();
    spinner.set_halign(gtk4::Align::Center);
    let label = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    content.append(&spinner);
    content.append(&label);
    window.set_child(Some(&content));
    window.present();
    (window, label)
}

fn open_cloud_model_question(
    button: &gtk4::Button,
    prompt: &str,
    status: &gtk4::Label,
    lang: Lang,
) {
    button.clipboard().set_text(prompt);
    match gtk4::gio::AppInfo::launch_default_for_uri(
        "https://gemini.google.com/", None::<&gtk4::gio::AppLaunchContext>,
    ) {
        Ok(()) => status.set_label(&i18n::t(lang, "ui-project-cloud-model-copied")),
        Err(error) => status.set_label(&i18n::tf(
            lang, "ui-project-cloud-model-open-failed", &[("error", &error.to_string())],
        )),
    }
}

fn open_cloud_model_tag_editor(
    button: &gtk4::Button,
    store: &CloudTagStore,
    key: &CloudModelKey,
    summary: &gtk4::Label,
    price_tiers: (bool, bool),
    lang: Lang,
) {
    let tags = store.borrow().tags(key);
    let imported = store.borrow().automatic_tags(key);
    let model = &key.1;
    let edit_label = i18n::t(lang, "ui-cloud-model-tag-edit");
    let dialog = gtk4::Dialog::builder()
        .title(format!("{edit_label}: {model}"))
        .modal(true)
        .default_width(420)
        .default_height(420)
        .build();
    if let Some(parent) = button.root().and_downcast::<gtk4::Window>() {
        dialog.set_transient_for(Some(&parent));
    }
    let groups = gtk4::Box::new(gtk4::Orientation::Vertical, 10);
    groups.set_margin_top(12);
    groups.set_margin_bottom(12);
    groups.set_margin_start(12);
    groups.set_margin_end(12);
    let scroll = gtk4::ScrolledWindow::builder().vexpand(true).child(&groups).build();
    dialog.content_area().append(&scroll);

    let roles = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
    let role_frame = gtk4::Frame::new(Some(&i18n::t(lang, "ui-cloud-model-role-tags")));
    role_frame.set_child(Some(&roles));
    groups.append(&role_frame);
    let mut choices = Vec::new();
    let (free, paid) = price_tiers;
    for role in ProviderRole::ALL {
        let tag = format!("role:{}", role.label().to_ascii_lowercase());
        let check = gtk4::CheckButton::with_label(&cloud_model_tag_label(lang, &tag));
        let automatic = imported.contains(&tag);
        check.set_active(automatic || tags.contains(&tag));
        check.set_sensitive(!automatic);
        roles.append(&check);
        if !automatic {
            choices.push((tag, check));
        }
    }

    for (group, ids) in CLOUD_MODEL_TAG_GROUPS {
        let label = i18n::t(lang, &format!("ui-cloud-model-tag-group-{group}"));
        let controls = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
        for &id in ids {
            if id == "paid" && !paid {
                continue;
            }
            let text = cloud_model_tag_text(lang, &[id.to_owned()]);
            let check = gtk4::CheckButton::with_label(&text);
            let automatic = match id {
                "free_tier" => free,
                "paid" => paid,
                _ => imported.contains(id),
            };
            check.set_active(automatic || tags.contains(id));
            check.set_sensitive(!automatic);
            controls.append(&check);
            if !automatic {
                choices.push((id.to_owned(), check));
            }
        }
        let frame = gtk4::Frame::new(Some(&label));
        frame.set_child(Some(&controls));
        groups.append(&frame);
    }
    dialog.add_button(&i18n::t(lang, "common-close"), gtk4::ResponseType::Close);
    dialog.add_button(&i18n::t(lang, "common-save"), gtk4::ResponseType::Accept);

    let (store, key) = (store.clone(), key.clone());
    let summary = summary.clone();
    dialog.connect_response(move |dialog, response| {
        if response == gtk4::ResponseType::Accept {
            let tags: Vec<String> = choices.iter().filter(|(_, check)| check.is_active())
                .map(|(id, _)| id.clone()).collect();
            store.borrow_mut().edit(&key, |saved| {
                for (id, _) in &choices {
                    saved.remove(id);
                }
                saved.extend(tags);
            });
            let saved = store.borrow().display_tags(&key);
            show_cloud_model_tags(&summary, lang, &saved);
        }
        dialog.close();
    });
    dialog.present();
}

type CloudModelKey = (String, String);
type ProjectCloudSelections = std::rc::Rc<std::cell::RefCell<BTreeMap<String, project_settings::ProjectCloudSelection>>>;

#[derive(Clone)]
struct CloudModelListItem {
    key: CloudModelKey,
    project: Option<String>,
}

type TagSummaries = BTreeMap<CloudModelKey, gtk4::glib::WeakRef<gtk4::Label>>;

#[derive(PartialEq, Eq)]
struct CloudModelHelpPage {
    id: String,
    label: String,
    models: Vec<String>,
    provider_search_text: String,
}

fn cloud_model_pages(catalog: crate::services::model_help_tags::ModelCatalog) -> Vec<CloudModelHelpPage> {
    catalog.into_iter().filter_map(|(id, (label, models))| {
        if models.is_empty() {
            return None;
        }
        let provider_search_text = format!("{label} {id}").to_lowercase();
        Some(CloudModelHelpPage { id, label, models: models.into_iter().collect(), provider_search_text })
    }).collect()
}

fn cloud_tag_catalog() -> (crate::services::model_help_tags::ModelCatalog, Option<String>) {
    let providers = catalog_providers(".");
    let google_key_env = ["google-aistudio", "gemini"].into_iter()
        .filter_map(|id| providers.get(id))
        .map(|(_, _, form)| form.api_key_env.trim())
        .find(|name| !name.is_empty() && std::env::var_os(name).is_some())
        .map(str::to_owned);
    let catalog = providers.into_iter().filter_map(|(id, (label, local, form))| {
        if local {
            return None;
        }
        let models = form.models.lines().chain([form.model.as_str()])
            .map(str::trim).filter(|model| !model.is_empty()).map(str::to_owned).collect();
        Some((id, (label, models)))
    }).collect();
    (catalog, google_key_env)
}

struct CloudModelMatches {
    provider: usize,
    project: Option<String>,
    models: Vec<usize>,
    selection: std::cell::OnceCell<gtk4::NoSelection>,
}

#[derive(Clone)]
struct CloudModelRowState {
    check: gtk4::CheckButton,
    price_tags: gtk4::Label,
    price: super::free_api_routes::PriceRowWidgets,
    tag_summary: gtk4::Label,
    actions: gtk4::Box,
    edit: gtk4::Button,
    ask: gtk4::Button,
    status: gtk4::Label,
    current: std::rc::Rc<std::cell::RefCell<Option<CloudModelListItem>>>,
    updating: std::rc::Rc<std::cell::Cell<bool>>,
    last_key: std::cell::RefCell<Option<CloudModelKey>>,
}

fn cloud_model_list(
    store: Option<CloudTagStore>,
    prices: std::rc::Rc<std::cell::RefCell<super::free_api_routes::ModelPrices>>,
    summaries: std::rc::Rc<std::cell::RefCell<TagSummaries>>,
    project_selections: ProjectCloudSelections,
    lang: Lang,
) -> gtk4::ListView {
    let factory = gtk4::SignalListItemFactory::new();
    let setup_store = store.clone();
    let setup_project_selections = project_selections.clone();
    factory.connect_setup(move |_, object| {
        let Some(item) = object.downcast_ref::<gtk4::ListItem>() else { return };

        let model_row = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
        model_row.set_margin_top(4);
        model_row.set_margin_start(8);
        model_row.set_margin_end(8);

        let check = gtk4::CheckButton::new();
        if let Some(name) = check.last_child().and_downcast::<gtk4::Label>() {
            name.set_wrap(true);
            name.set_wrap_mode(gtk4::pango::WrapMode::WordChar);
        }
        model_row.append(&check);

        let tag_line = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        let price_tags = gtk4::Label::builder().xalign(0.0).wrap(true).build();
        tag_line.append(&price_tags);
        let price = super::free_api_routes::ModelPrices::create_row();
        model_row.append(&price.row);
        model_row.append(&tag_line);

        let tag_summary = gtk4::Label::builder()
            .xalign(0.0)
            .wrap(true)
            .wrap_mode(gtk4::pango::WrapMode::WordChar)
            .build();
        tag_line.append(&tag_summary);

        let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        let edit = gtk4::Button::with_label(&i18n::t(lang, "ui-cloud-model-tag-edit"));
        edit.set_halign(gtk4::Align::Start);
        let ask = gtk4::Button::with_label(&i18n::t(lang, "ui-cloud-model-tag-ask"));
        actions.append(&edit);
        actions.append(&ask);
        model_row.append(&actions);
        let status = gtk4::Label::builder().xalign(0.0).wrap(true).visible(false).build();
        model_row.append(&status);
        model_row.append(&gtk4::Separator::new(gtk4::Orientation::Horizontal));

        let current = std::rc::Rc::new(std::cell::RefCell::new(None::<CloudModelListItem>));
        let updating = std::rc::Rc::new(std::cell::Cell::new(false));

        {
            let current = current.clone();
            let updating = updating.clone();
            let selections = setup_project_selections.clone();
            check.connect_toggled(move |check| {
                if updating.get() {
                    return;
                }
                let Some(item) = current.borrow().clone() else { return };
                let Some(project) = item.project else { return };
                selections.borrow_mut().entry(project).or_default()
                    .set(&item.key.0, &item.key.1, check.is_active());
            });
        }

        if let Some(store) = setup_store.clone() {
            let edit_store = store.clone();
            let edit_current = current.clone();
            let summary = tag_summary.clone();
            let tiers = price.tiers.clone();
            edit.connect_clicked(move |button| {
                let Some(item) = edit_current.borrow().clone() else { return };
                open_cloud_model_tag_editor(button, &edit_store, &item.key, &summary, tiers.get(), lang);
            });

            let ask_current = current.clone();
            let status = status.clone();
            ask.connect_clicked(move |button| {
                let Some(item) = ask_current.borrow().clone() else { return };
                let tags = store.borrow().display_tags(&item.key);
                let labels = if tags.is_empty() {
                    i18n::t(lang, "ui-cloud-model-tag-none")
                } else {
                    cloud_model_tag_text(lang, &tags)
                };
                let candidates = cloud_model_question_tags(lang);
                let prompt = i18n::tf(
                    lang,
                    "ui-cloud-model-tag-question",
                    &[("provider", &item.key.0), ("model", &item.key.1), ("tags", &labels), ("candidates", &candidates)],
                );
                open_cloud_model_question(button, &prompt, &status, lang);
                status.set_visible(true);
            });
        } else {
            actions.set_visible(false);
            tag_summary.set_visible(false);
        }

        let state = std::rc::Rc::new(CloudModelRowState {
            check,
            price_tags,
            price,
            tag_summary,
            actions,
            edit,
            ask,
            status,
            current,
            updating,
            last_key: std::cell::RefCell::new(None),
        });
        unsafe { model_row.set_data("cloud-model-row-state", state); }
        item.set_child(Some(&model_row));
    });

    let bind_store = store;
    let bind_prices = prices;
    let bind_summaries = summaries;
    let bind_selections = project_selections;
    factory.connect_bind(move |_, object| {
        let Some(item) = object.downcast_ref::<gtk4::ListItem>() else { return };
        let Some(value) = item.item().and_downcast::<gtk4::glib::BoxedAnyObject>() else { return };
        let row = value.borrow::<CloudModelListItem>().clone();
        let Some(root) = item.child().and_downcast::<gtk4::Box>() else { return };
        let Some(state) = (unsafe { root.data::<std::rc::Rc<CloudModelRowState>>("cloud-model-row-state").map(|p| p.as_ref().clone()) }) else { return };

        let key_changed = state.last_key.borrow().as_ref() != Some(&row.key);
        state.current.replace(Some(row.clone()));
        if key_changed {
            state.check.set_label(Some(&row.key.1));
            if let Some(name) = state.check.last_child().and_downcast::<gtk4::Label>() {
                name.set_wrap(true);
                name.set_wrap_mode(gtk4::pango::WrapMode::WordChar);
            }
        }
        state.check.set_sensitive(row.project.is_some());
        let selected = row.project.as_ref().is_some_and(|project| {
            bind_selections.borrow().get(project).is_some_and(|selection| selection.contains(&row.key.0, &row.key.1))
        });
        state.updating.set(true);
        state.check.set_active(selected);
        state.updating.set(false);

        if key_changed {
            bind_prices.borrow_mut().bind(&state.price, &state.price_tags, &row.key.0, &row.key.1, lang);

            if let Some(store) = &bind_store {
                show_cloud_model_tags(&state.tag_summary, lang, &store.borrow().display_tags(&row.key));
                bind_summaries.borrow_mut().insert(row.key.clone(), state.tag_summary.downgrade());
                state.actions.set_visible(true);
                let model = &row.key.1;
                let edit_label = i18n::t(lang, "ui-cloud-model-tag-edit");
                state.edit.update_property(&[gtk4::accessible::Property::Label(&format!("{edit_label}: {model}"))]);
                let ask_label = i18n::t(lang, "ui-cloud-model-tag-ask");
                state.ask.update_property(&[gtk4::accessible::Property::Label(&format!("{ask_label}: {model}"))]);
            } else {
                state.actions.set_visible(false);
                state.tag_summary.set_visible(false);
            }
            state.last_key.replace(Some(row.key.clone()));
        }
        state.status.set_visible(false);
        state.status.set_label("");
    });

    factory.connect_unbind(|_, object| {
        let Some(item) = object.downcast_ref::<gtk4::ListItem>() else { return };
        let Some(root) = item.child().and_downcast::<gtk4::Box>() else { return };
        if let Some(state) = unsafe { root.data::<std::rc::Rc<CloudModelRowState>>("cloud-model-row-state").map(|p| p.as_ref().clone()) } {
            state.current.replace(None);
            state.last_key.replace(None);
        }
    });

    gtk4::ListView::new(None::<gtk4::NoSelection>, Some(factory))
}

pub fn build_cloud_model_help(parent: &gtk4::Window, settings_path: &std::path::PathBuf, lang: Lang,
    active_project: impl Fn() -> Option<String> + 'static,
) -> gtk4::Window {
    let t = i18n::I18n::new(lang);
    let saved = settings::load_settings(settings_path);
    let database = settings_path.parent().and_then(Path::parent).and_then(Path::parent)
        .map(|config| config.join("data").join("help.sql"))
        .unwrap_or_else(|| settings_path.with_file_name("help.sql"));
    let prices = std::rc::Rc::new(std::cell::RefCell::new(super::free_api_routes::ModelPrices::default()));
    let (store, open_error) = match crate::services::model_help_tags::ModelHelpTags::open(&database, &saved) {
        Ok(store) => (Some(std::rc::Rc::new(std::cell::RefCell::new(store))), None),
        Err(error) => (None, Some(error.to_string())),
    };
    let window = gtk4::Window::builder()
        .title(t.text("ui-project-cloud-model-help"))
        .default_width(900)
        .default_height(700)
        .resizable(true)
        .hide_on_close(true)
        .build();
    let header = gtk4::HeaderBar::builder()
        .show_title_buttons(true)
        .decoration_layout(":minimize,maximize,close")
        .build();
    window.set_titlebar(Some(&header));
    let child_window = window.downgrade();
    parent.connect_destroy(move |_| {
        if let Some(window) = child_window.upgrade() {
            window.destroy();
        }
    });

    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    content.set_margin_top(12);
    content.set_margin_bottom(12);
    content.set_margin_start(12);
    content.set_margin_end(12);
    let search_label = t.text("ui-project-cloud-provider-search");
    let search = gtk4::SearchEntry::builder().placeholder_text(&search_label).build();
    search.update_property(&[gtk4::accessible::Property::Label(&search_label)]);
    search.set_hexpand(true);
    let show_sidebar = gtk4::ToggleButton::with_label(&t.text("ui-project-cloud-provider-sidebar"));
    show_sidebar.set_active(true);
    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    toolbar.append(&show_sidebar);
    toolbar.append(&search);
    content.append(&toolbar);

    let active_only = gtk4::CheckButton::with_label(&t.text("ui-cloud-model-tagged-only"));
    let project_picker = crate::ui::combo_box_text();
    let project_label = t.text("ui-project-cloud-filter-project");
    project_picker.update_property(&[gtk4::accessible::Property::Label(&project_label)]);
    project_picker.set_hexpand(true);
    let projects = std::rc::Rc::new(std::cell::RefCell::new(BTreeMap::<String, BTreeSet<String>>::new()));
    project_picker.set_sensitive(false);
    let filters = gtk4::Box::new(gtk4::Orientation::Horizontal, 12);
    filters.append(&active_only);
    filters.append(&project_picker);
    content.append(&filters);

    let route_filters = gtk4::Box::new(gtk4::Orientation::Horizontal, 12);
    let free_routes = gtk4::CheckButton::with_label(&t.text("api-budget-route-free"));
    let paid_routes = gtk4::CheckButton::with_label(&t.text("ui-cloud-model-filter-paid-only"));
    let unknown_routes = gtk4::CheckButton::with_label(&t.text("ui-cloud-model-filter-unknown"));
    route_filters.append(&free_routes);
    route_filters.append(&paid_routes);
    route_filters.append(&unknown_routes);
    content.append(&route_filters);

    let cost_filters = gtk4::Box::new(gtk4::Orientation::Horizontal, 12);
    let cost_filter = |key| {
        let label = t.text(key);
        let picker = crate::ui::combo_box_text();
        picker.update_property(&[gtk4::accessible::Property::Label(&label)]);
        picker.append(Some("all"), &t.text("free-api-cost-all"));
        for tag in ["lowest_cost", "typical_cost", "highest_cost"] {
            picker.append(Some(tag), &super::free_api_routes::cost_tag_label(lang, tag));
        }
        picker.set_active_id(Some("all"));
        cost_filters.append(&super::settings_row(&label, &picker));
        picker
    };
    let input_cost = cost_filter("free-api-input-cost-tag");
    let output_cost = cost_filter("free-api-output-cost-tag");
    content.append(&cost_filters);

    let navigation = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let model_selection = gtk4::Button::with_label(&t.text("ui-cloud-model-nav-selection"));
    let price_tracking = gtk4::Button::with_label(&t.text("ui-cloud-model-nav-price-tracking"));
    navigation.append(&model_selection);
    navigation.append(&price_tracking);
    let budgets = gtk4::Button::with_label(&t.text("api-budget-title"));
    let budget_window = std::cell::RefCell::new(None::<(Option<String>, gtk4::glib::WeakRef<gtk4::Window>)>);
    let help = window.downgrade();
    let active_project = std::rc::Rc::new(active_project);
    let budget_project = active_project.clone();
    budgets.connect_clicked(move |_| {
        let Some(help) = help.upgrade() else { return };
        let project = budget_project();
        if let Some((open_project, open)) = budget_window.borrow().as_ref() {
            if let Some(open) = open.upgrade() {
                if open_project == &project {
                    open.present();
                    return;
                }
                open.close();
            }
        }
        let open = super::api_budgets::present(&help, project.clone(), lang);
        *budget_window.borrow_mut() = Some((project, open.downgrade()));
    });
    navigation.append(&budgets);
    let sidebar = gtk4::ScrolledWindow::builder()
        .min_content_width(300)
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&navigation)
        .build();
    let sidebar_widget = sidebar.downgrade();
    show_sidebar.connect_toggled(move |button| {
        if let Some(sidebar) = sidebar_widget.upgrade() {
            sidebar.set_visible(button.is_active());
        }
    });
    let model_panel = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let pricing_panel = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let views = gtk4::Stack::new();
    views.add_named(&model_panel, Some("model-selection"));
    views.add_named(&pricing_panel, Some("price-tracking"));
    views.set_visible_child_name("model-selection");
    {
        let views = views.downgrade();
        let search = search.downgrade();
        model_selection.connect_clicked(move |_| {
            if let Some(views) = views.upgrade() {
                views.set_visible_child_name("model-selection");
            }
            if let Some(search) = search.upgrade() {
                search.grab_focus();
            }
        });
    }
    {
        let views = views.downgrade();
        let pricing_panel = pricing_panel.downgrade();
        let initialized = std::cell::OnceCell::new();
        let prices = prices.clone();
        let pricing_database = database.clone();
        price_tracking.connect_clicked(move |_| {
            if let (Some(views), Some(panel)) = (views.upgrade(), pricing_panel.upgrade()) {
                initialized.get_or_init(|| {
                    let prices = prices.clone();
                    let reload_database = pricing_database.clone();
                    panel.append(&super::free_api_routes::build(pricing_database.clone(), lang, move || {
                        super::free_api_routes::ModelPrices::reload(&prices, reload_database.clone(), lang);
                    }));
                });
                views.set_visible_child_name("price-tracking");
            }
        });
    }
    let panels = gtk4::Paned::builder()
        .orientation(gtk4::Orientation::Horizontal)
        .vexpand(true)
        .wide_handle(true)
        .position(340)
        .resize_start_child(false)
        .shrink_start_child(false)
        .start_child(&sidebar)
        .end_child(&views)
        .build();
    content.append(&panels);

    super::free_api_routes::ModelPrices::reload(&prices, database.clone(), lang);

    let pager = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let previous = gtk4::Button::with_label(&t.text("ui-project-cloud-provider-previous"));
    let next = gtk4::Button::with_label(&t.text("ui-project-cloud-provider-next"));
    let page_label = gtk4::Label::new(None);
    pager.append(&previous);
    pager.append(&page_label);
    pager.append(&next);
    let save_tags = gtk4::Button::with_label(&t.text("ui-cloud-model-tag-save-all"));
    save_tags.set_sensitive(store.is_some());
    pager.append(&save_tags);
    let update_tags = gtk4::Button::with_label(&t.text("common-refresh"));
    update_tags.set_tooltip_text(Some(&t.text("ui-cloud-model-metadata-refresh")));
    update_tags.update_property(&[gtk4::accessible::Property::Description(&t.text("ui-cloud-model-metadata-refresh"))]);
    update_tags.set_sensitive(store.is_some());
    pager.append(&update_tags);
    let save_status = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    if let Some(error) = open_error {
        save_status.set_label(&i18n::tf(lang, "ui-settings-save-failed", &[("error", &error)]));
    }
    let save_store = store.clone();
    let update_store = store.clone();

    let summaries = std::rc::Rc::new(std::cell::RefCell::new(TagSummaries::new()));
    let project_selections = ProjectCloudSelections::default();
    let model_list = cloud_model_list(store.clone(), prices.clone(), summaries.clone(), project_selections.clone(), lang);
    let scroll = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&model_list)
        .build();
    let provider_label = gtk4::Label::builder().xalign(0.0).wrap(true).css_classes(["heading"]).build();
    model_panel.append(&provider_label);
    model_panel.append(&scroll);
    model_panel.append(&pager);
    model_panel.append(&save_status);

    let metadata_status = gtk4::Label::builder().xalign(0.0).wrap(true).visible(false).build();
    model_panel.append(&metadata_status);
    let catalog = store.as_ref().map(|store| store.borrow().models()).transpose();
    let pages = match catalog {
        Ok(catalog) => cloud_model_pages(catalog.unwrap_or_default()),
        Err(error) => {
            save_status.set_label(&i18n::tf(lang, "ui-settings-save-failed", &[("error", &error.to_string())]));
            Vec::new()
        }
    };
    let empty = gtk4::Label::builder().wrap(true).build();
    model_panel.prepend(&empty);

    let pages = std::rc::Rc::new(std::cell::RefCell::new(pages));
    let shown_page = std::rc::Rc::new(std::cell::Cell::new(None::<usize>));

    let page = std::rc::Rc::new(std::cell::Cell::new(0usize));
    let metadata_reloaded = std::rc::Rc::new(std::cell::Cell::new(false));
    let matches = std::rc::Rc::new(std::cell::RefCell::new(Vec::<CloudModelMatches>::new()));
    let show_page = std::rc::Rc::new({
        let matches = matches.clone();
        let pages = pages.clone();
        let shown_page = shown_page.clone();
        let page = page.clone();
        let prices = prices.clone();
        let summaries = summaries.clone();
        let previous = previous.downgrade();
        let next = next.downgrade();
        let adjustment = scroll.vadjustment();
        move || {
            let (Some(previous), Some(next)) = (previous.upgrade(), next.upgrade()) else { return };
            let matches = matches.borrow();
            let pages = pages.borrow();
            let matching = matches.len();
            let current = page.get().min(matching.saturating_sub(1));
            page.set(current);
            let visible = matches.get(current);
            let next_page = visible.map(|matched| matched.provider);
            shown_page.set(next_page);
            let mut list_changed = false;
            if let Some(matched) = visible {
                let provider = &pages[matched.provider];
                let selection = matched.selection.get_or_init(|| {
                    let items = gtk4::gio::ListStore::new::<gtk4::glib::BoxedAnyObject>();
                    let rows: Vec<_> = matched.models.iter().map(|&index| {
                        gtk4::glib::BoxedAnyObject::new(CloudModelListItem {
                            key: (provider.id.clone(), provider.models[index].clone()),
                            project: matched.project.clone(),
                        })
                    }).collect();
                    items.splice(0, 0, &rows);
                    gtk4::NoSelection::new(Some(items))
                });
                let model = selection.upcast_ref::<gtk4::SelectionModel>();
                if model_list.model().as_ref() != Some(model) {
                    model_list.set_model(Some(selection));
                    provider_label.set_label(&provider.label);
                    list_changed = true;
                }
            } else if model_list.model().is_some() {
                model_list.set_model(None::<&gtk4::NoSelection>);
                list_changed = true;
            }
            scroll.set_visible(visible.is_some());
            provider_label.set_visible(visible.is_some());
            if list_changed {
                summaries.borrow_mut().retain(|_, label| label.upgrade().is_some());
                prices.borrow_mut().prune_rows();
                adjustment.set_value(0.0);
            }
            empty.set_visible(matching == 0);
            if matching == 0 {
                let key = if pages.is_empty() { "ui-cloud-model-metadata-empty" }
                    else { "ui-project-cloud-provider-no-match" };
                empty.set_label(&i18n::t(lang, key));
            }
            page_label.set_visible(matching > 0);
            if matching > 0 {
                page_label.set_label(&format!("{} / {matching}", current + 1));
            }
            previous.set_sensitive(current > 0);
            next.set_sensitive(current + 1 < matching);
        }
    });
    let refresh = std::rc::Rc::new({
        let metadata_reloaded = metadata_reloaded.clone();
        let pages = pages.clone();
        let matches = matches.clone();
        let shown_page = shown_page.clone();
        let prices = prices.clone();
        let projects = projects.clone();
        let page = page.clone();
        let show_page = show_page.clone();
        let search = search.downgrade();
        let active_only = active_only.downgrade();
        let free_routes = free_routes.downgrade();
        let paid_routes = paid_routes.downgrade();
        let unknown_routes = unknown_routes.downgrade();
        let input_cost = input_cost.downgrade();
        let output_cost = output_cost.downgrade();
        let project_picker = project_picker.downgrade();
        let tag_search_labels = std::cell::RefCell::new(BTreeMap::<String, String>::new());
        move |keep_provider: bool| {
            let (Some(search), Some(active_only), Some(project_picker)) =
                (search.upgrade(), active_only.upgrade(), project_picker.upgrade())
            else {
                return;
            };
            let today = crate::services::free_api_routes::current_price_date();
            if metadata_reloaded.replace(false) {
                if let Some(store) = &store {
                    let store = store.borrow();
                    summaries.borrow_mut().retain(|key, label| {
                        if let Some(label) = label.upgrade() {
                            show_cloud_model_tags(&label, lang, &store.display_tags(key));
                            true
                        } else {
                            false
                        }
                    });
                }
            }
            {
                let mut matches = matches.borrow_mut();
                let free_selected = free_routes.upgrade().is_some_and(|check| check.is_active());
                prices.borrow_mut().set_free_only(free_selected, lang);
                let paid_selected = paid_routes.upgrade().is_some_and(|check| check.is_active());
                let unknown_selected = unknown_routes.upgrade().is_some_and(|check| check.is_active());
                let input_tag = input_cost.upgrade().and_then(|picker| picker.active_id());
                let output_tag = output_cost.upgrade().and_then(|picker| picker.active_id());
                let input_tag = input_tag.as_deref().filter(|id| *id != "all");
                let output_tag = output_tag.as_deref().filter(|id| *id != "all");
                let selected_project = project_picker.active_id().map(|id| id.to_string());
                let projects = projects.borrow();
                let active_providers = selected_project.as_deref().and_then(|path| projects.get(path));
                let query = search.text().trim().to_lowercase();
                let prices = prices.borrow();
                let store = store.as_ref().map(|store| store.borrow());
                let mut tag_search_labels = tag_search_labels.borrow_mut();
                let mut previous: BTreeMap<(usize, Vec<usize>), _> = std::mem::take(&mut *matches).into_iter()
                    .map(|matched| ((matched.provider, matched.models.clone()), matched)).collect();
                for (index, provider) in pages.borrow().iter().enumerate() {
                    if active_only.is_active() && !active_providers.is_some_and(|ids| ids.contains(&provider.id)) {
                        continue;
                    }
                    let provider_matches = provider.provider_search_text.contains(&query);
                    let matched_models: Vec<_> = provider.models.iter().enumerate().filter_map(|(model_index, model)| {
                        if !prices.matches_route_tiers(&provider.id, model, free_selected, paid_selected, unknown_selected)
                            || !prices.matches_cost_tags(&provider.id, model, &today, input_tag, output_tag)
                        {
                            return None;
                        }
                        let matched = provider_matches || model.to_lowercase().contains(&query)
                            || prices.matches_price_tag(&provider.id, model, &query, lang)
                            || store.as_ref().is_some_and(|store| {
                                let key = (provider.id.clone(), model.clone());
                                store.matches_tag(&key, |tag| {
                                    if tag.contains(&query) {
                                        return true;
                                    }
                                    if let Some(label) = tag_search_labels.get(tag) {
                                        return label.contains(&query);
                                    }
                                    let label = cloud_model_tag_label(lang, tag).to_lowercase();
                                    let matches = label.contains(&query);
                                    tag_search_labels.insert(tag.to_owned(), label);
                                    matches
                                })
                            });
                        matched.then_some(model_index)
                    }).collect();
                    if !matched_models.is_empty() {
                        const MODEL_PAGE_SIZE: usize = 120;
                        for chunk in matched_models.chunks(MODEL_PAGE_SIZE) {
                            let models = chunk.to_vec();
                            let selection = previous.remove(&(index, models.clone()))
                                .filter(|matched| matched.project == selected_project)
                                .map_or_else(std::cell::OnceCell::new, |matched| matched.selection);
                            matches.push(CloudModelMatches {
                                provider: index, project: selected_project.clone(), models, selection,
                            });
                        }
                    }
                }
                if keep_provider {
                    if let Some(index) = shown_page.get().and_then(|provider| {
                        matches.iter().position(|matched| matched.provider == provider)
                    }) {
                        page.set(index);
                    }
                } else {
                    page.set(0);
                }
            }
            show_page();
        }
    });
    {
        let (loading, label) = cloud_model_loading_window(&window, lang);
        label.set_label(&i18n::t(lang, "ui-cloud-model-loading-filtering"));
        let refresh = refresh.clone();
        gtk4::glib::idle_add_local_once(move || {
            refresh(false);
            loading.close();
        });
    }
    let reset_filters: std::rc::Rc<dyn Fn()> = {
        let refresh = refresh.clone();
        std::rc::Rc::new(move || refresh(false))
    };
    if let Some(store) = save_store {
        let status = save_status.downgrade();
        let refresh = refresh.clone();
        let metadata_reloaded = metadata_reloaded.clone();
        let picker = project_picker.downgrade();
        let selections = project_selections.clone();
        save_tags.connect_clicked(move |_| {
            let result = (|| -> Result<(), Box<dyn std::error::Error>> {
                store.borrow_mut().save()?;
                if let Some(path) = picker.upgrade().and_then(|picker| picker.active_id()) {
                    if let Some(selection) = selections.borrow_mut().get_mut(path.as_str()) {
                        selection.save(path.as_str())?;
                    }
                }
                Ok(())
            })();
            let Some(status) = status.upgrade() else { return };
            match result {
                Ok(()) => {
                    status.set_label(&i18n::t(lang, "ui-cloud-model-tag-saved"));
                    metadata_reloaded.set(true);
                    refresh(true);
                }
                Err(error) => status.set_label(&i18n::tf(
                    lang, "ui-settings-save-failed", &[("error", &error.to_string())],
                )),
            }
        });
    }
    if let Some(store) = update_store {
        let matches = matches.clone();
        let status = metadata_status.downgrade();
        let refresh = std::rc::Rc::downgrade(&refresh);
        let window_for_update = window.downgrade();
        let prices_for_refresh = prices.clone();
        update_tags.connect_clicked(move |button| {
            let Some(_status_widget) = status.upgrade() else { return };
            let mut dialog_builder = gtk4::Window::builder()
                .title(i18n::t(lang, "ui-cloud-model-refresh-dialog-title"))
                .modal(true)
                .default_width(360)
                .resizable(false);
            if let Some(parent) = window_for_update.upgrade() {
                dialog_builder = dialog_builder.transient_for(&parent);
            }
            let dialog = dialog_builder.build();
            let body = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
            body.set_margin_top(12);
            body.set_margin_bottom(12);
            body.set_margin_start(12);
            body.set_margin_end(12);
            let free_cb = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-cloud-model-refresh-free"));
            let paid_cb = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-cloud-model-refresh-paid"));
            let unknown_cb = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-cloud-model-refresh-unknown"));
            let tags_cb = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-cloud-model-refresh-tags"));
            let prices_cb = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-cloud-model-refresh-prices"));
            for cb in [&free_cb, &paid_cb, &unknown_cb, &tags_cb, &prices_cb] { cb.set_active(true); }
            for cb in [&free_cb, &paid_cb, &unknown_cb, &tags_cb, &prices_cb] { body.append(cb); }
            let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
            actions.set_halign(gtk4::Align::End);
            let cancel = gtk4::Button::with_label(&i18n::t(lang, "common-cancel"));
            let run = gtk4::Button::with_label(&i18n::t(lang, "ui-cloud-model-refresh-run"));
            run.add_css_class("suggested-action");
            for check in [&free_cb, &paid_cb, &unknown_cb, &tags_cb, &prices_cb] {
                let checks = [
                    free_cb.downgrade(), paid_cb.downgrade(), unknown_cb.downgrade(),
                    tags_cb.downgrade(), prices_cb.downgrade(),
                ];
                let run = run.downgrade();
                check.connect_toggled(move |_| {
                    let active = checks.each_ref().map(|check| {
                        check.upgrade().is_some_and(|check| check.is_active())
                    });
                    if let Some(run) = run.upgrade() {
                        run.set_sensitive((active[0] || active[1] || active[2]) && (active[3] || active[4]));
                    }
                });
            }
            actions.append(&cancel);
            actions.append(&run);
            body.append(&actions);
            dialog.set_child(Some(&body));

            let dialog_close = dialog.downgrade();
            cancel.connect_clicked(move |_| { if let Some(d) = dialog_close.upgrade() { d.close(); } });

            let dialog_run = dialog.downgrade();
            let status = status.clone();
            let button = button.clone();
            let store = std::rc::Rc::downgrade(&store);
            let refresh = refresh.clone();
            let pages = pages.clone();
            let shown_page = shown_page.clone();
            let matches = matches.clone();
            let metadata_reloaded = metadata_reloaded.clone();
            let window = window_for_update.clone();
            let database = database.clone();
            let prices = prices_for_refresh.clone();
            run.connect_clicked(move |_| {
                let do_tags = tags_cb.is_active();
                let do_prices = prices_cb.is_active();
                let scope = crate::services::free_api_routes::RefreshScope {
                    free: free_cb.is_active(),
                    paid: paid_cb.is_active(),
                    unknown: unknown_cb.is_active(),
                };
                if let Some(d) = dialog_run.upgrade() { d.close(); }
                if scope.is_empty() || (!do_tags && !do_prices) {
                    return;
                }

                let parent = window.upgrade();
                let (progress, progress_label) = if let Some(parent) = &parent {
                    let (w, l) = cloud_model_loading_window(parent, lang);
                    (Some(w), Some(l))
                } else {
                    (None, None)
                };

                if let Some(label) = &progress_label {
                    let stage = match (do_tags, do_prices) {
                        (true, true) => "ui-cloud-model-refresh-stage-all",
                        (_, true) => "ui-cloud-model-refresh-stage-prices",
                        _ => "ui-cloud-model-refresh-stage-tags",
                    };
                    label.set_label(&i18n::t(lang, stage));
                }
                if let Some(status) = status.upgrade() {
                    status.set_visible(false);
                }
                button.set_sensitive(false);

                let receiver = crate::services::model_help_tags::ModelHelpTags::refresh_catalog(
                    database.clone(), scope, do_tags, do_prices, cloud_tag_catalog,
                );
                let prices = prices.clone();
                let database = database.clone();
                let button = button.downgrade();
                let status = status.clone();
                let refresh = refresh.clone();
                let pages = pages.clone();
                let shown_page = shown_page.clone();
                let matches = matches.clone();
                let metadata_reloaded = metadata_reloaded.clone();
                let store = store.clone();
                let started = std::time::Instant::now();
                gtk4::glib::timeout_add_local(std::time::Duration::from_millis(150), move || {
                    use gtk4::glib::ControlFlow;
                    use std::sync::mpsc::TryRecvError;

                    let (Some(button), Some(status), Some(store), Some(refresh)) =
                        (button.upgrade(), status.upgrade(), store.upgrade(), refresh.upgrade())
                    else {
                        return ControlFlow::Break;
                    };
                    let mut errors = match receiver.try_recv() {
                        Ok(errors) => errors,
                        Err(TryRecvError::Empty) if started.elapsed() <= std::time::Duration::from_secs(120) => {
                            return ControlFlow::Continue;
                        }
                        Err(_) => {
                            button.set_sensitive(true);
                            status.set_label(&i18n::t(lang, "ui-cloud-model-metadata-failed"));
                            status.set_visible(true);
                            if let Some(w) = progress.as_ref() { w.close(); }
                            return ControlFlow::Break;
                        }
                    };
                    if do_prices {
                        super::free_api_routes::ModelPrices::reload(&prices, database.clone(), lang);
                    }
                    let button = button.clone();
                    let store = store.clone();
                    let refresh = refresh.clone();
                    let pages = pages.clone();
                    let shown_page = shown_page.clone();
                    let matches = matches.clone();
                    let metadata_reloaded = metadata_reloaded.clone();
                    let progress_for_apply = progress.clone();
                    let mut apply = move || {
                        let catalog = {
                            let mut store = store.borrow_mut();
                            store.reload_automatic().and_then(|()| store.models())
                        };
                        match catalog {
                            Ok(catalog) => {
                                let new_pages = cloud_model_pages(catalog);
                                {
                                    let mut pages = pages.borrow_mut();
                                    if *pages != new_pages {
                                        let provider = shown_page.get().and_then(|index| pages.get(index));
                                        let current = provider.and_then(|provider| {
                                            new_pages.iter().position(|page| page.id == provider.id)
                                        });
                                        shown_page.set(current);
                                        matches.borrow_mut().clear();
                                        *pages = new_pages;
                                    }
                                }
                                metadata_reloaded.set(true);
                                refresh(true);
                            }
                            Err(error) => errors.push(error.to_string()),
                        }
                        button.set_sensitive(true);
                        if let Some(w) = progress_for_apply.as_ref() { w.close(); }
                        if !errors.is_empty() {
                            status.set_label(&format!("{}\n{}", i18n::t(lang, "ui-cloud-model-metadata-failed"), errors.join("\n")));
                            status.set_visible(true);
                        }
                    };
                    gtk4::glib::idle_add_local_once(move || {
                        apply();
                    });
                    ControlFlow::Break
                });
            });
            dialog.present();
        });
    }
    let on_price_reload: std::rc::Rc<dyn Fn()> = {
        let refresh = refresh.clone();
        std::rc::Rc::new(move || refresh(true))
    };
    prices.borrow_mut().on_reload = Some(std::rc::Rc::downgrade(&on_price_reload));

    {
        let reset_filters = reset_filters.clone();
        search.connect_search_changed(move |_| reset_filters());
    }
    for (check, other) in [(&free_routes, &paid_routes), (&paid_routes, &free_routes)] {
        let reset_filters = reset_filters.clone();
        let other = other.downgrade();
        check.connect_toggled(move |check| {
            if let Some(other) = other.upgrade().filter(|other| check.is_active() && other.is_active()) {
                // The other control's toggled handler applies the final selection.
                other.set_active(false);
            } else {
                reset_filters();
            }
        });
    }
    {
        let reset_filters = reset_filters.clone();
        unknown_routes.connect_toggled(move |_| reset_filters());
    }
    for picker in [&input_cost, &output_cost] {
        let reset_filters = reset_filters.clone();
        picker.connect_changed(move |_| reset_filters());
    }
    {
        let show_page = show_page.clone();
        let page = page.clone();
        let window = window.downgrade();
        previous.connect_clicked(move |_| {
            page.set(page.get().saturating_sub(1));
            let Some(show_page) = Some(show_page.clone()) else { return; };
            if let Some(window) = window.upgrade() {
                let (loading, label) = cloud_model_loading_window(&window, lang);
                label.set_label(&i18n::t(lang, "ui-cloud-model-loading-page"));
                gtk4::glib::idle_add_local_once(move || {
                    show_page();
                    loading.close();
                });
            } else {
                show_page();
            }
        });
    }
    {
        let reset_filters = reset_filters.clone();
        active_only.connect_toggled(move |_| reset_filters());
    }
    let project_changed = {
        let reset_filters = reset_filters.clone();
        project_picker.connect_changed(move |_| reset_filters())
    };
    {
        let picker = project_picker.downgrade();
        let active_only = active_only.downgrade();
        window.connect_show(move |_| {
            let (Some(picker), Some(active_only)) = (picker.upgrade(), active_only.upgrade()) else {
                return;
            };
            let selected = picker.active_id().map(|id| id.to_string());
            let active_project = active_project();
            let mut saved = project_settings::saved_projects();
            if let Some(path) = active_project.as_deref().filter(|path| !path.is_empty()) {
                if !saved.iter().any(|settings| settings.path == path) {
                    saved.push(project_settings::load_project_settings(path));
                }
            }
            {
                let mut selections = project_selections.borrow_mut();
                let mut changed = false;
                for project in &saved {
                    changed |= selections.entry(project.path.clone()).or_default()
                        .load(project.provider_model_candidates.clone());
                }
                if changed {
                    matches.borrow_mut().clear();
                }
            }
            *projects.borrow_mut() = saved.iter().map(|project| {
                let providers = project.provider_modes.keys()
                    .chain(project.node_pool_selection.iter().flatten())
                    .cloned().collect();
                (project.path.clone(), providers)
            }).collect();
            picker.block_signal(&project_changed);
            picker.remove_all();
            for project in &saved {
                picker.append(Some(&project.path), &project.name);
            }
            if !selected.as_deref().is_some_and(|id| picker.set_active_id(Some(id)))
                && !active_project.as_deref().is_some_and(|id| picker.set_active_id(Some(id))) {
                picker.set_active((!saved.is_empty()).then_some(0));
            }
            picker.unblock_signal(&project_changed);
            picker.set_sensitive(!saved.is_empty());
            if saved.is_empty() {
                active_only.set_active(false);
            }
            active_only.set_sensitive(!saved.is_empty());
            on_price_reload();
        });
    }
    {
        let show_page = show_page.clone();
        let page = page.clone();
        let window = window.downgrade();
        next.connect_clicked(move |_| {
            page.set(page.get() + 1);
            if let Some(window) = window.upgrade() {
                let (loading, label) = cloud_model_loading_window(&window, lang);
                label.set_label(&i18n::t(lang, "ui-cloud-model-loading-page"));
                let show_page = show_page.clone();
                gtk4::glib::idle_add_local_once(move || {
                    show_page();
                    loading.close();
                });
            } else {
                show_page();
            }
        });
    }
    window.set_child(Some(&content));
    window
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
    let mut providers: BTreeMap<String, (String, bool, router_drafts::RouterForm)> = BTreeMap::new();
    for dir in [Some(catalog_dir), router_drafts::ui_drafts_dir()]
        .into_iter()
        .flatten()
    {
        for entry in router_drafts::list_directory(&dir).unwrap_or_default() {
            if let Ok((mut form, value)) = router_drafts::load_form(&entry.path) {
                if !matches!(
                    form.research_status.as_str(),
                    "checked" | "verified_with_account_limits"
                ) {
                    // Keep any previously loaded checked/verified provider entry.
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
                    if let Some(base) = entry.path.parent() {
                        if let Some(path) = crate::services::templates::local_error_template_path(&form.error_template, base)
                            .and_then(|path| std::path::absolute(path).ok())
                        {
                            form.error_template = path.to_string_lossy().into_owned();
                        }
                    }
                    let key = form.id.clone();
                    if let Some((_existing_label, existing_local, existing_form)) = providers.get_mut(&key) {
                        let mut merged: Vec<String> = existing_form.models.lines().map(str::trim).filter(|m| !m.is_empty()).map(str::to_owned).collect();
                        for model in form.models.lines().map(str::trim).filter(|m| !m.is_empty()) {
                            if !merged.iter().any(|m| m == model) {
                                merged.push(model.to_owned());
                            }
                        }
                        if !form.model.trim().is_empty() && !merged.iter().any(|m| m == form.model.trim()) {
                            merged.push(form.model.trim().to_owned());
                        }
                        existing_form.models = merged.join("\n");
                        if existing_form.model.trim().is_empty() && !form.model.trim().is_empty() {
                            existing_form.model = form.model.clone();
                        }
                        *existing_local = *existing_local || local;
                    } else {
                        providers.insert(key, (label, local, form));
                    }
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
            let mut form = providers
                .get("ollama")
                .map(|(_, _, form)| form.clone())
                .unwrap_or_default();
            form.base_url.clone_from(&profile.base_url);
            if let Some(model) = profile
                .primary_model
                .as_deref()
                .map(str::trim)
                .filter(|model| !model.is_empty())
            {
                form.model = model.to_owned();
            }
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

    let saved = project_settings::load_project_settings(project);
    for (id, instance) in &saved.local_instances {
        if let Some((label, true, template)) = providers.get(&instance.engine) {
            providers.insert(
                id.clone(),
                (
                    instance_label(label, instance.number),
                    true,
                    local_instance_form(template, instance),
                ),
            );
        }
    }
    for (id, model) in &saved.provider_models {
        if let Some((_, true, form)) = providers.get_mut(id) {
            apply_model_override(form, Some(model));
        }
    }
    providers
}

pub fn context_window_choices(project: &str) -> BTreeMap<String, (String, BTreeSet<String>)> {
    let mut choices: BTreeMap<String, (String, BTreeSet<String>)> = catalog_providers(project)
        .into_iter()
        .map(|(id, (label, _, form))| {
            let models = form.models.lines().chain([form.model.as_str()])
                .map(str::trim).filter(|model| !model.is_empty()).map(str::to_owned).collect();
            (id, (label, models))
        })
        .collect();
    let saved = project_settings::load_project_settings(project);
    let global = crate::services::settings::load_global_settings();
    let core_config_path = if !saved.core_config_path.trim().is_empty() {
        saved.core_config_path.trim().to_string()
    } else {
        global.core_config_path.trim().to_string()
    };
    let paths = if core_config_path.is_empty() {
        let cwd = std::env::current_dir().unwrap_or_default();
        [cwd, Path::new(project).to_owned()].into_iter()
            .flat_map(|dir| [dir.join("config.toml"), dir.join("pyproject.toml")])
            .chain(dirs::config_dir().map(|dir| dir.join("forgepath/config.toml")))
            .collect::<Vec<_>>()
    } else {
        vec![Path::new(&core_config_path).to_owned()]
    };
    for path in paths {
        let Some(mut config) = std::fs::read_to_string(&path).ok().and_then(|text| text.parse::<toml::Value>().ok()) else {
            continue;
        };
        if path.file_name().is_some_and(|name| name == "pyproject.toml") {
            let Some(section) = config.get("tool").and_then(|tool| tool.get("forgepath")) else {
                continue;
            };
            config = section.clone();
        }
        if let Some(providers) = config.get("providers").and_then(toml::Value::as_table) {
            for (id, endpoint) in providers {
                let (_, models) = choices.entry(id.clone()).or_insert_with(|| (id.clone(), BTreeSet::new()));
                models.extend(endpoint.get("model").and_then(toml::Value::as_str).map(str::to_owned));
                if let Some(list) = endpoint.get("models").and_then(toml::Value::as_array) {
                    models.extend(list.iter().filter_map(toml::Value::as_str).map(str::to_owned));
                }
                if let Some(windows) = endpoint.get("model_context_windows").and_then(toml::Value::as_table) {
                    models.extend(windows.keys().cloned());
                }
            }
        }
        if let Some(nodes) = config.get("nodes").and_then(toml::Value::as_table) {
            for (id, node) in nodes {
                if let Some(models) = node.get("models").and_then(toml::Value::as_array) {
                    let (_, ids) = choices.entry(id.clone()).or_insert_with(|| (id.clone(), BTreeSet::new()));
                    ids.extend(models.iter().filter_map(toml::Value::as_str).map(str::to_owned));
                }
            }
        }
        break;
    }
    choices
}

/// Build a provider form for a project local connection.
///
/// The engine template supplies protocol/limit defaults; the connection supplies
/// its own address. Model overrides are applied separately from
/// `ProjectUiSettings::provider_models`.
pub(crate) fn local_instance_form(
    template: &router_drafts::RouterForm,
    instance: &project_settings::LocalInstance,
) -> router_drafts::RouterForm {
    let mut form = template.clone();
    form.base_url.clone_from(&instance.address);
    form
}

/// Apply a non-empty project model override to a provider form.
fn apply_model_override(form: &mut router_drafts::RouterForm, model: Option<&str>) {
    let model = model.map(str::trim).filter(|model| !model.is_empty());
    if let Some(model) = model {
        form.model = model.to_owned();
    }
}

fn instance_label(engine_label: &str, number: u32) -> String {
    format!("{engine_label} {number}")
}

fn local_ollama_id(profile: &crate::services::cloud_profiles::CloudProfile) -> String {
    format!("local:ollama:{}", profile.base_url.trim_end_matches('/'))
}

const ROUTING_ROLES: [(ProviderRole, &str); 5] = [
    (ProviderRole::Planner, "planner"),
    (ProviderRole::Coder, "coder"),
    (ProviderRole::Reviewer, "reviewer"),
    (ProviderRole::Tester, "tester"),
    (ProviderRole::Security, "security"),
];

const AUTO_BACKUP_LINK: &str = "auto-backup:";

pub fn sync_backup_graph(settings: &mut project_settings::ProjectUiSettings) -> Result<(), String> {
    use crate::domain::graph::{Link, Node, Port, PortSide};

    // Keep node-mode providers routable even if they were only selected by mode/role.
    let mut missing_nodes: Vec<String> = settings
        .provider_modes
        .iter()
        .filter(|(id, mode)| **mode == ProviderMode::Node && !settings.role_backup_services.values().any(|ids| ids.iter().any(|existing| existing == *id)) && !settings.backup_services.iter().any(|existing| existing == *id))
        .map(|(id, _)| id.clone())
        .collect();
    missing_nodes.sort();
    for id in &missing_nodes {
        let role = match settings.provider_roles.get(id).copied().unwrap_or_default() {
            project_settings::ProviderRole::Planner => "planner",
            project_settings::ProviderRole::Coder => "coder",
            project_settings::ProviderRole::Reviewer => "reviewer",
            project_settings::ProviderRole::Tester => "tester",
            project_settings::ProviderRole::Security => "security",
        };
        let ids = settings.role_backup_services.entry(role.to_owned()).or_default();
        if !ids.iter().any(|existing| existing == id) {
            ids.push(id.clone());
        }
    }
    settings.backup_services.extend(missing_nodes);

    settings
        .routing_graph
        .links
        .retain(|link| !link.id.starts_with(AUTO_BACKUP_LINK));
    if !settings
        .backup_services
        .iter()
        .any(|id| settings.provider_modes.get(id) == Some(&ProviderMode::Node))
    {
        return Ok(());
    }
    let manual = graph_chains(settings)?;
    let mut graph = with_role_entries(std::mem::take(&mut settings.routing_graph));
    for (role, name) in ROUTING_ROLES {
        let start = format!("role:{name}");
        let mut previous = manual
            .get(name)
            .and_then(|chain| chain.last())
            .cloned()
            .unwrap_or(start);
        for id in &settings.backup_services {
            if settings.provider_modes.get(id) != Some(&ProviderMode::Node)
                || settings.provider_roles.get(id).copied().unwrap_or_default() != role
                || manual.get(name).is_some_and(|chain| chain.contains(id))
            {
                continue;
            }
            if !graph.nodes.iter().any(|node| node.id == *id) {
                let title = settings
                    .local_instances
                    .get(id)
                    .map(|instance| instance_label(&instance.engine, instance.number))
                    .unwrap_or_else(|| id.clone());
                graph.nodes.push(Node {
                    id: id.clone(),
                    title,
                    x: 300.0,
                    y: 40.0
                        + graph
                            .nodes
                            .iter()
                            .filter(|node| !node.id.starts_with("role:"))
                            .count() as f64
                            * 112.0,
                    ports: [(PortSide::In, "in"), (PortSide::Out, "out")]
                        .into_iter()
                        .map(|(side, label)| Port {
                            id: format!("{id}:{label}"),
                            side,
                            label: label.into(),
                            kind: "provider".into(),
                        })
                        .collect(),
                });
            }
            let port = |node: &str, side| {
                graph
                    .nodes
                    .iter()
                    .find(|item| item.id == node)
                    .and_then(|item| item.ports.iter().find(|port| port.side == side))
                    .map(|port| port.id.clone())
                    .ok_or_else(|| format!("Missing routing port: {node}"))
            };
            graph.links.push(Link {
                id: format!("{AUTO_BACKUP_LINK}{id}"),
                from_port: port(&previous, PortSide::Out)?,
                to_port: port(id, PortSide::In)?,
                order: None,
            });
            previous = id.clone();
        }
    }
    settings.routing_graph = graph;
    graph_chains(settings).map(|_| ())
}

pub fn graph_chains(
    settings: &project_settings::ProjectUiSettings,
) -> Result<BTreeMap<&'static str, Vec<String>>, String> {
    use crate::domain::graph::PortSide;

    let graph = &settings.routing_graph;
    let mut next = BTreeMap::new();
    for link in &graph.links {
        let (from, output) = graph
            .find_port(&link.from_port)
            .ok_or("Missing graph output")?;
        let (to, input) = graph
            .find_port(&link.to_port)
            .ok_or("Missing graph input")?;
        if output.side != PortSide::Out
            || input.side != PortSide::In
            || next.insert(from.id.as_str(), to.id.as_str()).is_some()
        {
            return Err("Each routing graph node must have at most one outgoing connection".into());
        }
    }

    let mut chains = BTreeMap::new();
    let mut used = std::collections::BTreeSet::new();
    for (role, name) in ROUTING_ROLES {
        let start = format!("role:{name}");
        let mut current = start.as_str();
        while let Some(&id) = next.get(current) {
            if !used.insert(id) {
                return Err(format!("Repeated node in routing graph: {id}"));
            }
            if settings.provider_modes.get(id) != Some(&ProviderMode::Node)
                || settings.provider_roles.get(id).copied().unwrap_or_default() != role
            {
                return Err(format!(
                    "{id}: select Node mode and the {} role",
                    role.label()
                ));
            }
            chains
                .entry(name)
                .or_insert_with(Vec::new)
                .push(id.to_owned());
            current = id;
        }
    }
    if used.len() != graph.links.len() {
        return Err("Connect every routing link to a role entry and remove any cycles".into());
    }
    Ok(chains)
}

pub fn with_role_entries(mut graph: crate::domain::graph::Graph) -> crate::domain::graph::Graph {
    use crate::domain::graph::{Node, Port, PortSide};
    for (index, (role, name)) in ROUTING_ROLES.into_iter().enumerate() {
        let id = format!("role:{name}");
        if !graph.nodes.iter().any(|node| node.id == id) {
            graph.nodes.push(Node {
                title: role.label().into(),
                ports: vec![Port {
                    id: format!("{id}:out"),
                    side: PortSide::Out,
                    label: "Route".into(),
                    kind: "provider".into(),
                }],
                id,
                x: 40.0,
                y: 40.0 + index as f64 * 112.0,
            });
        }
    }
    graph
}

pub fn core_config_source(project: &str, explicit: Option<&str>) -> Result<std::path::PathBuf, String> {
    let cwd = std::env::current_dir().map_err(|error| error.to_string())?;
    if let Some(path) = explicit {
        Ok(cwd.join(path))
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
                            .and_then(|text| text.parse::<toml::Value>().ok())
                            .is_some_and(|value| {
                                value
                                    .get("tool")
                                    .and_then(|tool| tool.get("forgepath"))
                                    .is_some()
                            }))
            })
            .ok_or_else(|| "No Forgepath configuration found for the project run".into())
    }
}

pub fn project_run_config(
    project: &str,
) -> Result<(Option<String>, Option<tempfile::NamedTempFile>, bool, bool), String> {
    use std::io::Write;
    use toml::Value;

    let saved = project_settings::load_project_settings(project);
    let global = crate::services::settings::load_global_settings();
    // Project-specific config path wins; global is a backward-compat fallback.
    let effective_core_config_path = if !saved.core_config_path.trim().is_empty() {
        saved.core_config_path.trim().to_string()
    } else {
        global.core_config_path.trim().to_string()
    };
    let explicit = (!effective_core_config_path.is_empty()).then_some(effective_core_config_path);
    let mut chains = BTreeMap::<&str, Vec<&String>>::new();
    for (id, mode) in &saved.provider_modes {
        if *mode != ProviderMode::Normal {
            continue;
        }
        let role = match saved.provider_roles.get(id).copied().unwrap_or_default() {
            ProviderRole::Planner => "planner",
            ProviderRole::Coder => "coder",
            ProviderRole::Reviewer => "reviewer",
            ProviderRole::Tester => "tester",
            ProviderRole::Security => "security",
        };
        chains.entry(role).or_default().push(id);
    }
    // Per-role backup services can add the same provider to multiple role chains.
    for (role, ids) in &saved.role_backup_services {
        let chain = chains.entry(role.as_str()).or_default();
        for id in ids {
            if !chain.iter().any(|existing| existing.as_str() == id.as_str()) {
                chain.push(id);
            }
        }
    }
    if let Some(planner) = chains.get_mut("planner") {
        planner.sort_by_key(|id| {
            if *id == &saved.direct_provider {
                0
            } else if *id == &saved.fallback_provider {
                1
            } else {
                2
            }
        });
    }
    let graph_routes = graph_chains(&saved)?;
    for (role, nodes) in &graph_routes {
        let chain = chains.entry(role).or_default();
        for id in nodes.iter() {
            if !chain.iter().any(|existing| existing.as_str() == id.as_str()) {
                chain.push(id);
            }
        }
    }
    for (role, ids) in chains.iter_mut() {
        let role_order = saved.role_backup_services.get(*role);
        ids.sort_by_key(|id| {
            role_order
                .and_then(|list| list.iter().position(|backup| backup == *id))
                .or_else(|| saved.backup_services.iter().position(|backup| backup == *id))
                .map_or(0, |position| position + 1)
        });
        // Avoid consecutive duplicates in router queue.
        let mut deduped: Vec<&String> = Vec::new();
        for id in ids.iter().copied() {
            if deduped.last().is_some_and(|last| last.as_str() == id.as_str()) {
                continue;
            }
            deduped.push(id);
        }
        *ids = deduped;
    }
    let mut tester_model = chains.contains_key("tester");
    let mut orchestrate = tester_model || chains.contains_key("security");
    let ui_settings = settings::default_settings_file()
        .map(|path| settings::load_settings(&path))
        .unwrap_or_default();
    let routing_state_db = if !ui_settings.routing_state_db.trim().is_empty() { ui_settings.routing_state_db.clone() } else { saved.routing_state_db.clone() };
    let prompt_guard_enabled = ui_settings.prompt_guard_enabled.or(saved.prompt_guard_enabled);
    let tool_loop_default = ui_settings.tool_loop_default || saved.tool_loop_default;
    let hot_reload = ui_settings.hot_reload || saved.hot_reload;
    let auto_sync_models = if !ui_settings.auto_sync_models.trim().is_empty() { ui_settings.auto_sync_models.clone() } else { saved.auto_sync_models.clone() };
    let max_quota_attempts_per_account = ui_settings.max_quota_attempts_per_account.or(saved.max_quota_attempts_per_account);
    let rate_limits_enabled = ui_settings.rate_limits_enabled || saved.rate_limits_enabled;
    let run_shell_enabled = ui_settings.run_shell_enabled || saved.run_shell_enabled;
    let run_shell_mode = if !ui_settings.run_shell_mode.trim().is_empty() { ui_settings.run_shell_mode.clone() } else { saved.run_shell_mode.clone() };
    let run_shell_runner = if !ui_settings.run_shell_runner.trim().is_empty() { ui_settings.run_shell_runner.clone() } else { saved.run_shell_runner.clone() };
    let run_shell_sandbox_profile = if !ui_settings.run_shell_sandbox_profile.trim().is_empty() { ui_settings.run_shell_sandbox_profile.clone() } else { saved.run_shell_sandbox_profile.clone() };
    let run_shell_sandbox_runner = if !ui_settings.run_shell_sandbox_runner.trim().is_empty() { ui_settings.run_shell_sandbox_runner.clone() } else { saved.run_shell_sandbox_runner.clone() };
    let run_shell_timeout_max = if ui_settings.run_shell_timeout_max > 0 { ui_settings.run_shell_timeout_max } else { saved.run_shell_timeout_max };
    let run_shell_allowlist = if !ui_settings.run_shell_allowlist.trim().is_empty() { ui_settings.run_shell_allowlist.clone() } else { saved.run_shell_allowlist.clone() };
    let run_shell_denylist = if !ui_settings.run_shell_denylist.trim().is_empty() { ui_settings.run_shell_denylist.clone() } else { saved.run_shell_denylist.clone() };
    let run_shell_env_allowlist = if !ui_settings.run_shell_env_allowlist.trim().is_empty() { ui_settings.run_shell_env_allowlist.clone() } else { saved.run_shell_env_allowlist.clone() };
    let git_write_enabled = ui_settings.git_write_enabled || saved.git_write_enabled;
    let git_write_require_confirm = ui_settings.git_write_require_confirm || saved.git_write_require_confirm;
    let git_write_require_clean_checkout = ui_settings.git_write_require_clean_checkout || saved.git_write_require_clean_checkout;
    let git_write_protected_branches = if !ui_settings.git_write_protected_branches.trim().is_empty() { ui_settings.git_write_protected_branches.clone() } else { saved.git_write_protected_branches.clone() };
    let oci_executable = if !ui_settings.oci_executable.trim().is_empty() { ui_settings.oci_executable.clone() } else { saved.oci_executable.clone() };
    let oci_image = if !ui_settings.oci_image.trim().is_empty() { ui_settings.oci_image.clone() } else { saved.oci_image.clone() };
    let oci_network = if !ui_settings.oci_network.trim().is_empty() { ui_settings.oci_network.clone() } else { saved.oci_network.clone() };
    let oci_read_only_root = ui_settings.oci_read_only_root || saved.oci_read_only_root;
    let bwrap_executable = if !ui_settings.bwrap_executable.trim().is_empty() { ui_settings.bwrap_executable.clone() } else { saved.bwrap_executable.clone() };
    let bwrap_network = if !ui_settings.bwrap_network.trim().is_empty() { ui_settings.bwrap_network.clone() } else { saved.bwrap_network.clone() };
    let bwrap_read_only_root = ui_settings.bwrap_read_only_root || saved.bwrap_read_only_root;
    let ai_limits = [
        ("planner_repo_map_chars", ui_settings.planner_repo_map_chars),
        ("coder_repo_map_chars", ui_settings.coder_repo_map_chars),
        ("planner_response_tokens", ui_settings.planner_response_tokens),
        ("coder_response_tokens", ui_settings.coder_response_tokens),
        ("max_context_files", ui_settings.max_context_files),
    ];
    if chains.is_empty() && routing_state_db.is_empty()
        && saved.node_pool_selection.is_none()
        && prompt_guard_enabled.is_none()
        && ai_limits.iter().all(|(_, value)| value.is_none())
        && saved.model_context_windows.is_empty()
        && saved.model_response_tokens.is_empty()
        && saved.provider_model_candidates.is_empty()
        && saved.model_help_db.trim().is_empty()
        && !saved.model_help_routing
        && !matches!(ui_settings.run_shell_runner.as_str(), "firejail" | "runsc")
        && !matches!(ui_settings.run_shell_sandbox_runner.as_str(), "firejail" | "runsc")
        && ui_settings.firejail_profile.is_empty()
        && ui_settings.firejail_executable.is_empty()
        && !ui_settings.tool_loop_default
        && !ui_settings.hot_reload
        && !ui_settings.rate_limits_enabled
        && ui_settings.auto_sync_models.trim().is_empty()
        && ui_settings.max_quota_attempts_per_account.is_none()
        && ui_settings.lan_allowlist.trim().is_empty()
        && !ui_settings.run_shell_enabled
        && !ui_settings.git_write_enabled
    {
        return Ok((explicit, None, false, false));
    }
    let (source, text) = match core_config_source(project, explicit.as_deref()) {
        Ok(source) => {
            let text = std::fs::read_to_string(&source).map_err(|error| error.to_string())?;
            (Some(source), text)
        }
        Err(err) => {
            if explicit.is_some() {
                return Err(err);
            }
            (None, String::new())
        }
    };
    let mut config: Value = if text.trim().is_empty() {
        Value::Table(Default::default())
    } else {
        text.parse::<Value>()
            .map_err(|error: toml::de::Error| error.to_string())?
    };
    if source
        .as_ref()
        .and_then(|path| path.file_name())
        .is_some_and(|name| name == "pyproject.toml")
    {
        config = config
            .get("tool")
            .and_then(|tool| tool.get("forgepath"))
            .cloned()
            .ok_or("Missing [tool.forgepath]")?;
    }
    fn merge_toml_missing(base: &mut Value, overlay: &Value) {
        match (base, overlay) {
            (Value::Table(base_tbl), Value::Table(over_tbl)) => {
                for (k, v) in over_tbl {
                    match base_tbl.get_mut(k) {
                        Some(existing) => merge_toml_missing(existing, v),
                        None => { base_tbl.insert(k.clone(), v.clone()); }
                    }
                }
            }
            _ => {}
        }
    }
    if !saved.extra.is_empty() {
        let overlay = Value::Table(saved.extra.iter().map(|(k, v)| (k.clone(), v.clone())).collect());
        merge_toml_missing(&mut config, &overlay);
    }
    let root = config
        .as_table_mut()
        .ok_or("Invalid Forgepath configuration")?;
    project_settings::apply_prompt_guard(root, &saved, &ui_settings, Path::new(project), source.as_deref())?;
    if let Some(selected) = &saved.node_pool_selection {
        let mut assigned = BTreeSet::new();
        if let Some(nodes) = root.get_mut("nodes").and_then(Value::as_table_mut) {
            nodes.retain(|id, _| selected.iter().any(|selected| selected == id));
            for (id, value) in nodes {
                if let Some(node) = value.as_table_mut() {
                    node.insert("fallback".into(), Value::Boolean(saved.node_pool_fallbacks.contains(id)));
                    if let Some(role) = saved.node_pool_roles.get(id) {
                        let name = role.label().to_ascii_lowercase();
                        node.insert("role".into(), Value::String(name.clone()));
                        assigned.insert(name);
                    } else {
                        node.remove("role");
                    }
                }
            }
        }
        if !assigned.is_empty() {
            let roles = root.entry("roles").or_insert_with(|| Value::Table(Default::default()))
                .as_table_mut().ok_or("Invalid roles table")?;
            for role in assigned {
                tester_model |= role == "tester";
                orchestrate |= matches!(role.as_str(), "tester" | "security");
                roles.entry(role).or_insert_with(|| Value::Array(Vec::new()));
            }
        }
    }
    let agent = root
        .entry("agent")
        .or_insert_with(|| Value::Table(Default::default()))
        .as_table_mut()
        .ok_or("Invalid agent configuration")?;
    for (key, value) in ai_limits {
        if let Some(value) = value {
            agent.insert(key.into(), Value::Integer(i64::from(value)));
        }
    }
    if let Some(value) = match routing_state_db.as_str() {
        "auto" => Some(Value::String("auto".into())),
        "off" => Some(Value::Boolean(false)),
        "" => None,
        path => Some(Value::String(path.into())),
    } {
        agent.insert("state_db".into(), value);
    }
    let model_help_db = saved.model_help_db.trim();
    if !model_help_db.is_empty() {
        agent.insert("model_help_db".into(), Value::String(model_help_db.to_string()));
    }
    if saved.model_help_routing {
        agent.insert("model_help_routing".into(), Value::Boolean(true));
    }
    let lan_allowlist_raw = if !saved.lan_allowlist.trim().is_empty() {
        saved.lan_allowlist.clone()
    } else {
        ui_settings.lan_allowlist.clone()
    };
    let lan_allowlist: Vec<Value> = lan_allowlist_raw
        .split([',', ' ', '\n', '\t'])
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(|s| Value::String(s.to_string()))
        .collect();
    if !lan_allowlist.is_empty() {
        agent.insert("lan_allowlist".into(), Value::Array(lan_allowlist));
    }
    if tool_loop_default {
        agent.insert("tool_loop".into(), Value::Boolean(true));
    }
    if hot_reload {
        agent.insert("hot_reload".into(), Value::Boolean(true));
    }
    let auto_sync = auto_sync_models.trim();
    if matches!(auto_sync, "suggest" | "apply") {
        agent.insert("auto_sync_models".into(), Value::String(auto_sync.to_string()));
    }
    if let Some(v) = max_quota_attempts_per_account {
        if v >= 1 {
            agent.insert("max_quota_attempts_per_account".into(), Value::Integer(v as i64));
        }
    }
    if rate_limits_enabled {
        agent
            .entry("rate_limits")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid agent.rate_limits configuration")?
            .insert("enabled".into(), Value::Boolean(true));
    }

    // Security-sensitive tool settings (only written when configured).
    let mut exec_tbl = toml::map::Map::new();
    if run_shell_enabled {
        exec_tbl.insert("enabled".into(), Value::Boolean(true));
    }
    if !run_shell_mode.trim().is_empty() {
        exec_tbl.insert("mode".into(), Value::String(run_shell_mode.trim().to_string()));
    }
    if !run_shell_runner.trim().is_empty() {
        exec_tbl.insert("runner".into(), Value::String(run_shell_runner.trim().to_string()));
    }
    if !run_shell_sandbox_profile.trim().is_empty() {
        exec_tbl.insert("sandbox_profile".into(), Value::String(run_shell_sandbox_profile.trim().to_string()));
    }
    if !run_shell_sandbox_runner.trim().is_empty() {
        exec_tbl.insert("sandbox_runner".into(), Value::String(run_shell_sandbox_runner.trim().to_string()));
    }
    if run_shell_timeout_max > 0 {
        exec_tbl.insert("timeout_max".into(), Value::Integer(run_shell_timeout_max as i64));
    }
    let parse_cmd_lines = |s: &str| -> Vec<Value> {
        s.lines().map(str::trim).filter(|l| !l.is_empty()).map(|l| {
            let argv: Vec<Value> = l.split_whitespace().map(|p| Value::String(p.to_string())).collect();
            Value::Array(argv)
        }).collect()
    };
    let allow = parse_cmd_lines(&run_shell_allowlist);
    if !allow.is_empty() { exec_tbl.insert("commands".into(), Value::Array(allow)); }
    let deny = parse_cmd_lines(&run_shell_denylist);
    if !deny.is_empty() { exec_tbl.insert("denylist".into(), Value::Array(deny)); }
    let env_allow: Vec<Value> = run_shell_env_allowlist.split([',',' ','\n','\t']).map(str::trim).filter(|s| !s.is_empty()).map(|s| Value::String(s.to_string())).collect();
    if !env_allow.is_empty() { exec_tbl.insert("env_allowlist".into(), Value::Array(env_allow)); }
    if !oci_executable.trim().is_empty() { exec_tbl.insert("oci_executable".into(), Value::String(oci_executable.trim().into())); }
    if !oci_image.trim().is_empty() { exec_tbl.insert("oci_image".into(), Value::String(oci_image.trim().into())); }
    if !oci_network.trim().is_empty() { exec_tbl.insert("oci_network".into(), Value::String(oci_network.trim().into())); }
    if oci_read_only_root { exec_tbl.insert("oci_read_only_root".into(), Value::Boolean(true)); }
    if !bwrap_executable.trim().is_empty() { exec_tbl.insert("bwrap_executable".into(), Value::String(bwrap_executable.trim().into())); }
    for (key, value) in [
        ("firejail_executable", &ui_settings.firejail_executable),
        ("firejail_profile", &ui_settings.firejail_profile),
    ] {
        if !value.trim().is_empty() {
            exec_tbl.insert(key.into(), Value::String(value.trim().into()));
        }
    }
    if !bwrap_network.trim().is_empty() { exec_tbl.insert("bwrap_network".into(), Value::String(bwrap_network.trim().into())); }
    if bwrap_read_only_root { exec_tbl.insert("bwrap_read_only_root".into(), Value::Boolean(true)); }

    let mut git_tbl = toml::map::Map::new();
    if git_write_enabled { git_tbl.insert("enabled".into(), Value::Boolean(true)); }
    if git_write_require_confirm { git_tbl.insert("require_confirm".into(), Value::Boolean(true)); }
    if git_write_require_clean_checkout { git_tbl.insert("require_clean_checkout".into(), Value::Boolean(true)); }
    let protected: Vec<Value> = git_write_protected_branches.split([',',' ','\n','\t']).map(str::trim).filter(|s| !s.is_empty()).map(|s| Value::String(s.to_string())).collect();
    if !protected.is_empty() { git_tbl.insert("protected_branches".into(), Value::Array(protected)); }

    if !exec_tbl.is_empty() || !git_tbl.is_empty() {
        let tools = root.entry("tools").or_insert_with(|| Value::Table(Default::default())).as_table_mut().ok_or("Invalid tools configuration")?;
        if !exec_tbl.is_empty() { tools.insert("exec".into(), Value::Table(exec_tbl)); }
        if !git_tbl.is_empty() { tools.insert("git_write".into(), Value::Table(git_tbl)); }
    }
    let apply_response_tokens = |id: &str, endpoint: &mut toml::Table| -> Result<(), String> {
        if let Some(overrides) = saved.model_response_tokens.get(id) {
            let roles = endpoint.entry("model_response_tokens")
                .or_insert_with(|| Value::Table(Default::default()))
                .as_table_mut().ok_or_else(|| format!("{id}: invalid model_response_tokens"))?;
            for (role, models) in overrides {
                let targets = roles.entry(role.clone())
                    .or_insert_with(|| Value::Table(Default::default()))
                    .as_table_mut().ok_or_else(|| format!("{id}: invalid response tokens for {role}"))?;
                targets.extend(models.iter().map(|(model, value)| {
                    (model.clone(), Value::Integer(i64::from(*value)))
                }));
            }
        }
        Ok(())
    };
    let apply_budgets = |id: &str, endpoint: &mut toml::Table| -> Result<(), String> {
        if let Some(overrides) = saved.model_context_windows.get(id) {
            let windows = endpoint
                .entry("gtk4_model_context_windows")
                .or_insert_with(|| Value::Table(Default::default()))
                .as_table_mut()
                .ok_or_else(|| format!("{id}: invalid gtk4_model_context_windows"))?;
            for (model, value) in overrides {
                windows.insert(model.clone(), Value::Integer(i64::from(*value)));
            }
        }
        apply_response_tokens(id, endpoint)
    };
    let selected_models = |id: &str| {
        let mut seen = BTreeSet::new();
        let models = saved.provider_model_candidates.get(id)?.iter().map(|model| model.trim())
            .filter(|model| !model.is_empty() && seen.insert(*model))
            .map(str::to_owned).collect::<Vec<_>>();
        (!models.is_empty()).then_some(models)
    };
    let apply_selected_models = |id: &str, endpoint: &mut toml::Table| {
        if let Some(models) = selected_models(id) {
            let current = endpoint.get("model").and_then(Value::as_str);
            if !current.is_some_and(|current| models.iter().any(|model| model.as_str() == current)) {
                endpoint.insert("model".into(), Value::String(models[0].clone()));
            }
            endpoint.insert("models".into(), Value::Array(models.into_iter().map(Value::String).collect()));
            endpoint.insert("model_switching".into(), Value::Boolean(true));
            endpoint.insert("model_switching_static".into(), Value::Boolean(true));
        }
    };
    if let Some(nodes) = root.get_mut("nodes").and_then(Value::as_table_mut) {
        for (id, value) in nodes {
            if let Some(node) = value.as_table_mut() {
                apply_budgets(id, node)?;
                if let Some(models) = selected_models(id) {
                    node.insert("models".into(), Value::Array(models.into_iter().map(Value::String).collect()));
                    node.insert("model_switching_static".into(), Value::Boolean(true));
                }
            }
        }
    }
    if let Some(providers) = root.get_mut("providers").and_then(Value::as_table_mut) {
        for (id, value) in providers {
            if let Some(endpoint) = value.as_table_mut() {
                apply_budgets(id, endpoint)?;
                apply_selected_models(id, endpoint);
            }
        }
    }
    if !chains.is_empty() {
        let providers = root
            .entry("providers")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid providers table")?;
        let catalog = catalog_providers(project);
        let mut resolved = Vec::new();
        for (role, ids) in chains {
            let mut chain = Vec::new();
            for id in ids {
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
                let address = if *local || form.openai_base_url.is_empty() {
                    &form.base_url
                } else {
                    &form.openai_base_url
                };
                let address = project_settings::resolve_provider_url(
                    address,
                    saved.provider_addresses.get(id),
                )
                .map_err(|error| format!("{id}: {error:?}"))?;
                if form.model.trim().is_empty() && selected_models(id).is_none() {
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
                let mut key = if *local {
                    format!("gtk4-{role}-{engine}-{}", chain.len() + 1)
                } else {
                    id.clone()
                };
                while providers.contains_key(&key) {
                    key.push('-');
                }
                if form.model_switching {
                    endpoint.insert("model_switching".into(), Value::Boolean(true));
                    endpoint.insert(
                        "models".into(),
                        Value::Array(
                            form.models
                                .lines()
                                .map(str::trim)
                                .filter(|model| !model.is_empty())
                                .map(|model| Value::String(model.into()))
                                .collect(),
                        ),
                    );
                }
                apply_budgets(id, &mut endpoint)?;
                apply_selected_models(id, &mut endpoint);
                providers.insert(key.clone(), Value::Table(endpoint));
                chain.push(Value::String(key));
            }
            resolved.push((role, chain));
        }
        let roles = root
            .entry("roles")
            .or_insert_with(|| Value::Table(Default::default()))
            .as_table_mut()
            .ok_or("Invalid roles table")?;
        for (role, chain) in resolved {
            let config = roles
                .entry(role)
                .or_insert_with(|| Value::Table(Default::default()));
            if config.is_array() {
                *config = Value::Table(Default::default());
            }
            let config = config
                .as_table_mut()
                .ok_or_else(|| format!("Invalid {role} role configuration"))?;
            config.insert("chain".into(), Value::Array(chain));
            if ["tester", "reviewer", "security"].contains(&role) {
                config.insert("enabled".into(), Value::Boolean(true));
            }
        }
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
    Ok((
        Some(file.path().to_string_lossy().into_owned()),
        Some(file),
        tester_model,
        orchestrate,
    ))
}

#[cfg(test)]
mod routing_graph_tests {
    use super::*;
    use crate::domain::graph::{Node, Port, PortSide};

    #[test]
    fn connects_node_backups_and_removes_automatic_links_when_disabled() {
        let mut settings = project_settings::ProjectUiSettings::default();
        for id in ["ollama-4", "ollama-5"] {
            settings
                .provider_modes
                .insert(id.into(), ProviderMode::Node);
            settings.backup_services.push(id.into());
        }
        sync_backup_graph(&mut settings).unwrap();
        sync_backup_graph(&mut settings).unwrap();
        assert_eq!(
            graph_chains(&settings).unwrap()["planner"],
            ["ollama-4", "ollama-5"]
        );
        settings
            .provider_modes
            .insert("ollama-4".into(), ProviderMode::Normal);
        sync_backup_graph(&mut settings).unwrap();
        assert_eq!(graph_chains(&settings).unwrap()["planner"], ["ollama-5"]);
    }

    #[test]
    fn saved_graph_follows_links_in_role_order() {
        let mut settings = project_settings::ProjectUiSettings::default();
        settings.routing_graph = with_role_entries(Default::default());
        for id in ["a", "z"] {
            settings
                .provider_modes
                .insert(id.into(), ProviderMode::Node);
            settings
                .provider_roles
                .insert(id.into(), ProviderRole::Coder);
            settings.routing_graph.nodes.push(Node {
                id: id.into(),
                title: id.into(),
                x: 0.0,
                y: 0.0,
                ports: [(PortSide::In, "in"), (PortSide::Out, "out")]
                    .into_iter()
                    .map(|(side, name)| Port {
                        id: format!("{id}:{name}"),
                        side,
                        label: name.into(),
                        kind: "provider".into(),
                    })
                    .collect(),
            });
        }
        settings.routing_graph.connect("z:out", "a:in").unwrap();
        settings
            .routing_graph
            .connect("role:coder:out", "z:in")
            .unwrap();
        let saved = toml::to_string(&settings).unwrap();
        let mut restored: project_settings::ProjectUiSettings = toml::from_str(&saved).unwrap();
        assert_eq!(graph_chains(&restored).unwrap()["coder"], ["z", "a"]);
        restored
            .provider_roles
            .insert("a".into(), ProviderRole::Tester);
        assert!(graph_chains(&restored).is_err());
    }

    #[test]
    fn node_mode_provider_is_added_to_backups_automatically() {
        let mut settings = project_settings::ProjectUiSettings::default();
        settings
            .provider_modes
            .insert("vaaya".into(), ProviderMode::Node);
        settings
            .provider_roles
            .insert("vaaya".into(), ProviderRole::Coder);
        settings
            .provider_modes
            .insert("ovhcloud".into(), ProviderMode::Node);
        settings
            .provider_roles
            .insert("ovhcloud".into(), ProviderRole::Tester);

        sync_backup_graph(&mut settings).unwrap();

        assert!(settings.backup_services.iter().any(|id| id == "vaaya"));
        assert!(settings.backup_services.iter().any(|id| id == "ovhcloud"));
        assert_eq!(graph_chains(&settings).unwrap()["coder"], ["vaaya"]);
        assert_eq!(graph_chains(&settings).unwrap()["tester"], ["ovhcloud"]);
    }

    #[test]
    fn local_instance_form_keeps_template_model_until_overridden() {
        let template = router_drafts::RouterForm {
            base_url: "http://127.0.0.1:11434/v1".into(),
            model: "qwen2.5-coder:14b".into(),
            ..Default::default()
        };
        let instance = project_settings::LocalInstance {
            engine: "ollama".into(),
            number: 2,
            address: "http://192.168.1.102:11434/v1".into(),
        };
        let mut form = local_instance_form(&template, &instance);
        assert_eq!(form.base_url, "http://192.168.1.102:11434/v1");
        assert_eq!(form.model, "qwen2.5-coder:14b");

        apply_model_override(&mut form, Some("qwen2.5-coder:7b"));
        assert_eq!(form.model, "qwen2.5-coder:7b");
        apply_model_override(&mut form, Some("  "));
        assert_eq!(form.model, "qwen2.5-coder:7b");
    }
}
