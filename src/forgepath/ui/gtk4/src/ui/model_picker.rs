use gtk4::prelude::*;
use std::cell::Cell;
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{chat_models, provider_catalog, settings};
use crate::i18n::Lang;

pub fn build(
    lang: Lang,
    selected: Option<&str>,
    settings_path: Option<PathBuf>,
) -> gtk4::MenuButton {
    let t = crate::i18n::I18n::new(lang);
    let button = gtk4::MenuButton::builder()
        .label(selected.unwrap_or(&t.text("providers-select-model")))
        .halign(gtk4::Align::Start)
        .direction(gtk4::ArrowType::Down)
        .build();
    let search = gtk4::SearchEntry::builder()
        .placeholder_text(&t.text("models-search-models"))
        .build();
    search.update_property(&[gtk4::accessible::Property::Label(&t.text("models-search-models"))]);
    search.set_tooltip_text(Some(&t.text("common-search-hint")));
    let list = gtk4::ListBox::builder()
        .selection_mode(gtk4::SelectionMode::None)
        .build();
    let status = gtk4::Label::builder()
        .wrap(true)
        .wrap_mode(gtk4::pango::WrapMode::WordChar)
        .max_width_chars(40)
        .xalign(0.0)
        .build();
    status.add_css_class("dim-label");
    list.set_placeholder(Some(&status));

    let save_error = gtk4::Label::builder()
        .wrap(true)
        .wrap_mode(gtk4::pango::WrapMode::WordChar)
        .max_width_chars(40)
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
    let save_failed = t.text("models-model-save-failed");
    list.connect_row_activated(move |list, row| {
        let model = row.widget_name().to_string();
        if let Some(path) = &save_path {
            let current = settings::load_settings(path);
            if settings::select_chat_model(
                path,
                current.active_provider_profile.as_deref(),
                Some(model.clone()),
            )
            .is_err()
            {
                error.set_label(&save_failed);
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
    let lang = lang;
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
            populate(&list, &status, lang, models, selected);
            return;
        }

        let t = crate::i18n::I18n::new(lang);
        status.set_label(&t.text("models-loading-models"));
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
            let t = crate::i18n::I18n::new(lang);
            match outcome {
                Ok(models) => populate(
                    &list,
                    &status,
                    lang,
                    models,
                    current.chat_model.as_deref().unwrap_or_default(),
                ),
                Err(err) => status.set_label(&format!("{}\n{err}", t.text("models-model-load-failed"))),
            }
        });
    });

    button
}

fn populate(
    list: &gtk4::ListBox,
    status: &gtk4::Label,
    lang: crate::i18n::Lang,
    models: Vec<String>,
    selected: &str,
) {
    let models: Vec<String> = models
        .into_iter()
        .filter(|model| model == selected || crate::services::chat_models::is_likely_chat_model_name(model))
        .collect();
    let t = crate::i18n::I18n::new(lang);
    status.set_label(&if models.is_empty() {
        t.text("models-no-installed-models")
    } else {
        t.text("models-no-matching-models")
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
