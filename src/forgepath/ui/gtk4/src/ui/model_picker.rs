use gtk4::prelude::*;
use std::cell::Cell;
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{chat_models, settings};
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

    let selection = Rc::new(std::cell::RefCell::new(selected.map(str::to_owned)));
    let button_ref = button.downgrade();
    let popover_ref = popover.downgrade();
    let choose = selection.clone();
    let error = save_error.clone();
    let save_failed = s.model_save_failed;
    list.connect_row_activated(move |list, row| {
        let model = row.widget_name().to_string();
        if let Some(path) = &settings_path {
            let mut current = settings::load_settings(path);
            current.chat_model = Some(model.clone());
            if settings::save_settings(path, &current).is_err() {
                error.set_label(save_failed);
                error.set_visible(true);
                return;
            }
        }
        *choose.borrow_mut() = Some(model.clone());
        if let Some(button) = button_ref.upgrade() {
            button.set_label(&model);
        }
        update_checks(list, &model);
        if let Some(popover) = popover_ref.upgrade() {
            popover.popdown();
        }
    });

    let loading = Rc::new(Cell::new(false));
    let strings = s.clone();
    popover.connect_visible_notify(move |popover| {
        if !popover.is_visible() {
            return;
        }
        search.set_text("");
        search.grab_focus();
        save_error.set_visible(false);
        if loading.replace(true) {
            return;
        }

        while let Some(row) = list.row_at_index(0) {
            list.remove(&row);
        }
        status.set_label(strings.loading_models);
        let strings = strings.clone();
        let selection = selection.clone();
        let loading = loading.clone();
        let list = list.clone();
        let status = status.clone();
        gtk4::glib::MainContext::default().spawn_local(async move {
            match chat_models::installed_chat_models().await {
                Ok(models) => {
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
                    update_checks(&list, selection.borrow().as_deref().unwrap_or_default());
                }
                Err(err) => status.set_label(&format!("{}\n{err}", strings.model_load_failed)),
            }
            loading.set(false);
        });
    });

    button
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
