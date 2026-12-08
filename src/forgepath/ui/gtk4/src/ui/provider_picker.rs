use gtk4::prelude::*;
use std::path::PathBuf;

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
    let button = gtk4::MenuButton::builder()
        .icon_name(LOCAL_ICON)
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

    if !chat_models::ollama_is_installed() {
        let empty = gtk4::Label::new(Some(s.ollama_not_installed));
        empty.add_css_class("dim-label");
        panel.append(&empty);
        model_picker.set_sensitive(false);
        return button;
    }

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

    let restore = gtk4::Button::with_label(s.restore_provider);
    panel.append(&restore);
    let status = gtk4::Label::builder()
        .label(s.provider_save_failed)
        .xalign(0.0)
        .wrap(true)
        .visible(false)
        .css_classes(["error"])
        .build();
    panel.append(&status);

    let row_ref = row.downgrade();
    let restore_ref = restore.downgrade();
    let active_ref = active.downgrade();
    let model_ref = model_picker.downgrade();
    let show_provider = move |enabled: bool| {
        if let Some(row) = row_ref.upgrade() {
            row.set_visible(enabled);
        }
        if let Some(restore) = restore_ref.upgrade() {
            restore.set_visible(!enabled);
        }
        if enabled {
            if let Some(active) = active_ref.upgrade() {
                active.set_active(true);
            }
        } else {
            no_provider.set_active(true);
        }
        if let Some(model_picker) = model_ref.upgrade() {
            model_picker.set_sensitive(enabled);
        }
    };
    show_provider(!ollama_hidden);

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
