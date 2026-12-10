use gtk4::prelude::*;
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{chat_models, settings};
use crate::i18n::Lang;
use crate::ui::{cloud_provider, local_setup, provider_setup};

const LOCAL_ICON: &str = "video-display-symbolic";
const CLOUD_ICON: &str = "weather-overcast-symbolic";
const OLLAMA_NAME: &str = "Managed Ollama";

pub fn build(
    lang: Lang,
    model_picker: &gtk4::MenuButton,
    settings_path: Option<PathBuf>,
) -> gtk4::MenuButton {
    let name = gtk4::Label::builder().xalign(0.0).build();
    let readiness = caption("");
    let summary = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    summary.append(&name);
    summary.append(&readiness);
    let icon = gtk4::Image::from_icon_name(LOCAL_ICON);
    let status_dot = gtk4::Label::builder()
        .label("●")
        .visible(false)
        .valign(gtk4::Align::Center)
        .build();
    status_dot.set_accessible_role(gtk4::AccessibleRole::Presentation);
    let trigger = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    trigger.append(&status_dot);
    trigger.append(&icon);
    trigger.append(&summary);

    let t = crate::i18n::I18n::new(lang);
    let button = gtk4::MenuButton::builder()
        .child(&trigger)
        .direction(gtk4::ArrowType::Up)
        .tooltip_text(&t.text("providers-providers"))
        .halign(gtk4::Align::Start)
        .build();
    button.update_property(&[gtk4::accessible::Property::Label(&t.text("providers-providers"))]);

    let panel = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    panel.set_margin_top(6);
    panel.set_margin_bottom(6);
    panel.set_margin_start(6);
    panel.set_margin_end(6);
    panel.append(
        &gtk4::Label::builder()
            .label(&t.text("providers-providers"))
            .xalign(0.0)
            .css_classes(["heading"])
            .build(),
    );
    let rows = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
    let scroll = gtk4::ScrolledWindow::builder()
        .child(&rows)
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .min_content_width(272)
        .max_content_width(360)
        .max_content_height(320)
        .propagate_natural_width(true)
        .propagate_natural_height(true)
        .build();
    panel.append(&scroll);
    panel.append(&gtk4::Separator::new(gtk4::Orientation::Horizontal));
    let add = gtk4::Button::with_label(&t.text("providers-add-provider"));
    add.set_tooltip_text(Some(&t.text("common-add-hint")));
    add.update_property(&[gtk4::accessible::Property::Label(&t.text("providers-add-provider"))]);
    add.update_property(&[gtk4::accessible::Property::Description(&t.text("common-add-hint"))]);
    panel.append(&add);
    let status = gtk4::Label::builder()
        .label(&t.text("providers-provider-save-failed"))
        .xalign(0.0)
        .wrap(true)
        .visible(false)
        .css_classes(["error"])
        .build();
    panel.append(&status);
    let popover = gtk4::Popover::builder().child(&panel).build();
    button.set_popover(Some(&popover));

    let menu = Rc::new(ProviderMenu {
        path: settings_path,
        lang,
        i18n: crate::i18n::I18n::new(lang),
        button: button.downgrade(),
        model_picker: model_picker.downgrade(),
        icon,
        status_dot,
        name,
        summary,
        readiness,
        status,
        rows,
        group: gtk4::CheckButton::new(),
    });
    let on_open = menu.clone();
    popover.connect_visible_notify(move |popover| {
        if popover.is_visible() {
            on_open.refresh();
        }
    });
    add.connect_clicked({
        let menu = Rc::downgrade(&menu);
        move |_| {
            let Some(menu) = menu.upgrade() else {
                return;
            };
            let Some(parent) = menu.open_window() else {
                return;
            };
            let on_saved = Rc::downgrade(&menu);
            provider_setup::present(&parent, menu.lang, move || {
                if let Some(menu) = on_saved.upgrade() {
                    menu.refresh();
                }
            });
        }
    });
    menu.refresh();
    button
}

struct ProviderMenu {
    path: Option<PathBuf>,
    lang: Lang,
    i18n: crate::i18n::I18n,
    button: gtk4::glib::WeakRef<gtk4::MenuButton>,
    model_picker: gtk4::glib::WeakRef<gtk4::MenuButton>,
    icon: gtk4::Image,
    status_dot: gtk4::Label,
    name: gtk4::Label,
    summary: gtk4::Box,
    readiness: gtk4::Label,
    status: gtk4::Label,
    rows: gtk4::Box,
    group: gtk4::CheckButton,
}

impl ProviderMenu {
    fn current(&self) -> settings::UiSettings {
        self.path
            .as_ref()
            .map(settings::load_settings)
            .unwrap_or_default()
    }

    fn has_ollama(&self, current: &settings::UiSettings) -> bool {
        !current.ollama_hidden
            && (current.ollama_host.is_some() || chat_models::ollama_is_installed())
    }

    fn open_window(&self) -> Option<gtk4::Window> {
        let button = self.button.upgrade()?;
        let root = button.root().and_downcast::<gtk4::Window>()?;
        button.popdown();
        Some(root)
    }

    fn change(self: &Rc<Self>, update: impl FnOnce(&mut settings::UiSettings)) -> bool {
        let mut current = self.current();
        update(&mut current);
        let saved = self
            .path
            .as_ref()
            .is_some_and(|path| settings::save_settings(path, &current).is_ok());
        self.status.set_visible(!saved);
        if saved {
            let menu = Rc::downgrade(self);
            gtk4::glib::idle_add_local_once(move || {
                if let Some(menu) = menu.upgrade() {
                    menu.refresh();
                }
            });
        }
        saved
    }

    fn refresh(self: &Rc<Self>) {
        let current = self.current();
        let profile = current.active_profile();
        let local = self.has_ollama(&current);
        self.summary.set_visible(profile.is_some() || local);
        self.icon.set_icon_name(Some(
            if profile.is_some_and(|profile| !profile.local_engine) {
                CLOUD_ICON
            } else {
                LOCAL_ICON
            },
        ));
        if let Some(profile) = profile {
            self.name.set_label(&profile.name);
            let configured = self.i18n.text("providers-configured-provider");
            self.readiness.set_label(if profile.local_engine {
                "Local"
            } else {
                &configured
            });
            self.status_dot.set_visible(false);
            self.status_dot.remove_css_class("success");
            self.status_dot.remove_css_class("error");
        } else if local {
            self.name
                .set_label(current.ollama_display_name.as_deref().unwrap_or("Ollama"));
            self.status_dot.set_visible(true);
            self.status_dot.remove_css_class("success");
            self.status_dot.remove_css_class("error");
            self.status_dot.add_css_class("dim-label");
            self.refresh_ollama_status(current.ollama_host.clone());
        } else {
            self.status_dot.set_visible(false);
            self.status_dot.remove_css_class("success");
            self.status_dot.remove_css_class("error");
        }
        if let Some(picker) = self.model_picker.upgrade() {
            let model = if let Some(profile) = profile {
                profile.primary_model.as_deref()
            } else {
                current.chat_model.as_deref()
            };
            picker.set_label(model.unwrap_or(&self.i18n.text("providers-select-model")));
            picker.set_sensitive(profile.is_some() || local);
        }

        while let Some(row) = self.rows.first_child() {
            self.rows.remove(&row);
        }
        self.group.set_active(true);
        if local {
            let name = current
                .ollama_display_name
                .as_deref()
                .unwrap_or(OLLAMA_NAME);
            self.add_row(&self.group, name, None, true, profile.is_none());
        }
        for entry in &current.cloud_profiles {
            self.add_row(
                &self.group,
                &entry.name,
                Some(&entry.name),
                entry.local_engine,
                profile.is_some_and(|active| active.name == entry.name),
            );
        }
    }

    fn refresh_ollama_status(self: &Rc<Self>, host: Option<String>) {
        self.readiness.set_label("");
        let menu = Rc::downgrade(self);
        gtk4::glib::MainContext::default().spawn_local(async move {
            let Some(provider_menu) = menu.upgrade() else {
                return;
            };
            let timeout = provider_menu.current().local_probe_timeout_seconds.max(1);
            drop(provider_menu);
            let ready = chat_models::ollama_is_ready(host.as_deref(), timeout).await;
            if let Some(menu) = menu.upgrade() {
                let current = menu.current();
                if current.active_profile().is_none()
                    && menu.has_ollama(&current)
                    && current.ollama_host == host
                {
                    let ready_text = if ready { menu.i18n.text("common-ready") } else { menu.i18n.text("providers-not-ready") };
                    menu.readiness.set_label(&ready_text);
                    menu.status_dot.set_visible(true);
                    menu.status_dot.remove_css_class("dim-label");
                    menu.status_dot.remove_css_class("success");
                    menu.status_dot.remove_css_class("error");
                    menu.status_dot.add_css_class(if ready { "success" } else { "error" });
                    menu.status_dot.set_tooltip_text(Some(&ready_text));
                }
            }
        });
    }

    fn add_row(
        self: &Rc<Self>,
        group: &gtk4::CheckButton,
        name: &str,
        profile: Option<&str>,
        local: bool,
        selected: bool,
    ) {
        let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        let icon = if local { LOCAL_ICON } else { CLOUD_ICON };
        row.append(&gtk4::Image::from_icon_name(icon));
        let labels = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        labels.set_hexpand(true);
        labels.append(
            &gtk4::Label::builder()
                .label(name)
                .xalign(0.0)
                .ellipsize(gtk4::pango::EllipsizeMode::End)
                .max_width_chars(28)
                .build(),
        );
        let kind = if local { "Local".to_string() } else { self.i18n.text("providers-cloud-provider-label") };
        labels.append(&caption(&kind));
        row.append(&labels);

        let active = gtk4::CheckButton::new();
        active.set_group(Some(group));
        active.set_active(selected);
        active.update_property(&[gtk4::accessible::Property::Label(name)]);
        row.append(&active);
        let edit = icon_button("document-edit-symbolic", &self.i18n.text("providers-edit-provider"));
        row.append(&edit);
        let remove = icon_button("user-trash-symbolic", &self.i18n.text("providers-remove-provider"));
        row.append(&remove);
        self.rows.append(&row);

        let profile = profile.map(str::to_owned);
        let target = profile.clone();
        let menu = Rc::downgrade(self);
        // Connecting all toggles after rows have been grouped avoids writes during setup.
        active.connect_toggled(move |radio| {
            if radio.is_active() {
                if let Some(menu) = menu.upgrade() {
                    menu.change(|current| current.active_provider_profile = target.clone());
                }
            }
        });
        let target = profile.clone();
        let menu = Rc::downgrade(self);
        edit.connect_clicked(move |_| {
            let Some(menu) = menu.upgrade() else {
                return;
            };
            let Some(parent) = menu.open_window() else {
                return;
            };
            if let Some(name) = &target {
                let refresh = Rc::downgrade(&menu);
                let refresh = move || {
                    if let Some(menu) = refresh.upgrade() {
                        menu.refresh();
                    }
                };
                if local {
                    if let Some(profile) = menu
                        .current()
                        .cloud_profiles
                        .into_iter()
                        .find(|saved| &saved.name == name)
                    {
                        local_setup::present(&parent, menu.lang, Some(profile), false, refresh);
                    }
                } else {
                    cloud_provider::present(
                        &parent,
                        menu.lang,
                        Some(name.clone()),
                        false,
                        refresh,
                    );
                }
            } else {
                menu.edit_ollama(&parent);
            }
        });
        let menu = Rc::downgrade(self);
        remove.connect_clicked(move |_| {
            if let Some(menu) = menu.upgrade() {
                menu.change(|current| {
                    if let Some(name) = &profile {
                        current.cloud_profiles.retain(|saved| &saved.name != name);
                        if current.active_provider_profile.as_ref() == Some(name) {
                            current.active_provider_profile = None;
                        }
                    } else {
                        current.ollama_hidden = true;
                    }
                    if current.active_profile().is_none() && !menu.has_ollama(current) {
                        current.active_provider_profile = current
                            .cloud_profiles
                            .first()
                            .map(|saved| saved.name.clone());
                    }
                });
            }
        });
    }

    fn edit_ollama(self: &Rc<Self>, parent: &gtk4::Window) {
        let current = self.current();
        let dialog = gtk4::Dialog::builder()
            .title(&self.i18n.text("providers-edit-ollama"))
            .transient_for(parent)
            .modal(true)
            .default_width(420)
            .build();
        dialog.add_button(&self.i18n.text("common-cancel"), gtk4::ResponseType::Cancel);
        dialog.add_button(&self.i18n.text("common-save"), gtk4::ResponseType::Accept);
        dialog.set_default_response(gtk4::ResponseType::Accept);
        let area = dialog.content_area();
        area.set_spacing(8);
        area.set_margin_start(12);
        area.set_margin_end(12);
        area.set_margin_top(12);
        area.set_margin_bottom(12);
        let name = labeled_entry(
            &area,
            &self.i18n.text("providers-provider-name"),
            current.ollama_display_name.as_deref(),
        );
        name.set_placeholder_text(Some(OLLAMA_NAME));
        let host = labeled_entry(
            &area,
            &self.i18n.text("providers-ollama-endpoint"),
            current.ollama_host.as_deref(),
        );
        host.set_placeholder_text(Some("OLLAMA_HOST"));
        let error = caption("");
        error.add_css_class("error");
        area.append(&error);
        let menu = Rc::downgrade(self);
        dialog.connect_response(move |dialog, response| {
            if response == gtk4::ResponseType::Accept {
                let Some(menu) = menu.upgrade() else {
                    return;
                };
                let host = host.text().trim().to_owned();
                if !host.is_empty() && !valid_ollama_endpoint(&host) {
                    error.set_label(&menu.i18n.text("providers-invalid-provider-url"));
                    return;
                }
                let name = name.text().trim().to_owned();
                if !menu.change(|current| {
                    current.ollama_display_name = (!name.is_empty()).then_some(name);
                    current.ollama_host = (!host.is_empty()).then_some(host);
                }) {
                    error.set_label(&menu.i18n.text("providers-provider-save-failed"));
                    return;
                }
            }
            dialog.close();
        });
        dialog.present();
    }
}

fn caption(text: &str) -> gtk4::Label {
    gtk4::Label::builder()
        .label(text)
        .xalign(0.0)
        .css_classes(["caption", "dim-label"])
        .build()
}

fn icon_button(icon: &str, label: &str) -> gtk4::Button {
    let button = gtk4::Button::builder()
        .icon_name(icon)
        .tooltip_text(label)
        .css_classes(["flat"])
        .build();
    button.update_property(&[gtk4::accessible::Property::Label(label)]);
    button
}

fn labeled_entry(area: &gtk4::Box, label: &str, value: Option<&str>) -> gtk4::Entry {
    area.append(&gtk4::Label::builder().label(label).xalign(0.0).build());
    let entry = gtk4::Entry::builder()
        .text(value.unwrap_or_default())
        .build();
    entry.update_property(&[gtk4::accessible::Property::Label(label)]);
    area.append(&entry);
    entry
}

fn valid_ollama_endpoint(value: &str) -> bool {
    gtk4::glib::Uri::parse(value, gtk4::glib::UriFlags::NONE).is_ok_and(|uri| {
        matches!(uri.scheme().as_str(), "http" | "https")
            && uri.host().is_some_and(|host| !host.is_empty())
            && uri.userinfo().is_none()
            && uri.query().is_none()
            && uri.fragment().is_none()
    })
}
