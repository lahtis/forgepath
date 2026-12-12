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

pub fn append_choices(
    page: &gtk4::Box,
    project: &str,
    saved: &project_settings::ProjectUiSettings,
    lang: Lang,
) -> impl Fn() -> BTreeMap<String, ProviderMode> {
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
                    providers.insert(form.id, (label, local));
                }
            }
        }
    }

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
    for (id, (label, local)) in providers {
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
        row.add_suffix(&mode);
        list.append(&row);
        selectors.push((id, mode));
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
    let mut hidden_modes = saved.provider_modes.clone();
    for (id, _) in &selectors {
        hidden_modes.remove(id);
    }
    move || {
        let mut modes = hidden_modes.clone();
        modes.extend(selectors.iter().filter_map(|(id, mode)| {
            let selected = match mode.selected() {
                1 => ProviderMode::Normal,
                2 => ProviderMode::Node,
                _ => return None,
            };
            Some((id.clone(), selected))
        }));
        modes
    }
}
