use gtk4::prelude::*;
use std::cell::Cell;
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{chat_models, provider_catalog, settings};
use crate::ui::strings::Strings;

pub fn build(
    s: &Strings,
    selected: Option<&str>,
    settings_path: Option<PathBuf>,
) -> gtk4::MenuButton {
    let button = gtk4::MenuButton::builder()
        .label(selected.unwrap_or(s.select_model))
        .halign(gtk4::Align::Start)
        .direction(gtk4::ArrowType::Down)
        .build();
    let search = gtk4::SearchEntry::builder()
        .placeholder_text(s.search_models)
        .build();
    search.update_property(&[gtk4::accessible::Property::Label(s.search_models)]);
    let list = gtk4::ListBox::builder()
        .selection_mode(gtk4::SelectionMode::None)
        .build();
    let status = gtk4::Label::builder().wrap(true).xalign(0.0).build();
    status.add_css_class("dim-label");
    list.set_placeholder(Some(&status));

    let save_error = gtk4::Label::builder()
        .wrap(true)
        .xalign(0.0)
        .visible(false)
        .build();
    save_error.add_css_class("error");
    let scroll = gtk4::ScrolledWindow::builder()
        .min_content_width(300)
        .max_content_height(300)
        .propagate_natural_height(true)
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&list)
        .build();
    let panel = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    panel.append(&search);
    panel.append(&scroll);
    panel.append(&save_error);
    let popover = gtk4::Popover::builder().child(&panel).build();
    button.set_popover(Some(&popover));

    let search_ref = search.downgrade();
    list.set_filter_func(move |row| {
        let query = search_ref
            .upgrade()
            .map(|search| search.text())
            .unwrap_or_default();
        row.widget_name()
            .to_lowercase()
            .contains(&query.trim().to_lowercase())
    });
    let list_ref = list.downgrade();
    search.connect_search_changed(move |_| {
        if let Some(list) = list_ref.upgrade() {
            list.invalidate_filter();
        }
    });

    let save_path = settings_path.clone();
    let button_ref = button.downgrade();
    let popover_ref = popover.downgrade();
    let error = save_error.clone();
    let save_failed = s.model_save_failed;
    list.connect_row_activated(move |list, row| {
        let model = row.widget_name().to_string();
        if let Some(path) = &save_path {
            let mut current = settings::load_settings(path);
            let active = current.active_provider_profile.as_deref();
            if let Some(profile) = current
                .cloud_profiles
                .iter_mut()
                .find(|profile| Some(profile.name.as_str()) == active)
            {
                profile.primary_model = Some(model.clone());
                profile
                    .fallback_models
                    .retain(|fallback| fallback != &model);
            } else {
                current.chat_model = Some(model.clone());
            }
            if settings::save_settings(path, &current).is_err() {
                error.set_label(save_failed);
                error.set_visible(true);
                return;
            }
        }
        if let Some(button) = button_ref.upgrade() {
            button.set_label(&model);
        }
        update_checks(list, &model);
        if let Some(popover) = popover_ref.upgrade() {
            popover.popdown();
        }
    });

    let revision = Rc::new(Cell::new(0_u64));
    let strings = s.clone();
    popover.connect_visible_notify(move |popover| {
        if !popover.is_visible() {
            return;
        }
        search.set_text("");
        search.grab_focus();
        save_error.set_visible(false);
        while let Some(row) = list.row_at_index(0) {
            list.remove(&row);
        }
        let request = revision.get().wrapping_add(1);
        revision.set(request);
        let current = settings_path
            .as_ref()
            .map(settings::load_settings)
            .unwrap_or_default();
        if let Some(profile) = current.active_profile() {
            let selected = profile.primary_model.as_deref().unwrap_or_default();
            let manual = profile
                .models
                .iter()
                .cloned()
                .chain(profile.primary_model.iter().cloned())
                .chain(profile.fallback_models.iter().cloned());
            let models = provider_catalog::merge_models(manual, profile.discovered_models.clone());
            populate(&list, &status, &strings, models, selected);
            return;
        }

        status.set_label(strings.loading_models);
        let strings = strings.clone();
        let revision = revision.clone();
        let list = list.clone();
        let status = status.clone();
        gtk4::glib::MainContext::default().spawn_local(async move {
            let outcome = chat_models::installed_chat_models(
                current.ollama_host.as_deref(),
                current.local_probe_timeout_seconds.max(1),
            )
            .await;
            if revision.get() != request {
                return;
            }
            match outcome {
                Ok(models) => populate(
                    &list,
                    &status,
                    &strings,
                    models,
                    current.chat_model.as_deref().unwrap_or_default(),
                ),
                Err(err) => status.set_label(&format!("{}\n{err}", strings.model_load_failed)),
            }
        });
    });

    button
}

fn populate(
    list: &gtk4::ListBox,
    status: &gtk4::Label,
    strings: &Strings,
    models: Vec<String>,
    selected: &str,
) {
    status.set_label(if models.is_empty() {
        strings.no_installed_models
    } else {
        strings.no_matching_models
    });
    for model in models {
        let row = gtk4::ListBoxRow::new();
        row.set_widget_name(&model);
        let content = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        content.set_margin_top(6);
        content.set_margin_bottom(6);
        content.set_margin_start(6);
        content.set_margin_end(6);
        let label = gtk4::Label::builder()
            .label(&model)
            .ellipsize(gtk4::pango::EllipsizeMode::End)
            .xalign(0.0)
            .hexpand(true)
            .build();
        let check = gtk4::Image::from_icon_name("object-select-symbolic");
        content.append(&label);
        content.append(&check);
        row.set_child(Some(&content));
        list.append(&row);
    }
    update_checks(list, selected);
}

fn update_checks(list: &gtk4::ListBox, active: &str) {
    let mut index = 0;
    while let Some(row) = list.row_at_index(index) {
        if let Some(check) = row.child().and_then(|content| content.last_child()) {
            let selected = row.widget_name() == active;
            check.set_visible(selected);
            row.update_state(&[gtk4::accessible::State::Selected(Some(selected))]);
        }
        index += 1;
    }
}
