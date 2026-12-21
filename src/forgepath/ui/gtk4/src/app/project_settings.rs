use gtk4::prelude::*;
use std::cell::RefCell;
use std::rc::Rc;

use crate::i18n::Lang;
use crate::ui;
use crate::ui::SharedState;

pub(super) fn rebuild_project_settings_page(
    holder: &gtk4::Box,
    project: Option<String>,
    _state: SharedState,
    status: gtk4::Label,
    stack: gtk4::Stack,
    lang: Lang,
) {
    while let Some(child) = holder.first_child() {
        holder.remove(&child);
    }

    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_top(20);
    page.set_margin_bottom(20);
    page.set_margin_start(20);
    page.set_margin_end(20);

    let t = crate::i18n::I18n::new(lang);
    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder()
        .label(&t.text("ui-project-settings-title"))
        .halign(gtk4::Align::Start)
        .hexpand(true)
        .css_classes(["title-2"])
        .build();
    top.append(&title);
    let back = gtk4::Button::with_label(&t.text("common-close"));
    {
        let stack = stack.clone();
        back.connect_clicked(move |_| stack.set_visible_child_name("chat"));
    }
    top.append(&back);
    top.set_margin_start(20);
    top.set_margin_end(20);
    top.set_margin_top(12);
    holder.append(&top);

    let Some(project_path) = project else {
        let msg = gtk4::Label::builder()
            .label(&t.text("ui-project-settings-select-first"))
            .halign(gtk4::Align::Start)
            .wrap(true)
            .build();
        page.append(&msg);
        holder.append(&page);
        return;
    };

    let cfg = std::rc::Rc::new(std::cell::RefCell::new(
        crate::services::project_settings::load_project_settings(&project_path),
    ));
    let cfg_init = cfg.borrow().clone();
    let global = std::rc::Rc::new(std::cell::RefCell::new(
        crate::services::settings::load_global_settings(),
    ));
    let global_init = global.borrow().clone();

    let hint = gtk4::Label::builder()
        .label(&t.text("ui-project-settings-hint"))
        .halign(gtk4::Align::Start)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&hint);

    // Identity
    let id_title = gtk4::Label::builder().label(&t.text("ui-project-settings-identity")).halign(gtk4::Align::Start).css_classes(["heading"]).build();
    page.append(&id_title);
    let name_entry = gtk4::Entry::builder().text(&cfg_init.name).placeholder_text(&t.text("ui-project-settings-name-placeholder")).build();
    page.append(&ui::settings_row(&t.text("ui-project-settings-name-placeholder"), &name_entry));
    let path_entry = gtk4::Entry::builder().text(&cfg_init.path).placeholder_text(&t.text("ui-project-settings-path-placeholder")).build();
    path_entry.set_editable(false);
    page.append(&ui::settings_row(&t.text("ui-project-settings-path-placeholder"), &path_entry));
    let notes = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    notes.buffer().set_text(&cfg_init.notes);
    let notes_scroll = gtk4::ScrolledWindow::builder().min_content_height(80).child(&notes).build();
    let notes_label = t.text("ui-project-settings-notes");
    notes.update_property(&[gtk4::accessible::Property::Label(&notes_label)]);
    page.append(&ui::settings_row(&notes_label, &notes_scroll));

    // Run defaults
    let run_title = gtk4::Label::builder().label(&t.text("ui-project-settings-run-defaults")).halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    page.append(&run_title);
    let dry_run = gtk4::CheckButton::with_label(&t.text("ui-project-settings-dry-run-default"));
    dry_run.set_active(cfg_init.dry_run_default);
    let no_branch = gtk4::CheckButton::with_label(&t.text("ui-project-settings-no-branch"));
    no_branch.set_active(cfg_init.no_branch_default);
    page.append(&dry_run);
    page.append(&no_branch);

    // Project-specific config path wins; global is a backward-compat fallback.
    let core_config_path_init = if !cfg_init.core_config_path.trim().is_empty() { cfg_init.core_config_path.clone() } else { global_init.core_config_path.clone() };
    let core_cfg = gtk4::Entry::builder().text(&core_config_path_init).placeholder_text(&t.text("ui-project-settings-core-config-placeholder")).build();
    page.append(&ui::settings_row(&t.text("ui-project-settings-core-config"), &core_cfg));
    let db_label = t.text("ui-project-routing-db");
    let routing_db = crate::ui::combo_box_text();
    routing_db.append(Some("inherit"), &t.text("ui-project-routing-db-inherit"));
    routing_db.append(Some("auto"), &t.text("ui-project-routing-db-auto"));
    routing_db.append(Some("off"), &t.text("ui-project-routing-db-off"));
    routing_db.append(Some("custom"), &t.text("ui-project-routing-db-custom"));
    let routing_state_db_init = if !global_init.routing_state_db.trim().is_empty() { global_init.routing_state_db.clone() } else { cfg_init.routing_state_db.clone() };
    routing_db.set_active_id(Some(match routing_state_db_init.as_str() {
        "auto" => "auto",
        "off" => "off",
        "" => "inherit",
        _ => "custom",
    }));
    page.append(&ui::settings_row(&db_label, &routing_db));
    let routing_db_path = gtk4::Entry::new();
    let path_label = t.text("ui-project-routing-db-path");
    routing_db_path.set_placeholder_text(Some(&path_label));
    let routing_path_row = ui::settings_row(&path_label, &routing_db_path);
    if routing_db.active_id().as_deref() == Some("custom") {
        routing_db_path.set_text(&routing_state_db_init);
    }
    routing_path_row.set_visible(routing_db.active_id().as_deref() == Some("custom"));
    let path_input = routing_path_row.downgrade();
    routing_db.connect_changed(move |combo| {
        if let Some(input) = path_input.upgrade() {
            input.set_visible(combo.active_id().as_deref() == Some("custom"));
        }
    });
    page.append(&routing_path_row);

    let lan_label = t.text("ui-project-lan-allowlist");
    let lan_allowlist_init = if !cfg_init.lan_allowlist.trim().is_empty() { cfg_init.lan_allowlist.clone() } else { global_init.lan_allowlist.clone() };
    let lan_allowlist_entry = gtk4::Entry::builder()
        .text(&lan_allowlist_init)
        .placeholder_text(&t.text("ui-project-lan-allowlist-placeholder"))
        .build();
    page.append(&ui::settings_row(&lan_label, &lan_allowlist_entry));

    let model_limits = gtk4::Button::with_label(&t.text("ui-model-limits-open"));
    model_limits.set_halign(gtk4::Align::Start);
    {
        let project = project_path.clone();
        model_limits.connect_clicked(move |btn| {
            let root = btn.root().and_then(|r| r.downcast::<gtk4::Window>().ok());
            crate::ui::model_limits::present(root.as_ref(), &project, lang);
        });
    }
    page.append(&ui::settings_row(&t.text("ui-model-limits-title"), &model_limits));

    let tool_loop_cb = gtk4::CheckButton::with_label(&t.text("ui-project-tool-loop"));
    tool_loop_cb.set_active(if global_init.tool_loop_default || cfg_init.tool_loop_default { true } else { false });
    let hot_reload_cb = gtk4::CheckButton::with_label(&t.text("ui-project-hot-reload"));
    hot_reload_cb.set_active(if global_init.hot_reload || cfg_init.hot_reload { true } else { false });
    let rate_limits_cb = gtk4::CheckButton::with_label(&t.text("ui-project-rate-limits"));
    rate_limits_cb.set_active(if global_init.rate_limits_enabled || cfg_init.rate_limits_enabled { true } else { false });
    page.append(&tool_loop_cb);
    page.append(&hot_reload_cb);
    page.append(&rate_limits_cb);

    let auto_sync_label = t.text("ui-project-auto-sync-models");
    let auto_sync = crate::ui::combo_box_text();
    auto_sync.append(Some("off"), &t.text("ui-project-auto-sync-off"));
    auto_sync.append(Some("suggest"), &t.text("ui-project-auto-sync-suggest"));
    auto_sync.append(Some("apply"), &t.text("ui-project-auto-sync-apply"));
    let auto_sync_init = if !global_init.auto_sync_models.trim().is_empty() { global_init.auto_sync_models.clone() } else { cfg_init.auto_sync_models.clone() };
    auto_sync.set_active_id(Some(match auto_sync_init.as_str() { "suggest" => "suggest", "apply" => "apply", _ => "off" }));
    page.append(&ui::settings_row(&auto_sync_label, &auto_sync));

    let quota_attempts = gtk4::SpinButton::with_range(1.0, 20.0, 1.0);
    quota_attempts.set_digits(0);
    let quota_attempts_init = global_init.max_quota_attempts_per_account.or(cfg_init.max_quota_attempts_per_account).unwrap_or(1);
    quota_attempts.set_value(quota_attempts_init as f64);
    page.append(&ui::settings_row(&t.text("ui-project-max-quota-attempts-per-account"), &quota_attempts));

    let role_page = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(12).margin_top(20).margin_bottom(20).margin_start(20).margin_end(20).build();
    let collect_provider_modes = ui::project_providers::append_choices(&role_page, &project_path, &cfg_init, lang);

    use crate::services::{project_settings, router_drafts, settings};
    let address_editor = gtk4::Expander::new(Some(&t.text("ui-project-provider-addresses")));
    let address_content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    let address_help = gtk4::Label::builder()
        .label(t.text("ui-project-provider-addresses-help"))
        .wrap(true)
        .xalign(0.0)
        .build();
    address_content.append(&address_help);
    let address_rows = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let rows = Rc::new(RefCell::new(std::collections::BTreeMap::<String, [gtk4::Entry; 4]>::new()));
    let catalog_dir = settings::default_settings_file()
        .and_then(|path| settings::load_settings(&path).provider_catalog_dir
            .map(|dir| settings::resolve_catalog_dir(&path, &dir)))
        .unwrap_or_else(|| router_drafts::catalog_directory(std::path::Path::new(&project_path)));
    let mut providers = std::collections::BTreeMap::new();
    for dir in [Some(catalog_dir), router_drafts::ui_drafts_dir()].into_iter().flatten() {
        for entry in router_drafts::list_directory(&dir).unwrap_or_default() {
            let Ok((form, value)) = router_drafts::load_form(&entry.path) else { continue; };
            if form.id.is_empty() || form.tier == "local" { continue; }
            let mut fields = [false; 4];
            for key in ["base_url", "base_url_template", "models_addr", "openai_base_url", "native_base_url"] {
                if let Some(url) = value.get("provider").and_then(|p| p.get(key)).and_then(toml::Value::as_str) {
                    for (needed, found) in fields.iter_mut().zip(project_settings::required_address_fields(url)) {
                        *needed |= found;
                    }
                }
            }
            if let Some((_, _, previous)) = providers.get(&form.id) {
                for (needed, existing) in fields.iter_mut().zip(*previous) {
                    *needed |= existing;
                }
            }
            let tiers: Vec<_> = std::iter::once(form.tier.as_str())
                .chain(form.tiers.iter().map(|tier| tier.label.as_str()))
                .map(|tier| tier.trim().to_ascii_lowercase())
                .collect();
            let has = |labels: &[&str]| tiers.iter().any(|tier| labels.contains(&tier.as_str()));
            let combined = has(&["free_and_pay_as_you_go"]);
            let free = combined || has(&["free"]);
            let payg = combined || has(&["pay_as_you_go"]);
            let filters = [
                free,
                payg || has(&["paid", "developer", "subscription"]),
                has(&["trial"]),
                payg,
                free && payg,
            ];
            let label = if form.name.is_empty() { form.id.clone() } else { format!("{} ({})", form.name, form.id) };
            providers.insert(form.id, (label, filters, fields));
        }
    }
    let providers = Rc::new(providers);
    let append_address = {
        let address_rows = address_rows.clone();
        let rows = rows.clone();
        let providers = providers.clone();
        move |id: &str, address: &project_settings::ProviderAddress| {
            if rows.borrow().contains_key(id) { return; }
            let group = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
            let name = providers.get(id).map(|p| p.0.as_str()).unwrap_or(id);
            group.append(&gtk4::Label::builder().label(name).xalign(0.0).css_classes(["heading"]).build());
            let fields = providers.get(id).map(|p| p.2).unwrap_or([true; 4]);
            let values = [&address.resource_name, &address.account_id, &address.workspace_id, &address.region];
            let entries = std::array::from_fn(|index| {
                let key = project_settings::ADDRESS_FIELDS[index];
                let display = crate::i18n::t(lang, key);
                let entry = gtk4::Entry::builder().text(values[index]).build();
                let hint = crate::i18n::t(lang, ["ui-project-resource-hint", "ui-project-account-hint",
                    "ui-project-workspace-hint", "ui-project-region-hint"][index]);
                entry.set_tooltip_text(Some(&hint));
                entry.update_property(&[gtk4::accessible::Property::Label(&display),
                    gtk4::accessible::Property::Description(&hint)]);
                if fields[index] {
                    group.append(&ui::settings_row(&display, &entry));
                }
                entry
            });
            let remove = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove"));
            let weak_group = group.downgrade();
            let weak_rows = Rc::downgrade(&rows);
            let id = id.to_owned();
            let removed_id = id.clone();
            remove.connect_clicked(move |_| {
                if let Some(rows) = weak_rows.upgrade() {
                    rows.borrow_mut().remove(&removed_id);
                }
                if let Some(group) = weak_group.upgrade() {
                    if let Some(parent) = group.parent().and_downcast::<gtk4::Box>() {
                        parent.remove(&group);
                    }
                }
            });
            group.append(&remove);
            address_rows.append(&group);
            rows.borrow_mut().insert(id, entries);
        }
    };
    for (id, address) in &cfg_init.provider_addresses {
        append_address(id, address);
    }
    let tier_filter = crate::ui::drop_down_strings(&[
        &t.text("ui-project-provider-all"), &t.text("ui-router-default-tier-free"),
        &t.text("ui-router-default-tier-paid"),
        &t.text("ui-router-default-tier-trial"),
        &t.text("ui-router-default-tier-payg"),
        &t.text("ui-router-default-tier-free-payg"),
    ]);
    tier_filter.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-project-provider-filter"))]);
    let picker = crate::ui::drop_down_strings(&[]);
    picker.set_expression(Some(gtk4::PropertyExpression::new(
        gtk4::StringObject::static_type(), None::<gtk4::Expression>, "string",
    )));
    picker.set_enable_search(true);
    picker.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-project-provider-id"))]);
    let add_address = gtk4::Button::with_label(&t.text("ui-project-provider-add"));
    let ids = Rc::new(RefCell::new(Vec::new()));
    let refresh_picker = {
        let ids = ids.clone();
        let providers = providers.clone();
        let picker = picker.clone();
        let add_address = add_address.clone();
        move |filter: u32| {
            let options: Vec<_> = providers.iter().filter(|(_, (_, tiers, fields))| {
                fields.iter().any(|needed| *needed) && match filter {
                    0 => true,
                    index => tiers.get(index as usize - 1).copied().unwrap_or(false),
                }
            }).collect();
            let labels: Vec<_> = options.iter().map(|(_, (label, _, _))| label.as_str()).collect();
            *ids.borrow_mut() = options.iter().map(|(id, _)| (*id).clone()).collect();
            picker.set_model(Some(&gtk4::StringList::new(&labels)));
            add_address.set_sensitive(!labels.is_empty());
        }
    };
    refresh_picker(0);
    tier_filter.connect_selected_notify(move |filter| refresh_picker(filter.selected()));
    {
        let picker = picker.clone();
        add_address.connect_clicked(move |_| {
            if let Some(id) = ids.borrow().get(picker.selected() as usize) {
                append_address(id, &Default::default());
            }
        });
    }
    address_content.append(&ui::settings_row(&t.text("ui-project-provider-filter"), &tier_filter));
    address_content.append(&ui::settings_row(&t.text("ui-project-provider-id"), &picker));
    add_address.set_halign(gtk4::Align::End);
    address_content.append(&add_address);
    address_content.append(&address_rows);
    address_editor.set_child(Some(&address_content));
    page.append(&address_editor);

    let gi_content = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(12).margin_top(12).margin_bottom(12).margin_start(12).margin_end(12)
        .build();
    let gi_card = gtk4::Frame::builder().child(&gi_content).css_classes(["card"]).build();
    gi_content.append(&gtk4::Label::builder().label(t.text("ui-gitignore-title"))
        .xalign(0.0).css_classes(["heading"]).build());
    let gi_hint = gtk4::Label::builder()
        .label(&crate::i18n::t(lang, "ui-gitignore-hint"))
        .halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    gi_content.append(&gi_hint);
    let gi_list = gtk4::FlowBox::builder()
        .selection_mode(gtk4::SelectionMode::None)
        .column_spacing(6)
        .row_spacing(6)
        .max_children_per_line(24)
        .build();
    gi_content.append(&gi_list);
    let gi_patterns: std::rc::Rc<std::cell::RefCell<Vec<String>>> = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
    let gi_status = gtk4::Label::builder().label("").halign(gtk4::Align::Start).css_classes(["dim-label"]).build();

    type RebuildFn = std::rc::Rc<dyn Fn()>;
    let rebuild_gitignore_rows: std::rc::Rc<std::cell::RefCell<Option<RebuildFn>>> = std::rc::Rc::new(std::cell::RefCell::new(None));
    {
        let gi_list = gi_list.clone();
        let gi_patterns = gi_patterns.clone();
        let rebuild_holder = Rc::downgrade(&rebuild_gitignore_rows);
        let rebuild: RebuildFn = std::rc::Rc::new(move || {
            while let Some(child) = gi_list.first_child() { gi_list.remove(&child); }
            let patterns = gi_patterns.borrow().clone();
            for (idx, pat) in patterns.iter().enumerate() {
                if matches!(pat.as_str(), "# Generated/managed by Forgepath scaffold" | "# Forgepath scaffold") {
                    continue;
                }
                let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 4);
                row.add_css_class("card");
                row.set_halign(gtk4::Align::Start);
                let blank = crate::i18n::t(lang, "ui-gitignore-blank");
                let display = if pat.is_empty() { blank.as_str() } else { pat.as_str() };
                let label = gtk4::Label::builder().label(display).margin_start(8)
                    .max_width_chars(40).ellipsize(gtk4::pango::EllipsizeMode::End)
                    .selectable(true).build();
                label.add_css_class("monospace");
                label.set_tooltip_text(Some(display));
                let remove = gtk4::Button::from_icon_name("window-close-symbolic");
                remove.add_css_class("flat");
                remove.add_css_class("circular");
                let remove_label = format!("{} {}", crate::i18n::t(lang, "ui-gitignore-remove"), display);
                remove.set_tooltip_text(Some(&remove_label));
                remove.update_property(&[gtk4::accessible::Property::Label(&remove_label)]);
                let gi_patterns_c = gi_patterns.clone();
                let rebuild_holder_c = rebuild_holder.clone();
                remove.connect_clicked(move |_| {
                    let mut p = gi_patterns_c.borrow_mut();
                    if idx < p.len() { p.remove(idx); }
                    drop(p);
                    if let Some(holder) = rebuild_holder_c.upgrade() {
                        if let Some(rebuild) = holder.borrow().as_ref() { rebuild(); }
                    }
                });
                row.append(&label);
                row.append(&remove);
                gi_list.insert(&row, -1);
            }
        });
        *rebuild_gitignore_rows.borrow_mut() = Some(rebuild);
    }

    let gi_path = std::path::Path::new(&project_path).join(".gitignore");
    let read_gitignore = move || match std::fs::read_to_string(&gi_path) {
        Ok(content) => Ok(Some(content)),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(error) => Err(error),
    };
    let initial = read_gitignore();
    let can_save = initial.is_ok();
    if let Err(error) = &initial {
        gi_status.set_label(&crate::i18n::tf(lang, "ui-gitignore-read-failed", &[("error", &error.to_string())]));
    }
    let snapshot = Rc::new(RefCell::new(initial.ok().flatten()));
    if let Some(content) = snapshot.borrow().as_ref() {
        *gi_patterns.borrow_mut() = content.lines().map(str::to_owned).collect();
    }
    if let Some(rebuild) = rebuild_gitignore_rows.borrow().as_ref() { rebuild(); }

    let gi_entry = gtk4::TextView::builder().monospace(true).wrap_mode(gtk4::WrapMode::WordChar).build();
    let input_label = crate::i18n::t(lang, "ui-gitignore-add-placeholder");
    gi_entry.update_property(&[gtk4::accessible::Property::Label(&input_label)]);
    gi_entry.set_left_margin(8);
    gi_entry.set_right_margin(8);
    gi_entry.set_top_margin(6);
    gi_entry.set_bottom_margin(6);
    let input = gtk4::ScrolledWindow::builder().min_content_height(72)
        .has_frame(true).hexpand(true).child(&gi_entry).build();
    let gi_add = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-gitignore-add"));
    gi_add.set_valign(gtk4::Align::End);
    let gi_add_row = ui::settings_row(&input_label, &input);
    gi_add_row.append(&gi_add);
    gi_content.append(&gi_add_row);

    let gi_actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let gi_save = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-gitignore-save"));
    gi_save.set_sensitive(can_save);
    gi_status.set_accessible_role(gtk4::AccessibleRole::Status);
    gi_save.add_css_class("suggested-action");
    let profiles = crate::services::scaffold::PROFILES;
    let gi_profile = crate::ui::drop_down_strings(&profiles);
    let profile_label = t.text("ui-gitignore-profile");
    gi_profile.update_property(&[gtk4::accessible::Property::Label(&profile_label)]);
    gi_profile.set_selected(profiles.iter().position(|name| *name == cfg_init.structure.profile).unwrap_or(4) as u32);
    let gi_defaults = gtk4::Button::with_label(&t.text("ui-gitignore-add-defaults"));
    gi_defaults.set_sensitive(profiles.get(gi_profile.selected() as usize).is_some());
    let weak_defaults = gi_defaults.downgrade();
    gi_profile.connect_selected_notify(move |picker| {
        if let Some(button) = weak_defaults.upgrade() {
            button.set_sensitive(profiles.get(picker.selected() as usize).is_some());
        }
    });
    let profile_row = ui::settings_row(&profile_label, &gi_profile);
    profile_row.append(&gi_defaults);
    let structure = gtk4::Expander::new(Some(&t.text("ui-project-structure")));
    let structure_content = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    structure_content.append(&profile_row);
    let folders = gtk4::FlowBox::builder().selection_mode(gtk4::SelectionMode::None)
        .column_spacing(6).row_spacing(6).max_children_per_line(24).build();
    structure_content.append(&folders);
    let refresh_folders = {
        let project_path = project_path.clone();
        let folders = folders.clone();
        move |selection: u32| {
            while let Some(child) = folders.first_child() {
                folders.remove(&child);
            }
            let Some(profile) = profiles.get(selection as usize) else { return; };
            let mut paths = crate::services::scaffold::profile_directories(profile);
            for path in crate::services::project_settings::load_project_settings(&project_path).structure_folders {
                if !paths.contains(&path) {
                    paths.push(path);
                }
            }
            if paths.is_empty() {
                folders.insert(&gtk4::Label::new(Some(&crate::i18n::t(lang, "ui-project-folders-empty"))), -1);
            }
            for path in paths {
                let exists = std::path::Path::new(&project_path).join(&path).is_dir();
                let key = if exists { "ui-project-folder-present" } else { "ui-project-folder-missing" };
                let text = crate::i18n::tf(lang, key, &[("path", &path)]);
                let tag = gtk4::Label::builder().label(&text).wrap(true)
                    .margin_top(4).margin_bottom(4).margin_start(8).margin_end(8)
                    .css_classes(["card"]).build();
                folders.insert(&tag, -1);
            }
        }
    };
    refresh_folders(gi_profile.selected());
    {
        let refresh_folders = refresh_folders.clone();
        gi_profile.connect_selected_notify(move |picker| refresh_folders(picker.selected()));
    }
    let create_structure = gtk4::Button::with_label(&t.text("ui-project-create-structure"));
    create_structure.set_halign(gtk4::Align::Start);
    let structure_status = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    structure_status.set_accessible_role(gtk4::AccessibleRole::Status);
    {
        let profile_picker = gi_profile.clone();
        let project_path = project_path.clone();
        let status = structure_status.clone();
        let snapshot = snapshot.clone();
        let patterns = gi_patterns.clone();
        let rebuild = rebuild_gitignore_rows.clone();
        let read = read_gitignore.clone();
        let gitignore_status = gi_status.clone();
        let refresh_folders = refresh_folders.clone();
        create_structure.connect_clicked(move |_| {
            let Some(profile) = profiles.get(profile_picker.selected() as usize) else { return; };
            let settings = crate::services::settings::ScaffoldSettings {
                profile: (*profile).to_owned(),
                ..Default::default()
            };
            let plan = crate::services::scaffold::plan(&project_path, &settings);
            let created = crate::services::scaffold::create_missing_in(&project_path, &plan);
            refresh_folders(profile_picker.selected());
            if !plan.gitignore_missing.is_empty() {
                let unchanged = can_save && read().ok().as_ref() == Some(&*snapshot.borrow())
                    && patterns.borrow().iter().map(String::as_str).eq(
                        snapshot.borrow().as_deref().unwrap_or_default().lines()
                    );
                let key = if !unchanged {
                    "ui-gitignore-structure-pending"
                } else if crate::services::scaffold::apply_gitignore(&plan) {
                    if let Ok(Some(content)) = read() {
                        *patterns.borrow_mut() = content.lines().map(str::to_owned).collect();
                        *snapshot.borrow_mut() = Some(content);
                        if let Some(rebuild) = rebuild.borrow().as_ref() { rebuild(); }
                    }
                    "ui-gitignore-saved"
                } else {
                    "ui-gitignore-save-failed"
                };
                gitignore_status.set_label(&crate::i18n::t(lang, key));
                if key != "ui-gitignore-saved" {
                    status.set_label(&crate::i18n::t(lang, key));
                    return;
                }
            }
            let failed: Vec<_> = plan.missing.iter().filter(|path| !created.contains(path))
                .map(String::as_str).collect();
            let message = if !failed.is_empty() {
                crate::i18n::tf(lang, "ui-project-create-structure-failed", &[("paths", &failed.join(", "))])
            } else if created.is_empty() {
                crate::i18n::t(lang, "ui-project-create-structure-ready")
            } else {
                crate::i18n::tf(lang, "ui-project-create-structure-done", &[("paths", &created.join(", "))])
            };
            status.set_label(&message);
        });
    }
    structure_content.append(&create_structure);
    structure_content.append(&structure_status);
    let folder_label = t.text("ui-project-add-folders-hint");
    let folder_input = gtk4::TextView::builder().monospace(true).build();
    folder_input.update_property(&[gtk4::accessible::Property::Label(&folder_label)]);
    let folder_scroll = gtk4::ScrolledWindow::builder().min_content_height(72)
        .has_frame(true).child(&folder_input).build();
    let folder_input_row = ui::settings_row(&folder_label, &folder_scroll);
    let add_folders = gtk4::Button::with_label(&t.text("ui-gitignore-add"));
    add_folders.set_valign(gtk4::Align::End);
    folder_input_row.append(&add_folders);
    structure_content.append(&folder_input_row);
    {
        let project_path = project_path.clone();
        let profile = gi_profile.clone();
        let status = structure_status.clone();
        add_folders.connect_clicked(move |_| {
            let buffer = folder_input.buffer();
            let text = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
            let mut current = crate::services::project_settings::load_project_settings(&project_path);
            let mut failures = Vec::new();
            for path in text.lines().map(str::trim).filter(|path| !path.is_empty()) {
                match crate::services::scaffold::create_project_folder(std::path::Path::new(&project_path), path) {
                    Ok(()) => {
                        if !current.structure_folders.iter().any(|saved| saved == path) {
                            current.structure_folders.push(path.to_owned());
                        }
                    }
                    Err(error) => failures.push(format!("{path}: {error}")),
                }
            }
            if let Err(error) = crate::services::project_settings::save_project_settings(&current) {
                status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &error.to_string())]));
                return;
            }
            refresh_folders(profile.selected());
            if failures.is_empty() {
                buffer.set_text("");
                status.set_label(&crate::i18n::t(lang, "ui-project-settings-saved"));
            } else {
                status.set_label(&crate::i18n::tf(lang, "ui-project-create-structure-failed", &[("paths", &failures.join(", "))]));
            }
        });
    }
    structure_content.append(&gi_card);
    structure.set_child(Some(&structure_content));
    page.append(&structure);

    gi_actions.append(&gi_save);
    gi_actions.append(&gi_status);
    gi_content.append(&gi_actions);

    let persist_gitignore = {
        let project_path_c2 = project_path.clone();
        let snapshot = snapshot.clone();
        let gi_status_c = gi_status.clone();
        move |patterns: &[String]| -> bool {
            if !can_save { return false; }
            let gi_path = std::path::Path::new(&project_path_c2).join(".gitignore");
            match read_gitignore() {
                Ok(current) if current == *snapshot.borrow() => {}
                Ok(_) => {
                    gi_status_c.set_label(&crate::i18n::t(lang, "ui-gitignore-conflict"));
                    return false;
                }
                Err(error) => {
                    gi_status_c.set_label(&crate::i18n::tf(lang, "ui-gitignore-read-failed", &[("error", &error.to_string())]));
                    return false;
                }
            }
            let original = snapshot.borrow();
            let separator = if original.as_deref().is_some_and(|text| text.contains("\r\n")) { "\r\n" } else { "\n" };
            let mut content = patterns.join(separator);
            if !patterns.is_empty() && original.as_deref().is_none_or(|text| text.is_empty() || text.ends_with('\n')) {
                content.push_str(separator);
            }
            drop(original);
            match std::fs::write(&gi_path, &content) {
                Ok(()) => {
                    *snapshot.borrow_mut() = Some(content);
                    gi_status_c.set_label(&crate::i18n::t(lang, "ui-gitignore-saved"));
                    true
                }
                Err(e) => {
                    gi_status_c.set_label(&format!("{}: {e}", crate::i18n::t(lang, "ui-gitignore-save-failed")));
                    false
                }
            }
        }
    };


    let append_gitignore = {
        let snapshot = snapshot.clone();
        let patterns = gi_patterns.clone();
        let rebuild = rebuild_gitignore_rows.clone();
        let persist = persist_gitignore.clone();
        move |additions: Vec<String>| {
            if additions.is_empty() {
                return true;
            }
            let mut stored: Vec<_> = snapshot.borrow().as_deref().unwrap_or_default()
                .lines().map(str::to_owned).collect();
            stored.extend(additions.iter().cloned());
            if !persist(&stored) {
                return false;
            }
            patterns.borrow_mut().extend(additions);
            if let Some(rebuild) = rebuild.borrow().as_ref() { rebuild(); }
            true
        }
    };
    {
        let patterns = gi_patterns.clone();
        gi_save.connect_clicked(move |_| { persist_gitignore(&patterns.borrow()); });
    }
    {
        let append = append_gitignore.clone();
        gi_add.connect_clicked(move |_| {
            let buffer = gi_entry.buffer();
            let text = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
            if append(text.lines().map(str::to_owned).collect()) {
                buffer.set_text("");
            }
        });
    }
    {
        let patterns = gi_patterns.clone();
        let gi_profile = gi_profile.clone();
        gi_defaults.connect_clicked(move |_| {
            let Some(profile) = profiles.get(gi_profile.selected() as usize) else { return; };
            let defaults = crate::services::scaffold::gitignore_lines(profile).into_iter()
                .filter(|pattern| !patterns.borrow().contains(pattern)).collect();
            append_gitignore(defaults);
        });
    }



    // Security-sensitive settings tab
    let security_page = gtk4::Box::builder().orientation(gtk4::Orientation::Vertical)
        .spacing(12).margin_top(20).margin_bottom(20).margin_start(20).margin_end(20).build();
    let sec_title = gtk4::Label::builder().label(&t.text("ui-project-security-title")).halign(gtk4::Align::Start).css_classes(["heading"]).build();
    security_page.append(&sec_title);
    let sec_hint = gtk4::Label::builder().label(&t.text("ui-project-security-hint")).halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    security_page.append(&sec_hint);

    let guard_label = t.text("ui-project-prompt-guard");
    let guard_mode = crate::ui::combo_box_text();
    for (id, label) in [
        ("inherit", "ui-project-prompt-guard-inherit"),
        ("on", "ui-project-prompt-guard-on"),
        ("off", "ui-project-prompt-guard-off"),
    ] {
        guard_mode.append(Some(id), &t.text(label));
    }
    let prompt_guard_enabled_init = global_init.prompt_guard_enabled.or(cfg_init.prompt_guard_enabled);
    guard_mode.set_active_id(Some(match prompt_guard_enabled_init {
        Some(true) => "on",
        Some(false) => "off",
        None => "inherit",
    }));
    security_page.append(&ui::settings_row(&guard_label, &guard_mode));

    let guard_model_label = t.text("ui-project-prompt-guard-model");
    let guard_model = gtk4::Entry::builder().text(&if !global_init.prompt_guard_model_path.trim().is_empty() { global_init.prompt_guard_model_path.clone() } else { cfg_init.prompt_guard_model_path.clone() }).build();
    let guard_model_row = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    guard_model_row.append(&ui::settings_row(&guard_model_label, &guard_model));
    let guard_download = gtk4::Button::with_label(&t.text("prompt-guard-models-title"));
    guard_download.set_halign(gtk4::Align::End);
    guard_download.connect_clicked({
        let model = guard_model.downgrade();
        move |button| {
            let Some(parent) = button.root().and_then(|root| root.downcast::<gtk4::Window>().ok()) else { return };
            if let Some(model) = model.upgrade() {
                ui::prompt_guard_models::present(&parent, lang, &model);
            }
        }
    });
    guard_model_row.append(&guard_download);
    guard_model_row.append(&gtk4::Label::builder()
        .label(t.text("ui-project-prompt-guard-help"))
        .wrap(true)
        .xalign(0.0)
        .build());
    let guard_web_label = t.text("ui-project-prompt-guard-web");
    let guard_web_mode = crate::ui::combo_box_text();
    guard_web_mode.set_widget_name("prompt-guard-web-mode");
    guard_web_mode.append(Some("warn"), &t.text("ui-project-prompt-guard-web-warn"));
    guard_web_mode.append(Some("filter"), &t.text("ui-project-prompt-guard-web-filter"));
    guard_web_mode.set_active_id(Some(if if global_init.prompt_guard_filter_web || cfg_init.prompt_guard_filter_web { true } else { false } { "filter" } else { "warn" }));
    guard_model_row.append(&ui::settings_row(&guard_web_label, &guard_web_mode));
    guard_model_row.set_visible(guard_mode.active_id().as_deref() == Some("on"));
    let model_row = guard_model_row.downgrade();
    guard_mode.connect_changed(move |combo| {
        if let Some(row) = model_row.upgrade() {
            row.set_visible(combo.active_id().as_deref() == Some("on"));
        }
    });
    security_page.append(&guard_model_row);

    let run_shell_enabled_cb = gtk4::CheckButton::with_label(&t.text("ui-project-run-shell-enabled"));
    run_shell_enabled_cb.set_active(if global_init.run_shell_enabled || cfg_init.run_shell_enabled { true } else { false });
    security_page.append(&run_shell_enabled_cb);

    let run_shell_mode = crate::ui::combo_box_text();
    run_shell_mode.append(Some("allowlist"), &t.text("ui-project-run-shell-mode-allowlist"));
    run_shell_mode.set_active_id(Some("allowlist"));
    run_shell_mode.set_sensitive(false); // only allowlist supported by core
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-mode"), &run_shell_mode));

    let run_shell_runner = crate::ui::combo_box_text();
    for (id, label) in [
        ("local", "local"), ("oci", "oci"), ("bwrap", "Bubblewrap (bwrap)"),
        ("firejail", "Firejail"), ("runsc", "gVisor (runsc)"),
    ] { run_shell_runner.append(Some(id), label); }
    let run_shell_runner_init = if !global_init.run_shell_runner.trim().is_empty() { global_init.run_shell_runner.clone() } else { cfg_init.run_shell_runner.clone() };
    run_shell_runner.set_active_id(Some(match run_shell_runner_init.as_str() { "oci" | "bwrap" | "firejail" | "runsc" => run_shell_runner_init.as_str(), _ => "local" }));
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-runner"), &run_shell_runner));

    let sandbox_profile = crate::ui::combo_box_text();
    for (id, label) in [("off","off"),("ci","ci"),("always","always")] { sandbox_profile.append(Some(id), label); }
    let sandbox_profile_init = if !global_init.run_shell_sandbox_profile.trim().is_empty() { global_init.run_shell_sandbox_profile.clone() } else { cfg_init.run_shell_sandbox_profile.clone() };
    sandbox_profile.set_active_id(Some(match sandbox_profile_init.as_str() { "ci"=>"ci","always"=>"always",_=>"off" }));
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-sandbox-profile"), &sandbox_profile));

    let sandbox_runner = crate::ui::combo_box_text();
    for (id, label) in [
        ("bwrap", "Bubblewrap (bwrap)"), ("oci", "oci"),
        ("firejail", "Firejail"), ("runsc", "gVisor (runsc)"),
    ] { sandbox_runner.append(Some(id), label); }
    let sandbox_runner_init = if !global_init.run_shell_sandbox_runner.trim().is_empty() { global_init.run_shell_sandbox_runner.clone() } else { cfg_init.run_shell_sandbox_runner.clone() };
    sandbox_runner.set_active_id(Some(match sandbox_runner_init.as_str() { "oci" | "firejail" | "runsc" => sandbox_runner_init.as_str(), _ => "bwrap" }));
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-sandbox-runner"), &sandbox_runner));

    let timeout_entry = gtk4::Entry::builder().text(if if global_init.run_shell_timeout_max > 0 { global_init.run_shell_timeout_max } else { cfg_init.run_shell_timeout_max }==0 { "".into() } else { if global_init.run_shell_timeout_max > 0 { global_init.run_shell_timeout_max } else { cfg_init.run_shell_timeout_max }.to_string() }).placeholder_text("300").build();
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-timeout"), &timeout_entry));

    let allowlist_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(6).bottom_margin(6).left_margin(6).right_margin(6).build();
    let allowlist_init = if !global_init.run_shell_allowlist.trim().is_empty() { global_init.run_shell_allowlist.clone() } else { cfg_init.run_shell_allowlist.clone() };
    allowlist_view.buffer().set_text(&allowlist_init);
    let allowlist_label = t.text("ui-project-run-shell-allowlist");
    allowlist_view.update_property(&[gtk4::accessible::Property::Label(&allowlist_label)]);
    let allowlist_scroll = gtk4::ScrolledWindow::builder()
        .min_content_height(70).has_frame(true).child(&allowlist_view).build();
    security_page.append(&ui::settings_row(&allowlist_label, &allowlist_scroll));

    let denylist_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(6).bottom_margin(6).left_margin(6).right_margin(6).build();
    let denylist_init = if !global_init.run_shell_denylist.trim().is_empty() { global_init.run_shell_denylist.clone() } else { cfg_init.run_shell_denylist.clone() };
    denylist_view.buffer().set_text(&denylist_init);
    let denylist_label = t.text("ui-project-run-shell-denylist");
    denylist_view.update_property(&[gtk4::accessible::Property::Label(&denylist_label)]);
    let denylist_scroll = gtk4::ScrolledWindow::builder()
        .min_content_height(50).has_frame(true).child(&denylist_view).build();
    security_page.append(&ui::settings_row(&denylist_label, &denylist_scroll));

    let env_allow_entry = gtk4::Entry::builder().text(&(if !global_init.run_shell_env_allowlist.trim().is_empty() { global_init.run_shell_env_allowlist.clone() } else { cfg_init.run_shell_env_allowlist.clone() })).placeholder_text("PATH,HOME,LANG").build();
    security_page.append(&ui::settings_row(&t.text("ui-project-run-shell-env-allowlist"), &env_allow_entry));

    // git_write
    let git_title = gtk4::Label::builder().label(&t.text("ui-project-git-write-title")).halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    security_page.append(&git_title);
    let git_write_enabled_cb = gtk4::CheckButton::with_label(&t.text("ui-project-git-write-enabled"));
    git_write_enabled_cb.set_active(if global_init.git_write_enabled || cfg_init.git_write_enabled { true } else { false });
    let git_write_confirm_cb = gtk4::CheckButton::with_label(&t.text("ui-project-git-write-confirm"));
    git_write_confirm_cb.set_active(global_init.git_write_require_confirm || cfg_init.git_write_require_confirm);
    let git_write_clean_cb = gtk4::CheckButton::with_label(&t.text("ui-project-git-write-clean"));
    git_write_clean_cb.set_active(if global_init.git_write_require_clean_checkout || cfg_init.git_write_require_clean_checkout { true } else { false });
    security_page.append(&git_write_enabled_cb);
    security_page.append(&git_write_confirm_cb);
    security_page.append(&git_write_clean_cb);
    let protected_entry = gtk4::Entry::builder().text(&(if !global_init.git_write_protected_branches.trim().is_empty() { global_init.git_write_protected_branches.clone() } else { cfg_init.git_write_protected_branches.clone() })).placeholder_text("main,master").build();
    security_page.append(&ui::settings_row(&t.text("ui-project-git-write-protected"), &protected_entry));

    // OCI/bwrap
    let oci_title = gtk4::Label::builder().label(&t.text("ui-project-oci-title")).halign(gtk4::Align::Start).css_classes(["heading"]).margin_top(8).build();
    security_page.append(&oci_title);
    let oci_exec = gtk4::Entry::builder().text(&(if !global_init.oci_executable.trim().is_empty() { global_init.oci_executable.clone() } else { cfg_init.oci_executable.clone() })).placeholder_text("docker").build();
    let oci_image = gtk4::Entry::builder().text(&(if !global_init.oci_image.trim().is_empty() { global_init.oci_image.clone() } else { cfg_init.oci_image.clone() })).placeholder_text("python:3.12-slim").build();
    let oci_network = gtk4::Entry::builder().text(&(if !global_init.oci_network.trim().is_empty() { global_init.oci_network.clone() } else { cfg_init.oci_network.clone() })).placeholder_text("none").build();
    let oci_ro = gtk4::CheckButton::with_label(&t.text("ui-project-oci-read-only-root"));
    oci_ro.set_active(if global_init.oci_read_only_root || cfg_init.oci_read_only_root { true } else { false });
    security_page.append(&ui::settings_row(&t.text("ui-project-oci-executable"), &oci_exec));
    security_page.append(&ui::settings_row(&t.text("ui-project-oci-image"), &oci_image));
    security_page.append(&ui::settings_row(&t.text("ui-project-oci-network"), &oci_network));
    security_page.append(&oci_ro);

    let bwrap_exec = gtk4::Entry::builder().text(&(if !global_init.bwrap_executable.trim().is_empty() { global_init.bwrap_executable.clone() } else { cfg_init.bwrap_executable.clone() })).placeholder_text("bwrap").build();
    let bwrap_network = gtk4::Entry::builder().text(&(if !global_init.bwrap_network.trim().is_empty() { global_init.bwrap_network.clone() } else { cfg_init.bwrap_network.clone() })).placeholder_text("none").build();
    let bwrap_ro = gtk4::CheckButton::with_label(&t.text("ui-project-bwrap-read-only-root"));
    bwrap_ro.set_active(if global_init.bwrap_read_only_root || cfg_init.bwrap_read_only_root { true } else { false });
    security_page.append(&ui::settings_row(&t.text("ui-project-bwrap-executable"), &bwrap_exec));
    security_page.append(&ui::settings_row(&t.text("ui-project-bwrap-network"), &bwrap_network));
    security_page.append(&bwrap_ro);
    let firejail_exec = gtk4::Entry::builder().text(&global_init.firejail_executable)
        .placeholder_text("firejail").build();
    let firejail_profile = gtk4::Entry::builder().text(&global_init.firejail_profile).build();
    security_page.append(&ui::settings_row(&t.text("ui-project-firejail-executable"), &firejail_exec));
    security_page.append(&ui::settings_row(&t.text("ui-project-firejail-profile"), &firejail_profile));


    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    let status_msg = gtk4::Label::builder().label("").halign(gtk4::Align::Start).hexpand(true).css_classes(["dim-label"]).build();
    actions.append(&save);
    actions.append(&status_msg);


    let project_path_c = project_path.clone();
    let cfg_c = cfg.clone();
    let save_status = status_msg.clone();
    save.connect_clicked(move |_| {
        let (start, end) = notes.buffer().bounds();
        let notes_text = notes.buffer().text(&start, &end, false).to_string();
        let mut next = crate::services::project_settings::load_project_settings(&project_path_c);
        next.name = name_entry.text().trim().to_string();
        if next.name.is_empty() { next.name = crate::services::project_settings::default_for(&project_path_c).name; }
        next.path = project_path_c.clone();
        next.notes = notes_text;
        next.dry_run_default = dry_run.is_active();
        next.no_branch_default = no_branch.is_active();
        next.core_config_path = core_cfg.text().trim().to_string();
        // Program/machine settings are stored globally (not per project).
        let mut global_next = crate::services::settings::load_global_settings();
        global_next.routing_state_db = match routing_db.active_id().as_deref() {
            Some("auto") => "auto".into(),
            Some("off") => "off".into(),
            Some("custom") => routing_db_path.text().trim().to_string(),
            _ => String::new(),
        };
        // Project-specific value wins at run-config generation; keep global as fallback.
        next.lan_allowlist = lan_allowlist_entry.text().trim().to_string();
        global_next.lan_allowlist = next.lan_allowlist.clone();
        global_next.tool_loop_default = tool_loop_cb.is_active();
        global_next.hot_reload = hot_reload_cb.is_active();
        global_next.rate_limits_enabled = rate_limits_cb.is_active();
        global_next.auto_sync_models = auto_sync.active_id().unwrap_or_else(|| "off".into()).to_string();
        global_next.max_quota_attempts_per_account = Some(quota_attempts.value() as u32).filter(|v| *v >= 1);
        global_next.prompt_guard_enabled = match guard_mode.active_id().as_deref() {
            Some("on") => Some(true),
            Some("off") => Some(false),
            _ => None,
        };
        global_next.prompt_guard_model_path = guard_model.text().trim().to_owned();
        global_next.prompt_guard_filter_web = guard_web_mode.active_id().as_deref() == Some("filter");
        if global_next.prompt_guard_enabled == Some(true) && global_next.prompt_guard_model_path.is_empty() {
            save_status.set_label(&crate::i18n::t(lang, "ui-project-prompt-guard-missing-model"));
            guard_model.grab_focus();
            return;
        }
        global_next.run_shell_enabled = run_shell_enabled_cb.is_active();
        global_next.run_shell_mode = run_shell_mode.active_id().unwrap_or_else(|| "allowlist".into()).to_string();
        global_next.run_shell_runner = run_shell_runner.active_id().unwrap_or_else(|| "local".into()).to_string();
        global_next.run_shell_sandbox_profile = sandbox_profile.active_id().unwrap_or_else(|| "off".into()).to_string();
        global_next.run_shell_sandbox_runner = sandbox_runner.active_id().unwrap_or_else(|| "bwrap".into()).to_string();
        global_next.run_shell_timeout_max = timeout_entry.text().trim().parse::<u32>().unwrap_or(0);
        let (as_, ae) = allowlist_view.buffer().bounds();
        global_next.run_shell_allowlist = allowlist_view.buffer().text(&as_, &ae, false).to_string();
        let (ds_, de) = denylist_view.buffer().bounds();
        global_next.run_shell_denylist = denylist_view.buffer().text(&ds_, &de, false).to_string();
        global_next.run_shell_env_allowlist = env_allow_entry.text().trim().to_string();
        global_next.git_write_enabled = git_write_enabled_cb.is_active();
        global_next.git_write_require_confirm = git_write_confirm_cb.is_active();
        global_next.git_write_require_clean_checkout = git_write_clean_cb.is_active();
        global_next.git_write_protected_branches = protected_entry.text().trim().to_string();
        global_next.oci_executable = oci_exec.text().trim().to_string();
        global_next.oci_image = oci_image.text().trim().to_string();
        global_next.oci_network = oci_network.text().trim().to_string();
        global_next.oci_read_only_root = oci_ro.is_active();
        global_next.bwrap_executable = bwrap_exec.text().trim().to_string();
        global_next.firejail_executable = firejail_exec.text().trim().to_string();
        global_next.firejail_profile = firejail_profile.text().trim().to_string();
        global_next.bwrap_network = bwrap_network.text().trim().to_string();
        global_next.bwrap_read_only_root = bwrap_ro.is_active();
        let global_save = crate::services::settings::default_settings_file()
            .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotFound, "no config dir"))
            .and_then(|path| crate::services::settings::save_settings(&path, &global_next));
        if let Err(error) = global_save {
            save_status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &error.to_string())]));
            return;
        }
        // Clear moved fields from project file (kept only for backward-compat loading).
        // core_config_path is project-specific (points to the project's runtime config).
        next.routing_state_db.clear();
        next.tool_loop_default = false;
        next.hot_reload = false;
        next.rate_limits_enabled = false;
        next.auto_sync_models.clear();
        next.max_quota_attempts_per_account = None;
        next.prompt_guard_enabled = None;
        next.prompt_guard_model_path.clear();
        next.prompt_guard_filter_web = false;
        next.run_shell_enabled = false;
        next.run_shell_mode.clear();
        next.run_shell_runner.clear();
        next.run_shell_sandbox_profile.clear();
        next.run_shell_sandbox_runner.clear();
        next.run_shell_timeout_max = 0;
        next.run_shell_allowlist.clear();
        next.run_shell_denylist.clear();
        next.run_shell_env_allowlist.clear();
        next.git_write_enabled = false;
        next.git_write_require_confirm = true;
        next.git_write_require_clean_checkout = false;
        next.git_write_protected_branches.clear();
        next.oci_executable.clear();
        next.oci_image.clear();
        next.oci_network.clear();
        next.oci_read_only_root = false;
        next.bwrap_executable.clear();
        next.bwrap_network.clear();
        next.bwrap_read_only_root = false;
        collect_provider_modes(&mut next);
        if let Err(error) = ui::project_providers::sync_backup_graph(&mut next) {
            save_status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &error)]));
            return;
        }
        if let Some(profile) = profiles.get(gi_profile.selected() as usize) {
            next.structure.profile = (*profile).to_owned();
        }
        next.provider_addresses.clear();
        for (id, entries) in rows.borrow().iter() {
            let [resource_name, account_id, workspace_id, region] =
                entries.each_ref().map(|entry| entry.text().trim().to_owned());
            next.provider_addresses.insert(id.clone(), project_settings::ProviderAddress {
                resource_name, account_id, workspace_id, region,
            });
        }
        match crate::services::project_settings::save_project_settings(&next) {
            Ok(()) => {
                *cfg_c.borrow_mut() = next.clone();
                save_status.set_label(&crate::i18n::t(lang, "ui-project-settings-saved"));
                status.set_label(&crate::i18n::tf(lang, "ui-project-settings-saved-status", &[("path", &next.path)]));
            }
            Err(e) => save_status.set_label(&crate::i18n::tf(lang, "ui-project-settings-save-error", &[("error", &e.to_string())])),
        }
    });

    status_msg.set_accessible_role(gtk4::AccessibleRole::Status);
    let tabs = gtk4::Stack::builder().vexpand(true).hhomogeneous(false).build();
    let general_scroll = gtk4::ScrolledWindow::builder().hscrollbar_policy(gtk4::PolicyType::External).child(&page).build();
    let roles_scroll = gtk4::ScrolledWindow::builder().hscrollbar_policy(gtk4::PolicyType::External).child(&role_page).build();
    let security_scroll = gtk4::ScrolledWindow::builder().hscrollbar_policy(gtk4::PolicyType::External).child(&security_page).build();
    tabs.add_titled(&general_scroll, Some("general"), &t.text("ui-project-settings-general-tab"));
    tabs.add_titled(&roles_scroll, Some("roles"), &t.text("ui-project-settings-roles-tab"));
    tabs.add_titled(&security_scroll, Some("security"), &t.text("ui-project-settings-security-tab"));
    let switcher = gtk4::StackSwitcher::builder().stack(&tabs).halign(gtk4::Align::Center).build();
    holder.append(&switcher);
    holder.append(&tabs);
    actions.set_margin_start(20);
    actions.set_margin_end(20);
    actions.set_margin_bottom(12);
    holder.append(&actions);
}

