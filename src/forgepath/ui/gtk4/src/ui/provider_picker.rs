use gtk4::prelude::*;
use std::cell::Cell;
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{chat_models, settings};
use crate::ui::strings::Strings;

const LOCAL_ICON: &str = "video-display-symbolic";
const OLLAMA_NAME: &str = "Managed Ollama";

pub fn build(
    s: &Strings,
    model_picker: &gtk4::MenuButton,
    ollama_hidden: bool,
    settings_path: Option<PathBuf>,
) -> gtk4::MenuButton {
    let readiness = gtk4::Label::builder()
        .xalign(0.0)
        .css_classes(["caption", "dim-label"])
        .build();
    let summary = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    summary.append(&gtk4::Label::builder().label("Ollama").xalign(0.0).build());
    summary.append(&readiness);
    let trigger = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    trigger.append(&gtk4::Image::from_icon_name(LOCAL_ICON));
    trigger.append(&summary);

    let button = gtk4::MenuButton::builder()
        .child(&trigger)
        .direction(gtk4::ArrowType::Up)
        .tooltip_text(s.providers)
        .halign(gtk4::Align::Start)
        .build();
    button.update_property(&[gtk4::accessible::Property::Label(s.providers)]);

    let panel = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    panel.set_margin_top(6);
    panel.set_margin_bottom(6);
    panel.set_margin_start(6);
    panel.set_margin_end(6);
    panel.append(
        &gtk4::Label::builder()
            .label(s.providers)
            .xalign(0.0)
            .css_classes(["heading"])
            .build(),
    );
    let popover = gtk4::Popover::builder().child(&panel).build();
    button.set_popover(Some(&popover));

    let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    row.append(&gtk4::Image::from_icon_name(LOCAL_ICON));

    let labels = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
    labels.set_hexpand(true);
    let name = gtk4::Label::new(Some(OLLAMA_NAME));
    name.set_xalign(0.0);
    labels.append(&name);
    let local = gtk4::Label::new(Some("Local"));
    local.set_xalign(0.0);
    local.add_css_class("caption");
    local.add_css_class("dim-label");
    labels.append(&local);
    row.append(&labels);

    // Ollama is the only selectable provider. The other group member represents no provider.
    let no_provider = gtk4::CheckButton::new();
    let active = gtk4::CheckButton::new();
    active.set_group(Some(&no_provider));
    active.update_property(&[gtk4::accessible::Property::Label(OLLAMA_NAME)]);
    row.append(&active);

    let remove = gtk4::Button::builder()
        .icon_name("user-trash-symbolic")
        .tooltip_text(s.remove_provider)
        .css_classes(["flat"])
        .build();
    remove.update_property(&[gtk4::accessible::Property::Label(s.remove_provider)]);
    row.append(&remove);
    panel.append(&row);

    panel.append(&gtk4::Separator::new(gtk4::Orientation::Horizontal));
    let add = gtk4::Button::with_label(s.add_provider);
    panel.append(&add);

    let restore = gtk4::Button::with_label(OLLAMA_NAME);
    let unavailable = gtk4::Label::builder()
        .xalign(0.0)
        .css_classes(["dim-label"])
        .build();
    let choices = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
    choices.append(&restore);
    choices.append(&unavailable);
    let add_choices = gtk4::Revealer::builder().child(&choices).build();
    panel.append(&add_choices);

    let row_ref = row.downgrade();
    let restore_ref = restore.downgrade();
    let unavailable_ref = unavailable.downgrade();
    let choices_ref = add_choices.downgrade();
    let strings = s.clone();
    add.connect_clicked(move |_| {
        let (Some(row), Some(restore), Some(unavailable), Some(choices)) = (
            row_ref.upgrade(),
            restore_ref.upgrade(),
            unavailable_ref.upgrade(),
            choices_ref.upgrade(),
        ) else {
            return;
        };
        let available = chat_models::ollama_is_installed() && !row.is_visible();
        restore.set_visible(available);
        unavailable.set_visible(!available);
        unavailable.set_label(if row.is_visible() {
            strings.no_other_providers
        } else {
            strings.ollama_not_installed
        });
        choices.set_reveal_child(!choices.reveals_child());
    });

    let status = gtk4::Label::builder()
        .label(s.provider_save_failed)
        .xalign(0.0)
        .wrap(true)
        .visible(false)
        .css_classes(["error"])
        .build();
    panel.append(&status);

    let in_flight = Rc::new(Cell::new(false));
    let readiness_ref = readiness.downgrade();
    let summary_ref = summary.downgrade();
    let refresh_readiness = move || {
        let (Some(readiness), Some(summary)) = (readiness_ref.upgrade(), summary_ref.upgrade())
        else {
            return;
        };
        if !summary.is_visible() || in_flight.replace(true) {
            return;
        }
        let in_flight = in_flight.clone();
        let readiness = readiness.downgrade();
        gtk4::glib::MainContext::default().spawn_local(async move {
            let ready = chat_models::ollama_is_ready().await;
            if let Some(readiness) = readiness.upgrade() {
                readiness.set_label(if ready { "Ready" } else { "Not ready" });
            }
            in_flight.set(false);
        });
    };
    let refresh_on_open = refresh_readiness.clone();
    let choices_ref = add_choices.downgrade();
    popover.connect_visible_notify(move |popover| {
        if popover.is_visible() {
            refresh_on_open();
        } else if let Some(choices) = choices_ref.upgrade() {
            choices.set_reveal_child(false);
        }
    });

    let row_ref = row.downgrade();
    let active_ref = active.downgrade();
    let summary_ref = summary.downgrade();
    let choices_ref = add_choices.downgrade();
    let model_ref = model_picker.downgrade();
    let show_provider = move |enabled: bool| {
        if let Some(row) = row_ref.upgrade() {
            row.set_visible(enabled);
        }
        if let Some(summary) = summary_ref.upgrade() {
            summary.set_visible(enabled);
        }
        if let Some(choices) = choices_ref.upgrade() {
            choices.set_reveal_child(false);
        }
        if enabled {
            if let Some(active) = active_ref.upgrade() {
                active.set_active(true);
            }
            refresh_readiness();
        } else {
            no_provider.set_active(true);
        }
        if let Some(model_picker) = model_ref.upgrade() {
            model_picker.set_sensitive(enabled);
        }
    };
    show_provider(!ollama_hidden && chat_models::ollama_is_installed());

    let save_visibility = move |enabled: bool| {
        if let Some(path) = &settings_path {
            let mut current = settings::load_settings(path);
            current.ollama_hidden = !enabled;
            if settings::save_settings(path, &current).is_err() {
                status.set_visible(true);
                return;
            }
        }
        status.set_visible(false);
        show_provider(enabled);
    };
    let restore_visibility = save_visibility.clone();
    remove.connect_clicked(move |_| save_visibility(false));
    restore.connect_clicked(move |_| restore_visibility(true));

    button
}
