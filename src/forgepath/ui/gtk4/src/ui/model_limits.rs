use std::collections::{BTreeMap, BTreeSet};

use adw::prelude::*;
use gtk4::prelude::*;
use libadwaita as adw;

use crate::i18n::{self, Lang};
use crate::services::{project_settings, settings};

const ROLES: [(&str, &str); 5] = [
    ("planner", "ui-project-provider-role-planner"),
    ("coder", "ui-project-provider-role-coder"),
    ("tester", "ui-project-provider-role-tester"),
    ("reviewer", "ui-project-provider-role-reviewer"),
    ("security", "ui-project-provider-role-security"),
];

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
    let search = gtk4::SearchEntry::new();
    search.set_placeholder_text(Some(&i18n::t(lang, "common-search")));
    search.set_hexpand(true);
    let role_filter = crate::ui::combo_box_text();
    role_filter.append(Some(""), &i18n::t(lang, "ui-model-limits-role-all"));
    for (id, label) in ROLES {
        role_filter.append(Some(id), &i18n::t(lang, label));
    }
    role_filter.set_active_id(Some(""));
    let manual_only = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-model-limits-manual-only"));
    filters.append(&search);
    filters.append(&gtk4::Label::new(Some(&i18n::t(lang, "ui-model-limits-role-filter"))));
    filters.append(&role_filter);
    filters.append(&manual_only);
    root.append(&filters);

    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let scroll = gtk4::ScrolledWindow::builder().vexpand(true).hexpand(true).child(&list).build();
    root.append(&scroll);

    let pager = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let prev = gtk4::Button::with_label("◀");
    let next = gtk4::Button::with_label("▶");
    let page_label = gtk4::Label::builder().label("").xalign(0.0).hexpand(true).build();
    pager.append(&prev);
    pager.append(&next);
    pager.append(&page_label);
    root.append(&pager);

    let status = gtk4::Label::builder().label("").xalign(0.0).wrap(true).build();
    let save = gtk4::Button::with_label(&i18n::t(lang, "common-save"));
    let buttons = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    buttons.append(&save);
    buttons.append(&status);
    root.append(&buttons);

    let settings_path = settings::default_settings_file();
    let ui_settings = settings_path.as_ref().map(settings::load_settings).unwrap_or_default();
    let windows = std::rc::Rc::new(std::cell::RefCell::new(ui_settings.model_context_windows.clone()));
    let reserves = std::rc::Rc::new(std::cell::RefCell::new(ui_settings.model_response_tokens.clone()));
    let rows = std::rc::Rc::new(std::cell::RefCell::new(Vec::<Row>::new()));
    let saved = project_settings::load_project_settings(project);
    let response_defaults = std::rc::Rc::new(ResponseDefaults::load(project, &saved.core_config_path, &ui_settings));
    let mut choices = crate::ui::project_providers::context_window_choices(project);
    for (provider, overrides) in &ui_settings.model_context_windows {
        let (_, models) = choices.entry(provider.clone())
            .or_insert_with(|| (provider.clone(), BTreeSet::new()));
        models.extend(overrides.keys().cloned());
    }
    for (provider, overrides) in &ui_settings.model_response_tokens {
        let (_, models) = choices.entry(provider.clone())
            .or_insert_with(|| (provider.clone(), BTreeSet::new()));
        models.extend(overrides.values().flat_map(|role| role.keys()).cloned());
    }
    let used_providers: BTreeSet<String> = saved.provider_modes.keys()
        .chain(saved.node_pool_selection.iter().flatten())
        .cloned().collect();
    let data: Vec<ModelRowData> = choices
        .into_iter()
        .flat_map(|(provider, (label, models))| {
            let role = saved.provider_roles.get(&provider).or_else(|| saved.node_pool_roles.get(&provider)).map(|r| format!("{:?}", r).to_lowercase()).unwrap_or_default();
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
    let page = std::rc::Rc::new(std::cell::Cell::new(0usize));
    const PAGE_SIZE: usize = 50;
    let refresh = {
        let list = list.clone();
        let rows = rows.clone();
        let windows = windows.clone();
        let reserves = reserves.clone();
        let role_filter = role_filter.clone();
        let manual_only = manual_only.clone();
        let search = search.clone();
        let page = page.clone();
        let page_label = page_label.clone();
        let prev = prev.clone();
        let next = next.clone();
        let data = data.clone();
        move || {
            let role = role_filter.active_id().map(|s| s.to_string()).unwrap_or_default();
            let query = search.text().trim().to_lowercase();
            // clamp page after total known: build with current, then adjust if needed
            collect_edits(&rows.borrow(), &mut windows.borrow_mut(), &mut reserves.borrow_mut());
            let mut current = page.get();
            let total = rebuild_rows(&list, &rows, &windows, &reserves.borrow(), &response_defaults, &data, lang, &role, manual_only.is_active(), &query, current, PAGE_SIZE);
            let pages = ((total.max(1) + PAGE_SIZE - 1) / PAGE_SIZE).max(1);
            if current >= pages {
                current = pages - 1;
                page.set(current);
                rebuild_rows(&list, &rows, &windows, &reserves.borrow(), &response_defaults, &data, lang, &role, manual_only.is_active(), &query, current, PAGE_SIZE);
            } else {
                page.set(current);
            }
            page_label.set_text(&format!("{}/{} ({})", current + 1, pages, total));
            prev.set_sensitive(current > 0);
            next.set_sensitive(current + 1 < pages);
        }
    };
    {
        let refresh_role = refresh.clone();
        let page = page.clone();
        role_filter.connect_changed(move |_| { page.set(0); refresh_role(); });
    }
    {
        let refresh_manual = refresh.clone();
        let page = page.clone();
        manual_only.connect_toggled(move |_| { page.set(0); refresh_manual(); });
    }
    {
        let refresh_search = refresh.clone();
        let page = page.clone();
        search.connect_search_changed(move |_| { page.set(0); refresh_search(); });
    }
    {
        let refresh_prev = refresh.clone();
        let page = page.clone();
        prev.connect_clicked(move |_| { page.set(page.get().saturating_sub(1)); refresh_prev(); });
    }
    {
        let refresh_next = refresh.clone();
        let page = page.clone();
        next.connect_clicked(move |_| { page.set(page.get() + 1); refresh_next(); });
    }
    refresh();

    let status_save = status.clone();
    let windows_save = windows.clone();
    let rows_save = rows.clone();
    let reserves_save = reserves.clone();
    let settings_path_save = settings_path.clone();
    save.connect_clicked(move |_| {
        let Some(path) = settings_path_save.clone() else {
            status_save.set_label(&i18n::t(lang, "ui-settings-path-missing"));
            return;
        };
        collect_edits(&rows_save.borrow(), &mut windows_save.borrow_mut(), &mut reserves_save.borrow_mut());
        let mut next = settings::load_settings(&path);
        next.model_context_windows = windows_save.borrow().clone();
        next.model_response_tokens = reserves_save.borrow().clone();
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

struct ResponseDefaults {
    config: Option<toml::Value>,
    planner: Option<u32>,
    coder: Option<u32>,
}

fn positive_number(value: Option<&toml::Value>) -> Option<u32> {
    u32::try_from(value?.as_integer()?).ok().filter(|&value| value > 0)
}

impl ResponseDefaults {
    fn load(project: &str, explicit: &str, ui_settings: &settings::UiSettings) -> Self {
        let config = crate::ui::project_providers::core_config_source(
            project, (!explicit.trim().is_empty()).then_some(explicit),
        ).ok().and_then(|path| {
            let config = std::fs::read_to_string(&path).ok()?.parse::<toml::Value>().ok()?;
            if path.file_name().is_some_and(|name| name == "pyproject.toml") {
                return config.get("tool")?.get("forgepath").cloned();
            }
            Some(config)
        });
        let agent = config.as_ref().and_then(|config| config.get("agent"));
        let planner = ui_settings.planner_response_tokens
            .or_else(|| positive_number(agent.and_then(|agent| agent.get("planner_response_tokens"))));
        let coder = ui_settings.coder_response_tokens
            .or_else(|| positive_number(agent.and_then(|agent| agent.get("coder_response_tokens"))));
        Self { config, planner, coder }
    }

    fn for_model(&self, item: &ModelRowData, role: &str, context_override: Option<u32>) -> u32 {
        let endpoint = self.config.as_ref().and_then(|config| {
            ["providers", "nodes"].into_iter().find_map(|section| {
                config.get(section)?.get(&item.provider)
            })
        });
        let setting = |key| endpoint.and_then(|endpoint| endpoint.get(key));
        let model_value = |key| positive_number(setting(key).and_then(|models| models.get(&item.model)));
        let extra = setting("extra_body");
        let output = extra.and_then(|extra| extra.get("max_completion_tokens").or_else(|| extra.get("max_tokens")));
        let model = positive_number(setting("model_response_tokens")
            .and_then(|roles| roles.get(role))
            .and_then(|models| models.get(&item.model)));
        let role_default = match role {
            "planner" => self.planner,
            "coder" => self.coder,
            _ => None,
        };
        let mut window = context_override
            .or_else(|| model_value("gtk4_model_context_windows"))
            .or_else(|| model_value("model_context_windows"))
            .or_else(|| positive_number(setting("max_ctx")))
            .unwrap_or(4096);
        if let Some(local_window) = positive_number(setting("num_ctx")) {
            window = window.min(local_window);
        }
        // Match the router's budget when no GTK4 response override is present.
        if let Some(value) = model.or(role_default).or_else(|| positive_number(output)) {
            return value.min(window.saturating_sub(1).max(1));
        }
        let automatic_reserve = if role == "planner" { 1024 } else { 4096 };
        automatic_reserve.min((window / 4).max(1))
    }
}

#[derive(Clone)]
struct Row {
    provider: String,
    model: String,
    context: TokenOverride,
    response_fields: Vec<(&'static str, TokenOverride)>,
}

#[derive(Clone)]
struct TokenOverride {
    manual: gtk4::CheckButton,
    spin: gtk4::SpinButton,
}

impl TokenOverride {
    fn new(lang: Lang, value: Option<u32>, default: u32, step: f64, page: f64) -> Self {
        let manual = gtk4::CheckButton::with_label(&i18n::t(lang, "ui-settings-window-manual"));
        let enabled = value.is_some_and(|value| value > 0);
        manual.set_active(enabled);
        let adjustment = gtk4::Adjustment::new(
            f64::from(value.filter(|_| enabled).unwrap_or(default)), 0.0, 2_000_000.0, step, page, 0.0,
        );
        let spin = crate::ui::spin_button(Some(&adjustment), step, 0);
        spin.set_snap_to_ticks(false);
        spin.set_sensitive(enabled);
        let input = spin.clone();
        manual.connect_toggled(move |button| {
            input.set_sensitive(button.is_active());
            if !button.is_active() {
                input.set_value(f64::from(default));
            }
        });
        Self { manual, spin }
    }

    fn append_to(&self, row: &gtk4::Box) {
        row.append(&self.manual);
        row.append(&self.spin);
    }

    fn value(&self) -> Option<u32> {
        self.spin.update();
        let value = self.spin.value_as_int() as u32;
        (self.manual.is_active() && value > 0).then_some(value)
    }
}

fn collect_edits(
    rows: &[Row],
    windows: &mut BTreeMap<String, BTreeMap<String, u32>>,
    reserves: &mut settings::ModelResponseTokens,
) {
    for row in rows {
        if let Some(value) = row.context.value() {
            windows.entry(row.provider.clone()).or_default().insert(row.model.clone(), value);
        } else if let Some(models) = windows.get_mut(&row.provider) {
            models.remove(&row.model);
            if models.is_empty() {
                windows.remove(&row.provider);
            }
        }
        if !row.response_fields.is_empty() {
            let roles = reserves.entry(row.provider.clone()).or_default();
            for (role, input) in &row.response_fields {
                if let Some(value) = input.value() {
                    roles.entry((*role).into()).or_default().insert(row.model.clone(), value);
                } else if let Some(models) = roles.get_mut(*role) {
                    models.remove(&row.model);
                }
            }
            roles.retain(|_, models| !models.is_empty());
            if roles.is_empty() {
                reserves.remove(&row.provider);
            }
        }
    }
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
    reserves: &settings::ModelResponseTokens,
    response_defaults: &ResponseDefaults,
    data: &[ModelRowData],
    lang: Lang,
    role_filter: &str,
    manual_only: bool,
    query: &str,
    page: usize,
    page_size: usize,
) -> usize {
    while let Some(child) = list.first_child() {
        list.remove(&child);
    }
    rows.borrow_mut().clear();

    let filtered: Vec<&ModelRowData> = data.iter().filter(|item| {
        if !item.used { return false; }
        if !role_filter.is_empty() && !item.role.is_empty() && item.role != role_filter { return false; }
        let current = windows.borrow().get(&item.provider).and_then(|m| m.get(&item.model)).copied();
        let has_reserve = reserves.get(&item.provider).is_some_and(|roles| {
            roles.iter().any(|(role, models)| (role_filter.is_empty() || role == role_filter) && models.contains_key(&item.model))
        });
        if manual_only && current.is_none() && !has_reserve { return false; }
        if !query.is_empty() {
            let hay = format!("{} {} {} {}", item.label.to_lowercase(), item.provider.to_lowercase(), item.model.to_lowercase(), item.role.to_lowercase());
            if !hay.contains(query) { return false; }
        }
        true
    }).collect();
    let total = filtered.len();
    let start = page.saturating_mul(page_size).min(total);
    let end = (start + page_size).min(total);

    for item in filtered.into_iter().skip(start).take(end - start) {
        let current = windows.borrow().get(&item.provider).and_then(|m| m.get(&item.model)).copied();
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

        let context = TokenOverride::new(lang, current, 0, 1024.0, 8192.0);
        context.append_to(&row_box);
        let card = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
        card.set_margin_top(8);
        card.set_margin_bottom(8);
        card.set_margin_start(12);
        card.set_margin_end(12);
        card.append(&row_box);
        card.append(&gtk4::Label::builder()
            .label(i18n::t(lang, "ui-model-limits-responses"))
            .xalign(0.0)
            .wrap(true)
            .build());
        let fields = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
        let response_fields = ROLES.iter().filter(|(role, _)| role_filter.is_empty() || role_filter == *role)
            .map(|&(role, label)| {
                let value = reserves.get(&item.provider).and_then(|roles| roles.get(role))
                    .and_then(|models| models.get(&item.model)).copied();
                let input = TokenOverride::new(lang, value, response_defaults.for_model(item, role, current), 100.0, 1000.0);
                let caption = i18n::t(lang, label);
                input.spin.update_property(&[gtk4::accessible::Property::Label(&caption)]);
                let manual_caption = format!("{caption}: {}", i18n::t(lang, "ui-settings-window-manual"));
                input.manual.update_property(&[gtk4::accessible::Property::Label(&manual_caption)]);
                let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
                row.append(&gtk4::Label::builder().label(&caption).xalign(0.0).hexpand(true).build());
                input.append_to(&row);
                fields.append(&row);
                (role, input)
            }).collect();
        card.append(&fields);
        list.append(&gtk4::Frame::builder().child(&card).build());
        rows.borrow_mut().push(Row { provider: item.provider.clone(), model: item.model.clone(), context, response_fields });
    }

    if rows.borrow().is_empty() {
        list.append(&gtk4::Label::builder().label(&i18n::t(lang, "ui-model-limits-empty")).xalign(0.0).wrap(true).css_classes(["dim-label"]).build());
    }
    total
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn response_defaults_resolve_by_provider_model_and_role() {
        let defaults = ResponseDefaults {
            config: Some(toml::from_str(r#"
                [providers.first]
                max_ctx = 8192
                [providers.first.model_response_tokens.coder]
                "model-a" = 3000

                [providers.second]
                max_ctx = 4096
                [providers.second.model_response_tokens.coder]
                "model-a" = 1500
            "#).unwrap()),
            planner: None,
            coder: Some(2000),
        };
        let row = |provider: &str, model: &str| ModelRowData {
            provider: provider.into(),
            model: model.into(),
            label: String::new(),
            role: String::new(),
            used: true,
        };
        let first = row("first", "model-a");
        let second = row("second", "model-a");
        assert_eq!(defaults.for_model(&first, "coder", None), 3000);
        assert_eq!(defaults.for_model(&second, "coder", None), 1500);
        assert_eq!(defaults.for_model(&row("first", "model-b"), "coder", None), 2000);
        assert_eq!(defaults.for_model(&first, "reviewer", None), 2048);
        assert_eq!(defaults.for_model(&second, "reviewer", None), 1024);
        assert_eq!(defaults.for_model(&first, "coder", Some(2048)), 2047);
    }
}
