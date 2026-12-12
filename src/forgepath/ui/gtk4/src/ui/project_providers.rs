use std::{collections::BTreeMap, path::Path};

use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::{
        project_settings::{self, ProviderMode},
        router_drafts, settings,
    },
};

pub fn present(parent: &gtk4::Window, project: Option<&str>, lang: Lang) {
    let t = i18n::I18n::new(lang);
    let window = adw::Window::builder()
        .title(t.text("ui-project-cloud-services"))
        .transient_for(parent)
        .modal(true)
        .default_width(680)
        .default_height(600)
        .build();
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    content.append(&adw::HeaderBar::new());
    let page = gtk4::Box::builder()
        .orientation(gtk4::Orientation::Vertical)
        .spacing(10)
        .margin_top(12)
        .margin_bottom(12)
        .margin_start(12)
        .margin_end(12)
        .build();
    content.append(&page);
    window.set_content(Some(&content));
    let Some(project) = project else {
        page.append(&gtk4::Label::new(Some(
            &t.text("ui-project-settings-select-first"),
        )));
        window.present();
        return;
    };
    let saved = project_settings::load_project_settings(project);
    page.append(
        &gtk4::Label::builder()
            .label(&saved.name)
            .xalign(0.0)
            .css_classes(["title-2"])
            .build(),
    );
    page.append(
        &gtk4::Label::builder()
            .label(t.text("ui-project-cloud-mode-hint"))
            .xalign(0.0)
            .wrap(true)
            .build(),
    );

    let catalog_dir = settings::default_settings_file()
        .and_then(|path| {
            settings::load_settings(&path)
                .provider_catalog_dir
                .map(|dir| settings::resolve_catalog_dir(&path, &dir))
        })
        .unwrap_or_else(|| router_drafts::catalog_directory(Path::new(project)));
    let mut providers: BTreeMap<_, _> = saved
        .provider_modes
        .keys()
        .map(|id| (id.clone(), id.clone()))
        .collect();
    for dir in [Some(catalog_dir), router_drafts::ui_drafts_dir()]
        .into_iter()
        .flatten()
    {
        for entry in router_drafts::list_directory(&dir).unwrap_or_default() {
            if let Ok((form, _)) = router_drafts::load_form(&entry.path) {
                if !form.id.is_empty() && form.tier != "local" {
                    let label = if form.name.is_empty() {
                        form.id.clone()
                    } else {
                        format!("{} ({})", form.name, form.id)
                    };
                    providers.insert(form.id, label);
                }
            }
        }
    }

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
    for (id, label) in providers {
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
        row.add_suffix(&mode);
        list.append(&row);
        selectors.push((id, mode));
    }
    let list = list.downgrade();
    search.connect_search_changed(move |entry| {
        if let Some(list) = list.upgrade() {
            let query = entry.text().trim().to_lowercase();
            list.set_filter_func(move |row| {
                row.downcast_ref::<adw::ActionRow>()
                    .is_some_and(|row| row.title().to_lowercase().contains(&query))
            });
        }
    });
    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    let status = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    page.append(&save);
    page.append(&status);
    let project = project.to_owned();
    save.connect_clicked(move |_| {
        let mut current = project_settings::load_project_settings(&project);
        current.provider_modes = selectors
            .iter()
            .filter_map(|(id, mode)| {
                let selected = match mode.selected() {
                    1 => ProviderMode::Normal,
                    2 => ProviderMode::Node,
                    _ => return None,
                };
                Some((id.clone(), selected))
            })
            .collect();
        match project_settings::save_project_settings(&current) {
            Ok(()) => status.set_label(&i18n::t(lang, "ui-project-settings-saved")),
            Err(error) => status.set_label(&i18n::tf(
                lang,
                "ui-project-settings-save-error",
                &[("error", &error.to_string())],
            )),
        }
    });
    window.present();
}
