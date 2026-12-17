use std::collections::{BTreeMap, BTreeSet};

use adw::prelude::*;
use gtk4::prelude::*;
use libadwaita as adw;

use crate::i18n::{self, Lang};
use crate::services::{project_settings, settings};

pub fn present(parent: Option<&gtk4::Window>, project: &str, lang: Lang) {
    let window = adw::Window::builder()
        .title(&i18n::t(lang, "ui-model-limits-title"))
        .default_width(860)
        .default_height(620)
        .modal(false)
        .build();
    if let Some(parent) = parent {
        window.set_transient_for(Some(parent));
    }

    let header = adw::HeaderBar::new();
    let close = gtk4::Button::with_label(&i18n::t(lang, "common-close"));
    let win_close = window.clone();
    close.connect_clicked(move |_| win_close.close());
    header.pack_start(&close);

    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    root.set_margin_top(12);
    root.set_margin_bottom(12);
    root.set_margin_start(12);
    root.set_margin_end(12);

    let hint = gtk4::Label::builder()
        .label(&i18n::t(lang, "ui-model-limits-hint"))
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    root.append(&hint);

    let filters = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let role_filter = crate::ui::combo_box_text();
    role_filter.append(Some(""), &i18n::t(lang, "ui-model-limits-role-all"));
    for (id, label) in [
        ("planner", "ui-project-provider-role-planner"),
        ("coder", "ui-project-provider-role-coder"),
        ("tester", "ui-project-provider-role-tester"),
        ("reviewer", "ui-project-provider-role-reviewer"),
        ("security", "ui-project-provider-role-security"),
    ] {
        role_filter.append(Some(id), &i18n::t(lang, label));
    }
    role_filter.set_active_id(Some(""));
    let manual_only = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-model-limits-manual-only"));
    filters.append(&gtk4::Label::new(Some(&i18n::t(lang, "ui-model-limits-role-filter"))));
    filters.append(&role_filter);
    filters.append(&manual_only);
    root.append(&filters);

    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let scroll = gtk4::ScrolledWindow::builder().vexpand(true).hexpand(true).child(&list).build();
    root.append(&scroll);

    let status = gtk4::Label::builder().label("").xalign(0.0).wrap(true).build();
    let save = gtk4::Button::with_label(&i18n::t(lang, "common-save"));
    let buttons = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    buttons.append(&save);
    buttons.append(&status);
    root.append(&buttons);

    let settings_path = settings::default_settings_file();
    let ui_settings = settings_path.as_ref().map(settings::load_settings).unwrap_or_default();
    let windows = std::rc::Rc::new(std::cell::RefCell::new(ui_settings.model_context_windows.clone()));
    let rows = std::rc::Rc::new(std::cell::RefCell::new(Vec::<Row>::new()));
    let saved = project_settings::load_project_settings(project);
    let choices = crate::ui::project_providers::context_window_choices(project);
    let used_providers: BTreeSet<String> = saved.provider_modes.keys().cloned().collect();
    let data: Vec<ModelRowData> = choices
        .into_iter()
        .flat_map(|(provider, (label, models))| {
            let role = saved.provider_roles.get(&provider).map(|r| format!("{:?}", r).to_lowercase()).unwrap_or_default();
            let used = used_providers.is_empty() || used_providers.contains(&provider);
            models.into_iter().map(move |model| ModelRowData {
                provider: provider.clone(),
                label: label.clone(),
                model,
                role: role.clone(),
                used,
            })
        })
        .collect();
    let data = std::rc::Rc::new(data);
    rebuild_rows(&list, &rows, &windows, &data, lang, "", false);

    let refresh = {
        let list = list.clone();
        let rows = rows.clone();
        let windows = windows.clone();
        let role_filter = role_filter.clone();
        let manual_only = manual_only.clone();
        let data = data.clone();
        move || {
            let role = role_filter.active_id().map(|s| s.to_string()).unwrap_or_default();
            rebuild_rows(&list, &rows, &windows, &data, lang, &role, manual_only.is_active());
        }
    };
    let refresh_role = refresh.clone();
    role_filter.connect_changed(move |_| refresh_role());
    let refresh_manual = refresh.clone();
    manual_only.connect_toggled(move |_| refresh_manual());

    let status_save = status.clone();
    let windows_save = windows.clone();
    let rows_save = rows.clone();
    let settings_path_save = settings_path.clone();
    save.connect_clicked(move |_| {
        let Some(path) = settings_path_save.clone() else {
            status_save.set_label(&i18n::t(lang, "ui-settings-path-missing"));
            return;
        };
        // collect current values
        let mut map = windows_save.borrow().clone();
        // remove entries for rows that are auto now
        for row in rows_save.borrow().iter() {
            let value = row.spin.value() as u32;
            let provider = row.provider.clone();
            let model = row.model.clone();
            if value == 0 || !row.manual.is_active() {
                if let Some(models) = map.get_mut(&provider) {
                    models.remove(&model);
                    if models.is_empty() { map.remove(&provider); }
                }
            } else {
                map.entry(provider).or_default().insert(model, value);
            }
        }
        let mut next = settings::load_settings(&path);
        next.model_context_windows = map;
        match settings::save_settings(&path, &next) {
            Ok(()) => status_save.set_label(&i18n::tf(lang, "ui-settings-saved-path", &[("path", &path.display().to_string())])),
            Err(error) => status_save.set_label(&i18n::tf(lang, "ui-settings-save-failed", &[("error", &error.to_string())])),
        }
    });

    let toolbar = adw::ToolbarView::new();
    toolbar.add_top_bar(&header);
    toolbar.set_content(Some(&root));
    window.set_content(Some(&toolbar));
    window.present();
}

#[derive(Clone)]
struct Row {
    provider: String,
    model: String,
    manual: gtk4::CheckButton,
    spin: gtk4::SpinButton,
}

#[derive(Clone)]
struct ModelRowData {
    provider: String,
    label: String,
    model: String,
    role: String,
    used: bool,
}

fn rebuild_rows(
    list: &gtk4::Box,
    rows: &std::rc::Rc<std::cell::RefCell<Vec<Row>>>,
    windows: &std::rc::Rc<std::cell::RefCell<BTreeMap<String, BTreeMap<String, u32>>>>,
    data: &[ModelRowData],
    lang: Lang,
    role_filter: &str,
    manual_only: bool,
) {
    while let Some(child) = list.first_child() {
        list.remove(&child);
    }
    rows.borrow_mut().clear();

    for item in data.iter().filter(|item| item.used) {
        if !role_filter.is_empty() && item.role != role_filter {
            continue;
        }
        let current = windows.borrow().get(&item.provider).and_then(|m| m.get(&item.model)).copied();
        if manual_only && current.is_none() {
            continue;
        }
        let row_box = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        row_box.set_margin_top(4);
        row_box.set_margin_bottom(4);
        let info = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        info.set_hexpand(true);
        let title = gtk4::Label::builder().label(&format!("{} / {}", item.label, item.model)).xalign(0.0).wrap(true).build();
        let source = if current.is_some() { i18n::t(lang, "ui-model-limits-source-manual") } else { i18n::t(lang, "ui-model-limits-source-auto") };
        let role = if item.role.is_empty() { "-".to_string() } else { item.role.clone() };
        let subtitle = gtk4::Label::builder()
            .label(&format!("{}: {} · {}", i18n::t(lang, "ui-model-limits-role"), role, source))
            .xalign(0.0).wrap(true).css_classes(["dim-label"]).build();
        info.append(&title);
        info.append(&subtitle);
        row_box.append(&info);

        let manual = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-settings-window-manual"));
        manual.set_active(current.is_some());
        let adj = gtk4::Adjustment::new(current.unwrap_or(0) as f64, 0.0, 2_000_000.0, 1024.0, 8192.0, 0.0);
        let spin = crate::ui::spin_button(Some(&adj), 1024.0, 0);
        spin.set_value(current.unwrap_or(0) as f64);
        spin.set_sensitive(current.is_some());
        let spin2 = spin.clone();
        manual.connect_toggled(move |b| {
            spin2.set_sensitive(b.is_active());
            if !b.is_active() { spin2.set_value(0.0); }
        });
        row_box.append(&manual);
        row_box.append(&spin);
        list.append(&row_box);
        rows.borrow_mut().push(Row { provider: item.provider.clone(), model: item.model.clone(), manual, spin });
    }

    if rows.borrow().is_empty() {
        list.append(&gtk4::Label::builder().label(&i18n::t(lang, "ui-model-limits-empty")).xalign(0.0).wrap(true).css_classes(["dim-label"]).build());
    }
}
