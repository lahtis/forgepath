use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;

use crate::i18n::Lang;
use crate::ui;
use crate::ui::SharedState;

pub(super) fn build_router_drafts_page(on_back: impl Fn() + 'static, state: SharedState) -> (gtk4::Box, std::rc::Rc<dyn Fn()>) {
    use crate::services::router_drafts::{self, RouterForm};
    let lang = state.borrow().lang;
    let t = crate::i18n::I18n::new(lang);

    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    root.set_margin_top(12);
    root.set_margin_bottom(12);
    root.set_margin_start(12);
    root.set_margin_end(12);

    let top = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let title = gtk4::Label::builder().label(&t.text("ui-router-drafts-title")).halign(gtk4::Align::Start).hexpand(true).css_classes(["title-2"]).build();
    let back = gtk4::Button::with_label(&t.text("common-close"));
    back.connect_clicked(move |_| on_back());
    top.append(&title);
    top.append(&back);
    root.append(&top);

    let hint = gtk4::Label::builder()
        .label(&t.text("ui-router-drafts-hint"))
        .halign(gtk4::Align::Start).wrap(true).css_classes(["dim-label"]).build();
    root.append(&hint);

    let paned = gtk4::Paned::new(gtk4::Orientation::Horizontal);
    paned.set_vexpand(true);
    paned.set_hexpand(true);
    paned.set_position(280);

    // Left: list
    let left = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let catalog_source = gtk4::CheckButton::with_label(&t.text("ui-router-source-catalog"));
    let own_source = gtk4::CheckButton::with_label(&t.text("ui-router-source-own"));
    own_source.set_group(Some(&catalog_source));
    catalog_source.set_active(true);
    left.append(&catalog_source);
    left.append(&own_source);
    let source_path = gtk4::Label::builder().xalign(0.0).wrap(true)
        .max_width_chars(28).selectable(true).css_classes(["dim-label"]).build();
    left.append(&source_path);
    let actions_top = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let new_btn = gtk4::Button::with_label(&t.text("ui-router-new"));
    let template_btn = gtk4::Button::with_label(&t.text("ui-router-use-as-template"));
    let refresh = gtk4::Button::with_label(&t.text("ui-router-load-options"));
    let import_provider = gtk4::Button::with_label(&t.text("ui-router-import-provider-toml"));
    let search_entry = gtk4::SearchEntry::builder().placeholder_text(&crate::i18n::t(state.borrow().lang, "ui-search-placeholder")).build();
    actions_top.append(&new_btn);
    actions_top.append(&template_btn);
    actions_top.append(&refresh);
    actions_top.append(&import_provider);
    actions_top.append(&search_entry);
    left.append(&actions_top);
    let list = gtk4::ListBox::new();
    list.add_css_class("boxed-list");
    let list_scroll = gtk4::ScrolledWindow::builder().vexpand(true).child(&list).build();
    left.append(&list_scroll);
    let list_message = gtk4::Label::builder().xalign(0.0).wrap(true).build();
    list_message.set_accessible_role(gtk4::AccessibleRole::Status);
    left.append(&list_message);
    paned.set_start_child(Some(&left));

    // Right: form
    let form_box = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    form_box.set_margin_top(4);
    form_box.set_margin_bottom(8);
    form_box.set_margin_start(12);
    form_box.set_margin_end(12);
    let editing_path = gtk4::Label::builder()
        .label(&t.text("ui-router-new-draft")).xalign(0.0).wrap(true).selectable(true).build();
    form_box.append(&editing_path);
    let form_scroll = gtk4::ScrolledWindow::builder().vexpand(true).hexpand(true).child(&form_box).build();
    paned.set_end_child(Some(&form_scroll));
    root.append(&paned);

    let selected_path = std::rc::Rc::new(std::cell::RefCell::new(None::<std::path::PathBuf>));
    let saved_snapshot = std::rc::Rc::new(std::cell::RefCell::new(None));
    let original_value = std::rc::Rc::new(std::cell::RefCell::new(toml::Value::Table(Default::default())));

    let id_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-id")).build();
    let name_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-name")).build();
    let openai_base_url_entry = gtk4::Entry::new();
    let native_base_url_entry = gtk4::Entry::new();
    fn set_auth_method(combo: &gtk4::ComboBoxText, value: &str, lang: Lang) {
        combo.remove_all();
        for (id, key) in [
            ("", "ui-router-status-unspecified"),
            ("bearer", "ui-router-auth-bearer"),
            ("x-api-key", "ui-router-auth-x-api-key"),
            ("api_key", "ui-router-auth-api-key"),
            ("none", "ui-router-auth-none"),
        ] {
            combo.append(Some(id), &crate::i18n::t(lang, key));
        }
        if value == "custom" {
            combo.append(Some(value), &crate::i18n::t(lang, "ui-router-auth-custom"));
        }
        combo.set_active_id(Some(value));
    }
    let auth_method = crate::ui::combo_box_text();
    set_auth_method(&auth_method, "", lang);
    let auth_notes_entry = gtk4::Entry::new();
    let country_entry = ui::geography::GeographyPicker::new(lang, true);
    let region_entry = ui::geography::GeographyPicker::new(lang, false);
    let base_url_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-base-url")).build();
    let api_key_env_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-api-key-env")).build();
    let api_key_optional_check = gtk4::CheckButton::with_label(&t.text("ui-router-api-key-optional"));
    let timeout_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-timeout")).build();
    fn set_default_tier(combo: &gtk4::ComboBoxText, value: &str, lang: Lang, defaults: &crate::services::catalog_defaults::CatalogDefaults) {
        combo.remove_all();
        combo.append(Some(""), &crate::i18n::t(lang, "ui-router-default-tier-none"));
        for tier in &defaults.default_tiers {
            combo.append(Some(&tier.id), tier.label(lang));
        }
        if !value.is_empty() && !combo.set_active_id(Some(value)) {
            combo.append(Some(value), value);
            combo.set_active_id(Some(value));
        } else if value.is_empty() {
            combo.set_active_id(Some(""));
        }
    }
    let tier_entry = crate::ui::combo_box_text();
    let catalog_defaults = std::rc::Rc::new(std::cell::RefCell::new(crate::services::catalog_defaults::load_defaults()));
    set_default_tier(&tier_entry, "", lang, &catalog_defaults.borrow());
    for (entry, key) in [
        (id_entry.upcast_ref::<gtk4::Widget>(), "ui-router-id-hint"),
        (tier_entry.upcast_ref::<gtk4::Widget>(), "ui-router-default-tier-hint"),
    ] {
        let hint = t.text(key);
        entry.set_tooltip_text(Some(&hint));
        entry.update_property(&[gtk4::accessible::Property::Description(&hint)]);
    }
    let num_ctx_adj = gtk4::Adjustment::new(0.0, 0.0, 131072.0, 512.0, 2048.0, 0.0);
    let num_ctx_entry = crate::ui::spin_button(Some(&num_ctx_adj), 512.0, 0);
    num_ctx_entry.set_numeric(true);
    num_ctx_entry.set_hexpand(true);
    num_ctx_entry.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-num-ctx"))]);
    num_ctx_entry.set_tooltip_text(Some(&t.text("ui-router-placeholder-provider-num-ctx")));
    let model_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-model")).build();
    let models_addr_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-provider-models-addr")).build();
    let models_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    models_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-models"))]);
    let models_frame = gtk4::Frame::new(Some(t.text("ui-router-field-models").as_str()));
    models_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&models_view).build()));
    fn set_research_status(combo: &gtk4::ComboBoxText, value: &str, lang: Lang) {
        combo.remove_all();
        for (id, key) in [
            ("draft", "ui-router-status-draft"),
            ("checked", "ui-router-status-checked"),
            ("documentation_only", "ui-router-status-documentation"),
            ("verified_with_account_limits", "ui-router-status-account-limits"),
        ] {
            combo.append(Some(id), &crate::i18n::t(lang, key));
        }
        // Preserve unspecified or custom values when opening existing templates.
        if !combo.set_active_id(Some(value)) {
            let label = if value.is_empty() {
                crate::i18n::t(lang, "ui-router-status-unspecified")
            } else {
                value.to_owned()
            };
            combo.append(Some(value), &label);
            combo.set_active_id(Some(value));
        }
    }
    let status_entry = crate::ui::combo_box_text();
    set_research_status(&status_entry, "draft", lang);
    let checked_entry = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-placeholder-research-checked-on")).build();
    let checked_hint = t.text("ui-router-checked-on-hint");
    checked_entry.set_tooltip_text(Some(&checked_hint));
    checked_entry.update_property(&[gtk4::accessible::Property::Description(&checked_hint)]);
    {
        let checked_entry = checked_entry.clone();
        status_entry.connect_changed(move |combo| {
            if matches!(combo.active_id().as_deref(), Some("checked" | "verified_with_account_limits")) {
                if let Ok(today) = gtk4::glib::DateTime::now_local().and_then(|date| date.format("%Y-%m-%d")) {
                    checked_entry.set_text(&today);
                }
            }
        });
    }
    // File/TOML loading below restores checked_on after setting the status,
    // preserving the stored date instead of treating a load as a new verification.

    let notes_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    notes_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-notes"))]);
    let notes_frame = gtk4::Frame::new(Some(t.text("ui-router-field-notes").as_str()));
    notes_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&notes_view).build()));
    let sources_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::WordChar).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    sources_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-sources"))]);
    let sources_frame = gtk4::Frame::new(Some(t.text("ui-router-field-sources").as_str()));
    sources_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(70).child(&sources_view).build()));

    fn add_row(parent: &gtk4::Box, label: &str, widget: &impl IsA<gtk4::Widget>) -> gtk4::Box {
        let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
        row.append(&gtk4::Label::builder().label(label).width_chars(18).xalign(0.0).build());
        let w: gtk4::Widget = widget.clone().upcast();
        w.set_hexpand(true);
        w.update_property(&[gtk4::accessible::Property::Label(label)]);
        ui::disable_scroll_while_unfocused(&w);
        row.append(&w);
        parent.append(&row);
        row
    }

    fn section(parent: &gtk4::Box, title: &str, expanded: bool) -> gtk4::Box {
        let content = gtk4::Box::new(gtk4::Orientation::Vertical, 10);
        content.set_margin_top(12);
        content.set_margin_bottom(12);
        content.set_margin_start(12);
        content.set_margin_end(12);
        let expander = gtk4::Expander::builder()
            .label(title).expanded(expanded).child(&content).build();
        parent.append(&expander);
        content
    }

    let connection = section(&form_box, &t.text("ui-router-section-connection"), true);
    add_row(&connection, &t.text("ui-router-field-name"), &name_entry);
    add_row(&connection, &t.text("ui-router-provider-country"), &country_entry.widget);
    add_row(&connection, &t.text("ui-router-provider-region"), &region_entry.widget);
    let edit_defaults_btn = gtk4::Button::with_label(&t.text("ui-catalog-defaults-edit"));
    edit_defaults_btn.set_halign(gtk4::Align::Start);
    edit_defaults_btn.set_tooltip_text(Some(&t.text("ui-catalog-defaults-hint")));
    {
        let root = root.clone();
        let country = country_entry.clone();
        let region = region_entry.clone();
        let tier = tier_entry.clone();
        let defaults_state = catalog_defaults.clone();
        edit_defaults_btn.connect_clicked(move |_| {
            let Some(win) = root.root().and_downcast::<gtk4::Window>() else { return; };
            let country = country.clone();
            let region = region.clone();
            let tier = tier.clone();
            let defaults_state = defaults_state.clone();
            crate::ui::catalog_defaults_editor::present(&win, lang, move |new_defaults| {
                *defaults_state.borrow_mut() = new_defaults.clone();
                country.reload(lang, &new_defaults);
                region.reload(lang, &new_defaults);
                let current = tier.active_id().map(|s| s.to_string()).unwrap_or_default();
                set_default_tier(&tier, &current, lang, &new_defaults);
            });
        });
    }
    connection.append(&edit_defaults_btn);
    add_row(&connection, &t.text("ui-router-field-id"), &id_entry);
    add_row(&connection, &t.text("ui-router-field-base-url"), &base_url_entry);
    add_row(&connection, &t.text("ui-router-openai-base-url"), &openai_base_url_entry);
    add_row(&connection, &t.text("ui-router-native-base-url"), &native_base_url_entry);
    add_row(&connection, &t.text("ui-router-auth-method"), &auth_method);
    add_row(&connection, &t.text("ui-router-auth-notes"), &auth_notes_entry);
    let api_key_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    api_key_env_entry.set_hexpand(true);
    api_key_env_entry.update_property(&[
        gtk4::accessible::Property::Label(&t.text("ui-router-field-api-key-env")),
    ]);
    let suggest_key = gtk4::Button::with_label(&t.text("ui-router-suggest-api-key"));
    let suggestion_hint = t.text("ui-router-suggest-api-key-hint");
    suggest_key.set_tooltip_text(Some(&suggestion_hint));
    suggest_key.update_property(&[
        gtk4::accessible::Property::Description(&suggestion_hint),
    ]);
    suggest_key.set_sensitive(false);
    api_key_row.append(&api_key_env_entry);
    api_key_row.append(&suggest_key);
    add_row(&connection, &t.text("ui-router-field-api-key-env"), &api_key_row);
    add_row(&connection, "", &api_key_optional_check);
    for entry in [&id_entry, &name_entry] {
        let id = id_entry.clone();
        let name = name_entry.clone();
        let button = suggest_key.clone();
        entry.connect_changed(move |_| {
            button.set_sensitive(router_drafts::suggest_api_key_env(&id.text(), &name.text()).is_some());
        });
    }
    {
        let id = id_entry.clone();
        let name = name_entry.clone();
        let target = api_key_env_entry.clone();
        suggest_key.connect_clicked(move |_| {
            if let Some(suggestion) = router_drafts::suggest_api_key_env(&id.text(), &name.text()) {
                target.set_text(&suggestion);
                target.grab_focus();
                target.select_region(0, -1);
            }
        });
    }
    add_row(&connection, &t.text("ui-router-field-timeout"), &timeout_entry);
    let models = section(&form_box, &t.text("ui-router-section-models"), true);
    add_row(&models, &t.text("ui-router-field-model"), &model_entry);
    let fetch_models = gtk4::Button::with_label(&t.text("ui-router-fetch-models"));
    fetch_models.set_sensitive(false);
    let address_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    models_addr_entry.set_hexpand(true);
    models_addr_entry.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-field-models-addr"))]);
    address_row.append(&models_addr_entry);
    address_row.append(&fetch_models);
    add_row(&models, &t.text("ui-router-field-models-addr"), &address_row);
    let model_switching = gtk4::Switch::builder().halign(gtk4::Align::Start).build();
    let switching_hint = t.text("ui-router-model-switching-hint");
    model_switching.set_tooltip_text(Some(&switching_hint));
    model_switching.update_property(&[gtk4::accessible::Property::Description(&switching_hint)]);
    add_row(&models, &t.text("ui-router-model-switching"), &model_switching);
    let local_engine = gtk4::Switch::builder().halign(gtk4::Align::Start).build();
    let local_engine_hint = t.text("ui-router-local-engine-hint");
    local_engine.set_tooltip_text(Some(&local_engine_hint));
    local_engine.update_property(&[gtk4::accessible::Property::Description(&local_engine_hint)]);
    add_row(&models, &t.text("ui-router-local-engine"), &local_engine);
    models.append(&models_frame);
    let num_ctx_row = add_row(&models, &t.text("ui-router-field-num-ctx"), &num_ctx_entry);
    let update_num_ctx_visibility = {
        let row = num_ctx_row.clone();
        let local_engine = local_engine.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        move || {
            let applies = local_engine.is_active();
            row.set_visible(applies);
            if applies && num_ctx_entry.value() as i64 == 0 {
                num_ctx_entry.set_value(8192.0);
            }
        }
    };
    update_num_ctx_visibility();
    let update = update_num_ctx_visibility.clone();
    local_engine.connect_active_notify(move |_| update());
    let limits = section(&form_box, &t.text("ui-router-tiers-title"), false);
    add_row(&limits, &t.text("ui-router-field-tier"), &tier_entry);

    #[derive(Clone)]
    struct TierWidgets { row: gtk4::Box, id: gtk4::Entry, label: gtk4::Entry, rpm: gtk4::Entry, rpd: gtk4::Entry, tpm: gtk4::Entry, tpd: gtk4::Entry,
        account_regions: gtk4::Entry,
        service_regions: gtk4::Entry,
        data_regions: gtk4::Entry,
        concurrency: gtk4::Entry,
        neurons_per_day: gtk4::Entry,
        neurons_reset_utc: gtk4::Entry,
        model_concurrency: gtk4::TextView,
    }

    let tiers_frame = gtk4::Frame::new(Some(t.text("ui-router-tiers-title").as_str())); 
    let tiers_outer = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    tiers_outer.set_margin_top(6); tiers_outer.set_margin_bottom(6); tiers_outer.set_margin_start(6); tiers_outer.set_margin_end(6);
    let tiers_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let add_tier_btn = gtk4::Button::with_label(&t.text("ui-router-add-tier"));
    tiers_outer.append(&tiers_box);
    tiers_outer.append(&add_tier_btn);
    tiers_frame.set_child(Some(&tiers_outer));
    limits.append(&tiers_frame);

    let tier_rows: std::rc::Rc<std::cell::RefCell<Vec<TierWidgets>>> = std::rc::Rc::new(std::cell::RefCell::new(Vec::new()));
    let rebuild_tiers = {
        let tiers_box = tiers_box.clone();
        let tier_rows = tier_rows.clone();
        std::rc::Rc::new(move |tiers: Vec<crate::services::router_drafts::TierForm>| {
            let mut child = tiers_box.first_child();
            while let Some(c) = child { child = c.next_sibling(); tiers_box.remove(&c); }
            tier_rows.borrow_mut().clear();
            for t in tiers {
                let row = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
                row.set_margin_top(4); row.set_margin_bottom(4);
                let head = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
                let id = gtk4::Entry::builder().placeholder_text(&crate::i18n::t(lang, "ui-router-tier-id-placeholder")).text(&t.id).hexpand(true).build();
                let label = gtk4::Entry::builder().placeholder_text(&crate::i18n::t(lang, "ui-router-tier-label-placeholder")).text(&t.label).hexpand(true).build();
                let remove = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove"));
                head.append(&id); head.append(&label); head.append(&remove);
                let limits = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
                let rpm = gtk4::Entry::builder().placeholder_text("rpm").text(&t.rpm).hexpand(true).build();
                let rpd = gtk4::Entry::builder().placeholder_text("rpd").text(&t.rpd).hexpand(true).build();
                let tpm = gtk4::Entry::builder().placeholder_text("tpm").text(&t.tpm).hexpand(true).build();
                let tpd = gtk4::Entry::builder().placeholder_text("tpd").text(&t.tpd).hexpand(true).build();
                for (entry, name, key) in [
                    (&rpm, "RPM", "ui-router-rpm-hint"),
                    (&rpd, "RPD", "ui-router-rpd-hint"),
                    (&tpm, "TPM", "ui-router-tpm-hint"),
                    (&tpd, "TPD", "ui-router-tpd-hint"),
                ] {
                    let hint = crate::i18n::t(lang, key);
                    entry.set_tooltip_text(Some(&hint));
                    entry.update_property(&[
                        gtk4::accessible::Property::Label(name),
                        gtk4::accessible::Property::Description(&hint),
                    ]);
                }
                limits.append(&rpm); limits.append(&rpd); limits.append(&tpm); limits.append(&tpd);
                row.append(&head);
                row.append(&limits);
                let extra = section(&row, &crate::i18n::t(lang, "ui-router-extra-limits"), false);
                let account_regions = gtk4::Entry::builder().text(&t.account_regions).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-account-regions"), &account_regions);
                let service_regions = gtk4::Entry::builder().text(&t.service_regions).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-service-regions"), &service_regions);
                let data_regions = gtk4::Entry::builder().text(&t.data_regions).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-data-regions"), &data_regions);
                let concurrency = gtk4::Entry::builder().text(&t.concurrency).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-concurrency"), &concurrency);
                let neurons_per_day = gtk4::Entry::builder().text(&t.neurons_per_day).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-neurons-per-day"), &neurons_per_day);
                let neurons_reset_utc = gtk4::Entry::builder().text(&t.neurons_reset_utc).build();
                add_row(&extra, &crate::i18n::t(lang, "ui-router-neurons-reset-utc"), &neurons_reset_utc);
                let model_concurrency = gtk4::TextView::new();
                model_concurrency.buffer().set_text(&t.model_concurrency);
                let model_label = crate::i18n::t(lang, "ui-router-model-concurrency");
                model_concurrency.update_property(&[gtk4::accessible::Property::Label(&model_label)]);
                add_row(&extra, &model_label, &model_concurrency);
                tiers_box.append(&row);
                let tw = TierWidgets { row: row.clone(), id, label, rpm, rpd, tpm, tpd, account_regions, service_regions, data_regions, concurrency, neurons_per_day, neurons_reset_utc, model_concurrency };
                {
                    let tiers_box_c = tiers_box.clone();
                    let tier_rows_c = tier_rows.clone();
                    let row_c = row.clone();
                    remove.connect_clicked(move |_| {
                        tiers_box_c.remove(&row_c);
                        tier_rows_c.borrow_mut().retain(|x| x.row != row_c);
                    });
                }
                tier_rows.borrow_mut().push(tw);
            }
        })
    };

    let collect_tiers = {
        let tier_rows = tier_rows.clone();
        std::rc::Rc::new(move || {
            tier_rows.try_borrow().map(|rows| rows.iter().map(|tw| crate::services::router_drafts::TierForm {
                id: tw.id.text().to_string(),
                label: tw.label.text().to_string(),
                rpm: tw.rpm.text().to_string(),
                rpd: tw.rpd.text().to_string(),
                tpm: tw.tpm.text().to_string(),
                tpd: tw.tpd.text().to_string(),
                account_regions: tw.account_regions.text().to_string(),
                service_regions: tw.service_regions.text().to_string(),
                data_regions: tw.data_regions.text().to_string(),
                concurrency: tw.concurrency.text().to_string(),
                neurons_per_day: tw.neurons_per_day.text().to_string(),
                neurons_reset_utc: tw.neurons_reset_utc.text().to_string(),
                model_concurrency: {
                    let buffer = tw.model_concurrency.buffer();
                    buffer.text(&buffer.start_iter(), &buffer.end_iter(), false).to_string()
                },
            }).collect::<Vec<_>>()).unwrap_or_default()
        })
    };
    {
        let collect_tiers = collect_tiers.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        add_tier_btn.connect_clicked(move |_| {
            let mut tiers = collect_tiers();
            let n = tiers.len();
            tiers.push(crate::services::router_drafts::TierForm { id: format!("tier{n}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new(), ..Default::default() });
            rebuild_tiers(tiers);
        });
    }
    rebuild_tiers((0..=5).map(|i| crate::services::router_drafts::TierForm {
        id: format!("tier{i}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new(), ..Default::default()
    }).collect());
    let research = section(&form_box, &t.text("ui-router-section-research"), false);
    add_row(&research, &t.text("ui-router-field-status"), &status_entry);
    add_row(&research, &t.text("ui-router-field-checked-on"), &checked_entry);
    research.append(&notes_frame);
    research.append(&sources_frame);

    let raw_frame = gtk4::Frame::new(Some(t.text("ui-router-raw-toml-title").as_str())); 
    let raw_view = gtk4::TextView::builder().wrap_mode(gtk4::WrapMode::None).monospace(true).top_margin(8).bottom_margin(8).left_margin(8).right_margin(8).build();
    raw_view.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-raw-toml-title"))]);
    raw_frame.set_child(Some(&gtk4::ScrolledWindow::builder().min_content_height(220).vexpand(true).child(&raw_view).build()));
    let advanced = section(&form_box, &t.text("ui-router-section-advanced"), false);
    advanced.append(&gtk4::Label::builder()
        .label(&t.text("ui-router-advanced-hint")).wrap(true).xalign(0.0).build());
    advanced.append(&raw_frame);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let validate_btn = gtk4::Button::with_label(&t.text("ui-router-validate"));
    let save_btn = gtk4::Button::with_label(&t.text("common-save"));
    let copy_to_own = gtk4::Button::with_label(&t.text("ui-router-copy-to-own"));
    {
        let copy_to_own = copy_to_own.clone();
        own_source.connect_toggled(move |source| {
            copy_to_own.set_visible(!source.is_active());
        });
    }
    let form_to_raw_btn = gtk4::Button::with_label(&t.text("ui-router-form-to-toml"));
    let raw_to_form_btn = gtk4::Button::with_label(&t.text("ui-router-toml-to-form"));
    let graph_btn = gtk4::Button::with_label(&t.text("ui-router-graph"));
    let error_catalog = crate::ui::combo_box_text();
    error_catalog.set_widget_name("error-template-catalog");
    let refresh_error_catalog = {
        let state = state.clone();
        let catalog = error_catalog.clone();
        std::rc::Rc::new(move || {
            let state = state.borrow();
            let project = std::path::Path::new(state.active_project.as_deref().unwrap_or("."));
            ui::templates::refresh_error_templates(&catalog, true, project);
        })
    };
    refresh_error_catalog();
    let import_error = gtk4::Button::with_label(&t.text("ui-router-import-error-toml"));
    let export_provider = gtk4::Button::with_label(&t.text("ui-router-export-provider-toml"));
    let prepare_provider = gtk4::Button::with_label(&t.text("ui-router-prepare-test-config"));
    let export_runtime = gtk4::Button::with_label(&t.text("ui-router-export-runtime-config"));
    save_btn.add_css_class("suggested-action");
    actions.append(&validate_btn);
    actions.append(&save_btn);
    actions.append(&copy_to_own);
    let raw_actions = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    raw_actions.append(&form_to_raw_btn);
    raw_actions.append(&raw_to_form_btn);
    raw_actions.append(&graph_btn);
    advanced.append(&raw_actions);
    root.append(&actions);
    let sharing = section(&form_box, &t.text("ui-router-section-export"), false);
    sharing.append(&ui::provider_package::button(lang, move |parent, value, source| {
        super::error_blueprint::open_package_blueprint(parent, value, source, lang);
    }));
    sharing.append(&export_provider);
    sharing.append(&export_runtime);
    sharing.append(&prepare_provider);
    let error_actions = section(&form_box, &t.text("ui-router-section-errors"), false);
    error_actions.append(&error_catalog);
    error_catalog.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-router-section-errors"))]);

    let status_label = gtk4::Label::builder().label("").halign(gtk4::Align::Start).wrap(true).selectable(true).build();
    status_label.set_accessible_role(gtk4::AccessibleRole::Status);
    root.append(&status_label);
    {
        let selected = error_catalog.clone();
        let provider_file = selected_path.clone();
        let state = state.clone();
        let feedback = gtk4::Label::builder().wrap(true).selectable(true).xalign(0.0).build();
        feedback.set_accessible_role(gtk4::AccessibleRole::Status);
        let egui = ui::templates::egui_button(lang, &feedback, move || {
            let reference = selected.active_id()?;
            let project = state.borrow().active_project.clone().unwrap_or_else(|| ".".into());
            let provider_file = provider_file.borrow();
            let base = provider_file.as_deref().and_then(std::path::Path::parent)
                .unwrap_or_else(|| std::path::Path::new(&project));
            crate::services::templates::local_error_template_path(&reference, base)
                .and_then(|path| std::path::absolute(path).ok())
        });
        let update = {
            let egui = egui.downgrade();
            move |catalog: &gtk4::ComboBoxText| {
                if let Some(egui) = egui.upgrade() {
                    let is_file = catalog.active_id().is_some_and(|reference| {
                        crate::services::templates::local_error_template_path(&reference, std::path::Path::new(".")).is_some()
                    });
                    egui.set_sensitive(is_file);
                }
            }
        };
        update(&error_catalog);
        error_catalog.connect_changed(update);
        error_actions.append(&egui);
        error_actions.append(&import_error);
        error_actions.append(&feedback);
    }
    let models_revision = std::rc::Rc::new(std::cell::Cell::new(0_u64));
    let fetching_models = std::rc::Rc::new(std::cell::Cell::new(false));
    {
        let revision = models_revision.clone();
        let fetching = fetching_models.clone();
        let button = fetch_models.downgrade();
        models_addr_entry.connect_changed(move |entry| {
            revision.set(revision.get().wrapping_add(1));
            if let Some(button) = button.upgrade() {
                button.set_sensitive(!fetching.get() && !entry.text().trim().is_empty());
            }
        });
    }
    {
        let api_key_env = api_key_env_entry.clone();
        let method = auth_method.clone();
        let api_urls = [base_url_entry.clone(), openai_base_url_entry.clone(), native_base_url_entry.clone()];
        let provider_id = id_entry.clone();
        let project_state = state.clone();
        let address = models_addr_entry.clone();
        let models_buffer = models_view.buffer();
        let status = status_label.clone();
        let models_revision = models_revision.clone();
        fetch_models.connect_clicked(move |button| {
            use crate::services::project_settings::{self, AddressError};
            let project = project_state.borrow().active_project.as_deref().map(project_settings::load_project_settings);
            let id = provider_id.text();
            let values = project.as_ref().and_then(|cfg| cfg.provider_addresses.get(id.trim()));
            let url = match project_settings::resolve_provider_url(address.text().trim(), values) {
                Ok(url) => url,
                Err(error) => {
                    let (key, field) = match error {
                        AddressError::Missing(field) => ("ui-project-address-missing", crate::i18n::t(lang, field)),
                        AddressError::Invalid(field) => ("ui-project-address-invalid", crate::i18n::t(lang, field)),
                        AddressError::Unknown(field) => ("ui-project-address-unknown", field),
                    };
                    status.set_label(&crate::i18n::tf(lang, key, &[("field", &field), ("provider", id.as_str())]));
                    return;
                }
            };
            let key_env = api_key_env.text().trim().to_owned();
            let method = method.active_id().unwrap_or_default();
            let api_urls: Vec<_> = api_urls.iter()
                .filter_map(|entry| project_settings::resolve_provider_url(entry.text().trim(), values).ok())
                .collect();
            let revision = models_revision.clone();
            let requested_revision = revision.get();
            let fetching = fetching_models.clone();
            let address = address.clone();
            let button = button.clone();
            let buffer = models_buffer.clone();
            let status = status.clone();
            fetching.set(true);
            button.set_sensitive(false);
            status.set_label(&crate::i18n::t(lang, "ui-router-fetch-models-running"));
            gtk4::glib::MainContext::default().spawn_local(async move {
                use crate::services::provider_catalog::{self, merge_models};
                let result = provider_catalog::fetch_configured_models(
                    &url, &api_urls.iter().map(String::as_str).collect::<Vec<_>>(), &key_env, &method,
                ).await;
                fetching.set(false);
                button.set_sensitive(!address.text().trim().is_empty());
                if revision.get() != requested_revision {
                    let running = crate::i18n::t(lang, "ui-router-fetch-models-running");
                    if status.label().as_str() == running { status.set_label(""); }
                    return;
                }
                match result {
                    Ok(ids) => {
                        let current = buffer.text(&buffer.start_iter(), &buffer.end_iter(), false);
                        let combined = merge_models(current.lines().map(str::trim).map(str::to_owned), ids);
                        buffer.set_text(&combined.join("\n"));
                        status.set_label(&crate::i18n::t(lang, "ui-router-fetch-models-done"));
                    }
                    Err(error) => status.set_label(&crate::i18n::tf(lang, "ui-router-fetch-models-error", &[("error", &error)])),
                }
            });
        });
    }


    let all_drafts = std::rc::Rc::new(std::cell::RefCell::new(Vec::<crate::services::router_drafts::RouterDraftSummary>::new()));
    let render_list = {
        let list = list.clone();
        let all_drafts = all_drafts.clone();
        let search_entry = search_entry.clone();
        let list_message = list_message.clone();
        std::rc::Rc::new(move || {
            let mut child = list.first_child();
            while let Some(c) = child {
                child = c.next_sibling();
                list.remove(&c);
            }
            let q = search_entry.text().to_lowercase();
            for d in all_drafts.borrow().iter() {
                if !q.is_empty() && !d.name.to_lowercase().contains(&q) {
                    continue;
                }
                let row = gtk4::ListBoxRow::new();
                let label = gtk4::Label::builder().label(&d.name).halign(gtk4::Align::Start).margin_top(6).margin_bottom(6).margin_start(8).margin_end(8).build();
                row.set_child(Some(&label));
                row.set_widget_name(&d.path.to_string_lossy());
                list.append(&row);
            }
            let message = if list.first_child().is_none() {
                crate::i18n::t(lang, "ui-router-source-empty")
            } else { String::new() };
            list_message.set_label(&message);
        })
    };
    let active_directory = std::rc::Rc::new(std::cell::RefCell::new(None));
    let load_list = {
        let active_directory = active_directory.clone();
        let state = state.clone();
        let all_drafts = all_drafts.clone();
        let render_list = render_list.clone();
        let own_source = own_source.clone();
        let source_path = source_path.clone();
        let list_message = list_message.clone();
        let refresh_error_catalog = refresh_error_catalog.clone();
        std::rc::Rc::new(move || {
            refresh_error_catalog();
            let directory = if own_source.is_active() {
                router_drafts::ui_drafts_dir()
            } else {
                let repo = state.borrow().active_project.clone().unwrap_or_else(|| ".".to_string());
                let settings_path = crate::services::settings::default_settings_file();
                let configured = settings_path.as_ref().and_then(|path| {
                    crate::services::settings::load_settings(path).provider_catalog_dir
                        .map(|dir| crate::services::settings::resolve_catalog_dir(path, &dir))
                });
                Some(configured.unwrap_or_else(|| router_drafts::catalog_directory(std::path::Path::new(&repo))))
            };
            source_path.set_label(&directory.as_ref().map(|dir| dir.display().to_string())
                .unwrap_or_else(|| crate::i18n::t(lang, "ui-router-source-unavailable")));
            let result = directory.as_deref().map(router_drafts::list_directory);
            *active_directory.borrow_mut() = directory;
            let (drafts, error) = match result {
                Some(Ok(drafts)) => (drafts, None),
                Some(Err(error)) => (Vec::new(), Some(error.to_string())),
                None => (Vec::new(), Some(crate::i18n::t(lang, "ui-router-source-unavailable"))),
            };
            *all_drafts.borrow_mut() = drafts;
            render_list();
            if let Some(error) = error { list_message.set_label(&error); }
        })
    };
    {
        let load_list = load_list.clone();
        refresh.connect_clicked(move |_| load_list());
    }
    for source in [&catalog_source, &own_source] {
        let load_list = load_list.clone();
        source.connect_toggled(move |button| {
            if button.is_active() { load_list(); }
        });
    }
    {
        let render_list = render_list.clone();
        search_entry.connect_search_changed(move |_| render_list());
    }

    // new draft
    {
        let selected_path = selected_path.clone();
        let original_value = original_value.clone();
        let status_label = status_label.clone();
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let api_key_optional_check = api_key_optional_check.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let local_engine = local_engine.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let raw_view = raw_view.clone();
        let editing_path = editing_path.clone();
        let revision = models_revision.clone();
        let catalog_defaults = catalog_defaults.clone();
        new_btn.connect_clicked(move |_| {
            revision.set(revision.get().wrapping_add(1));
            editing_path.set_label(&crate::i18n::t(lang, "ui-router-new-draft"));
            *selected_path.borrow_mut() = None;
            *original_value.borrow_mut() = toml::Value::Table(Default::default());
            id_entry.set_text("");
            name_entry.set_text("");
            base_url_entry.set_text("");
            openai_base_url_entry.set_text("");
            native_base_url_entry.set_text("");
            auth_notes_entry.set_text("");
            set_auth_method(&auth_method, "", lang);
            country_entry.set_text("");
            region_entry.set_text("");
            api_key_env_entry.set_text("");
            api_key_optional_check.set_active(false);
            timeout_entry.set_text("");
            set_default_tier(&tier_entry, "", lang, &catalog_defaults.borrow());
            num_ctx_entry.set_value(0.0);
            model_entry.set_text("");
            models_addr_entry.set_text("");
            model_switching.set_active(false);
            local_engine.set_active(false);
            ui::templates::select_error_template(&error_catalog, crate::services::templates::BUILTIN_ERROR_ID);
            models_view.buffer().set_text("");
            rebuild_tiers((0..=5).map(|i| crate::services::router_drafts::TierForm {
                id: format!("tier{i}"), label: String::new(), rpm: String::new(), rpd: String::new(), tpm: String::new(), tpd: String::new(), ..Default::default()
            }).collect());
            set_research_status(&status_entry, "draft", lang);
            checked_entry.set_text("");
            notes_view.buffer().set_text("");
            sources_view.buffer().set_text("");
            raw_view.buffer().set_text("schema_version = 1\n\n[provider]\nid = \"\"\nname = \"\"\nbase_url = \"\"\napi_key_env = \"\"\ntier = \"\"\n\n[research]\nstatus = \"draft\"\nchecked_on = \"\"\nnotes = \"\"\nsources = []\n");
            status_label.set_label(&crate::i18n::t(lang, "ui-router-new-draft"));
        });
    }

    // use current form as template for a new UI draft
    {
        let selected_path = selected_path.clone();
        let status_label = status_label.clone();
        let editing_path = editing_path.clone();
        template_btn.connect_clicked(move |_| {
            editing_path.set_label(&crate::i18n::t(lang, "ui-router-template-copied"));
            *selected_path.borrow_mut() = None;
            status_label.set_label(&crate::i18n::t(lang, "ui-router-template-copied"));
        });
    }

    // selection -> load
    {
        let selected_path = selected_path.clone();
        let original_value = original_value.clone();
        let status_label = status_label.clone();
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let api_key_optional_check = api_key_optional_check.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let local_engine = local_engine.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let raw_view = raw_view.clone();
        let editing_path = editing_path.clone();
        let saved_snapshot = saved_snapshot.clone();
        let revision = models_revision.clone();
        let catalog_defaults = catalog_defaults.clone();
        list.connect_row_selected(move |_, row| {
            let Some(row) = row else { return; };
            revision.set(revision.get().wrapping_add(1));
            let path = std::path::PathBuf::from(row.widget_name().to_string());
            match router_drafts::load_form(&path) {
                Ok((form, value)) => {
                    editing_path.set_label(&crate::i18n::tf(lang, "ui-router-loaded", &[("path", &path.display().to_string())]));
                    if let Ok(mut sp) = selected_path.try_borrow_mut() { *sp = Some(path.clone()); }
                    let raw = router_drafts::format_provider_toml(&value).unwrap_or_default();
                    *saved_snapshot.borrow_mut() = Some(value.clone());
                    if let Ok(mut ov) = original_value.try_borrow_mut() { *ov = value; }
                    id_entry.set_text(&form.id);
                    name_entry.set_text(&form.name);
                    base_url_entry.set_text(&form.base_url);
                    openai_base_url_entry.set_text(&form.openai_base_url);
                    native_base_url_entry.set_text(&form.native_base_url);
                    auth_notes_entry.set_text(&form.auth_notes);
                    set_auth_method(&auth_method, &form.auth_method, lang);
                    country_entry.set_text(&form.country);
                    region_entry.set_text(&form.region);
                    api_key_env_entry.set_text(&form.api_key_env);
                    api_key_optional_check.set_active(form.api_key_optional);
                    timeout_entry.set_text(&form.timeout);
                    set_default_tier(&tier_entry, &form.tier, lang, &catalog_defaults.borrow());
                    num_ctx_entry.set_value(form.num_ctx.trim().parse::<f64>().unwrap_or(0.0));
                    model_entry.set_text(&form.model);
                    models_addr_entry.set_text(&form.models_addr);
                    model_switching.set_active(form.model_switching);
                    local_engine.set_active(form.local_engine);
                    ui::templates::select_error_template(&error_catalog, &form.error_template);
                    models_view.buffer().set_text(&form.models);
                    rebuild_tiers(form.tiers.clone());
                    set_research_status(&status_entry, &form.research_status, lang);
                    checked_entry.set_text(&form.checked_on);
                    notes_view.buffer().set_text(&form.notes);
                    sources_view.buffer().set_text(&form.sources);
                    raw_view.buffer().set_text(&raw);
                    status_label.set_label(&crate::i18n::tf(lang, "ui-router-loaded", &[("path", &path.display().to_string())]));
                }
                Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-load-error", &[("error", &e.to_string())])),
            }
        });
    }

    let collect_form = std::rc::Rc::new({
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let api_key_optional_check = api_key_optional_check.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let local_engine = local_engine.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let collect_tiers = collect_tiers.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        move || {
            let (s, e) = notes_view.buffer().bounds();
            let notes = notes_view.buffer().text(&s, &e, false).to_string();
            let (s2, e2) = sources_view.buffer().bounds();
            let sources = sources_view.buffer().text(&s2, &e2, false).to_string();
            let (ms, me) = models_view.buffer().bounds();
            let models = models_view.buffer().text(&ms, &me, false).to_string();
            RouterForm {
                id: id_entry.text().to_string(),
                name: name_entry.text().to_string(),
                base_url: base_url_entry.text().to_string(),
                openai_base_url: openai_base_url_entry.text().to_string(),
                native_base_url: native_base_url_entry.text().to_string(),
                auth_notes: auth_notes_entry.text().to_string(),
                auth_method: auth_method.active_id().map(|id| id.to_string()).unwrap_or_default(),
                country: country_entry.text(),
                region: region_entry.text(),
                api_key_env: api_key_env_entry.text().to_string(),
                api_key_optional: api_key_optional_check.is_active(),
                timeout: timeout_entry.text().to_string(),
                tier: tier_entry.active_id().map(|id| id.to_string()).unwrap_or_default(),
                model: model_entry.text().to_string(),
                models,
                models_addr: models_addr_entry.text().to_string(),
                model_switching: model_switching.is_active(),
                error_template: error_catalog.active_id().map(|id| id.to_string()).unwrap_or_default(),
                local_engine: local_engine.is_active(),
                num_ctx: {
                    let v = num_ctx_entry.value() as i64;
                    if v <= 0 { String::new() } else { v.to_string() }
                },
                tiers: collect_tiers(),
                research_status: status_entry.active_id().map(|id| id.to_string()).unwrap_or_default(),
                checked_on: checked_entry.text().to_string(),
                notes,
                sources,
            }
        }
    });

    let current_base_value = {
        let raw_view = raw_view.clone();
        let original_value = original_value.clone();
        std::rc::Rc::new(move || {
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            raw.parse::<toml::Value>().unwrap_or_else(|_| {
                original_value.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()))
            })
        })
    };

    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        form_to_raw_btn.connect_clicked(move |_| {
            let form = collect_form();
            match router_drafts::apply_form(current_base_value(), &form) {
                Ok(value) => match router_drafts::format_provider_toml(&value) {
                    Ok(raw) => { raw_view.buffer().set_text(&raw); status_label.set_label(&crate::i18n::t(lang, "ui-router-form-to-toml-ok")); }
                    Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-toml-serialize-error", &[("error", &e.to_string())])),
                },
                Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-error", &[("error", &e.to_string())])),
            }
        });
    }

    {
        let raw_view = raw_view.clone();
        let original_value = original_value.clone();
        let selected_path = selected_path.clone();
        let status_label = status_label.clone();
        let id_entry = id_entry.clone();
        let name_entry = name_entry.clone();
        let base_url_entry = base_url_entry.clone();
        let openai_base_url_entry = openai_base_url_entry.clone();
        let native_base_url_entry = native_base_url_entry.clone();
        let auth_notes_entry = auth_notes_entry.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let auth_method = auth_method.clone();
        let country_entry = country_entry.clone();
        let region_entry = region_entry.clone();
        let api_key_env_entry = api_key_env_entry.clone();
        let api_key_optional_check = api_key_optional_check.clone();
        let timeout_entry = timeout_entry.clone();
        let tier_entry = tier_entry.clone();
        let num_ctx_entry = num_ctx_entry.clone();
        let model_entry = model_entry.clone();
        let models_addr_entry = models_addr_entry.clone();
        let model_switching = model_switching.clone();
        let error_catalog = error_catalog.clone();
        let models_view = models_view.clone();
        let rebuild_tiers = rebuild_tiers.clone();
        let status_entry = status_entry.clone();
        let checked_entry = checked_entry.clone();
        let notes_view = notes_view.clone();
        let sources_view = sources_view.clone();
        let revision = models_revision.clone();
        let catalog_defaults = catalog_defaults.clone();
        raw_to_form_btn.connect_clicked(move |_| {
            revision.set(revision.get().wrapping_add(1));
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            match raw.parse::<toml::Value>() {
                Ok(value) => {
                    match crate::services::router_drafts::load_form_from_value(&value) {
                        Ok(form) => {
                            *original_value.borrow_mut() = value;
                            let _ = &selected_path;
                            id_entry.set_text(&form.id);
                            name_entry.set_text(&form.name);
                            base_url_entry.set_text(&form.base_url);
                            openai_base_url_entry.set_text(&form.openai_base_url);
                            native_base_url_entry.set_text(&form.native_base_url);
                            auth_notes_entry.set_text(&form.auth_notes);
                            set_auth_method(&auth_method, &form.auth_method, lang);
                            country_entry.set_text(&form.country);
                            region_entry.set_text(&form.region);
                            api_key_env_entry.set_text(&form.api_key_env);
                            api_key_optional_check.set_active(form.api_key_optional);
                            timeout_entry.set_text(&form.timeout);
                            set_default_tier(&tier_entry, &form.tier, lang, &catalog_defaults.borrow());
                            num_ctx_entry.set_value(form.num_ctx.trim().parse::<f64>().unwrap_or(0.0));
                            model_entry.set_text(&form.model);
                            models_addr_entry.set_text(&form.models_addr);
                            model_switching.set_active(form.model_switching);
                            ui::templates::select_error_template(&error_catalog, &form.error_template);
                            models_view.buffer().set_text(&form.models);
                            rebuild_tiers(form.tiers.clone());
                            set_research_status(&status_entry, &form.research_status, lang);
                            checked_entry.set_text(&form.checked_on);
                            notes_view.buffer().set_text(&form.notes);
                            sources_view.buffer().set_text(&form.sources);
                            status_label.set_label(&crate::i18n::t(lang, "ui-router-toml-to-form-ok"));
                        }
                        Err(err) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-error", &[("error", &err.to_string())])),
                    }
                }
                Err(err) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-toml-error", &[("error", &err.to_string())])),
            }
        });
    }

    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        validate_btn.connect_clicked(move |_| {
            let form = collect_form();
            match router_drafts::apply_form(current_base_value(), &form) {
                Ok(value) => {
                    if let Ok(raw) = router_drafts::format_provider_toml(&value) { raw_view.buffer().set_text(&raw); }
                    let problems = router_drafts::validate_value(&value);
                    if problems.is_empty() {
                        status_label.set_label(&crate::i18n::t(lang, "ui-router-valid"));
                    } else {
                        status_label.set_label(&crate::i18n::tf(lang, "ui-router-validation-errors", &[("errors", &problems.join("\n- "))]));
                    }
                }
                Err(e) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-error", &[("error", &e.to_string())])),
            }
        });
    }

    {
        let status = status_label.clone();
        let load = load_list.clone();
        import_provider.connect_clicked(move |button| {
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            let load = load.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Import provider template", gtk4::FileChooserAction::Open, None,
                move |path| match ui::templates::import_provider(&path) {
                    Ok(target) => {
                        load();
                        status.set_label(&crate::i18n::tf(lang, "ui-router-imported", &[("path", &target.display().to_string())]));
                    }
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    {
        let status = status_label.clone();
        let raw_view = raw_view.clone();
        export_provider.connect_clicked(move |button| {
            let buffer = raw_view.buffer();
            let (start, end) = buffer.bounds();
            let raw = buffer.text(&start, &end, false);
            let result = raw.parse::<toml::Value>().map_err(|error| error.to_string())
                .and_then(|value| crate::services::templates::provider_template_id(&value).map(str::to_owned));
            let id = match result {
                Ok(id) => id,
                Err(error) => { status.set_label(&error); return; }
            };
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Export provider template", gtk4::FileChooserAction::Save,
                Some(&format!("{id}.toml")),
                move |path| match crate::services::templates::write_new(&path, raw.as_str()) {
                    Ok(()) => status.set_label(&crate::i18n::tf(lang, "ui-router-exported", &[("path", &path.display().to_string())])),
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    {
        let status = status_label.clone();
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        export_runtime.connect_clicked(move |_| {
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            let value = raw.parse::<toml::Value>().ok().or_else(|| {
                let form = collect_form();
                crate::services::router_drafts::apply_form(current_base_value(), &form).ok()
            });
            match value {
                Some(value) => match crate::services::router_drafts::save_runtime_config_export(&value) {
                    Ok(path) => status.set_label(&crate::i18n::tf(lang, "ui-router-export-runtime-ok", &[("path", &path.display().to_string())])),
                    Err(err) => status.set_label(&crate::i18n::tf(lang, "ui-router-export-failed", &[("error", &err.to_string())])),
                },
                None => status.set_label(&crate::i18n::t(lang, "ui-router-export-failed-invalid")),
            }
        });
    }
    {
        let status = status_label.clone();
        let raw_view = raw_view.clone();
        let state = state.clone();
        prepare_provider.connect_clicked(move |button| {
            let buffer = raw_view.buffer();
            let (start, end) = buffer.bounds();
            let result = buffer.text(&start, &end, false).parse::<toml::Value>();
            match result {
                Ok(profile) => {
                    let parent = button.root().and_downcast::<gtk4::Window>();
                    let state = state.borrow();
                    ui::templates::show_router_setup(
                        parent.as_ref(), profile, state.active_project.as_deref().unwrap_or("."),
                    );
                }
                Err(error) => status.set_label(&error.to_string()),
            }
        });
    }
    {
        let status = status_label.clone();
        let catalog = error_catalog.clone();
        let refresh_error_catalog = refresh_error_catalog.clone();
        import_error.connect_clicked(move |button| {
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            let catalog = catalog.clone();
            let refresh_error_catalog = refresh_error_catalog.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Import error template", gtk4::FileChooserAction::Open, None,
                move |path| {
                    let status = status.clone();
                    let catalog = catalog.clone();
                    let refresh_error_catalog = refresh_error_catalog.clone();
                    glib::MainContext::default().spawn_local(async move {
                        match ui::templates::import_error(&path).await {
                            Ok(target) => {
                                refresh_error_catalog();
                                catalog.set_active_id(target.to_str());
                                status.set_label(&crate::i18n::tf(lang, "ui-router-imported", &[("path", &target.display().to_string())]));
                            }
                            Err(error) => status.set_label(&error),
                        }
                    });
                },
            );
        });
    }
    {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        graph_btn.connect_clicked(move |_| {
            let (s, e) = raw_view.buffer().bounds();
            let raw = raw_view.buffer().text(&s, &e, false).to_string();
            let value = raw.parse::<toml::Value>().ok().or_else(|| {
                let form = collect_form();
                crate::services::router_drafts::apply_form(current_base_value(), &form).ok()
            });
            match value {
                Some(value) => {
                    let graph = crate::services::router_graph::graph_from_toml(&value, None);
                    let editor = ui::graph_view::GraphEditor::new(lang);
                    editor.view.set_graph(graph);
                    editor.view.widget.set_content_width(1400);
                    editor.view.widget.set_content_height(900);
                    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
                    toolbar.set_margin_start(8); toolbar.set_margin_end(8); toolbar.set_margin_top(6); toolbar.set_margin_bottom(6);
                    let del = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove-link"));
                    let del_node = gtk4::Button::with_label(&crate::i18n::t(lang, "ui-router-remove-node"));
                    let hint = gtk4::Label::builder().label(&crate::i18n::t(lang, "ui-router-graph-hint")).halign(gtk4::Align::Start).hexpand(true).wrap(true).css_classes(["dim-label"]).build();
                    toolbar.append(&del);
                    toolbar.append(&del_node);
                    toolbar.append(&hint);
                    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
                    let header = adw::HeaderBar::new();
                    content.append(&header);
                    content.append(&toolbar);
                    content.append(&editor.root);
                    {
                        let view_c = editor.view.clone();
                        del.connect_clicked(move |_| { view_c.remove_selected_link(); });
                    }
                    {
                        let view_c = editor.view.clone();
                        del_node.connect_clicked(move |_| { view_c.remove_selected_node(); });
                    }
                    let win = adw::Window::builder()
                        .title("Router graph")
                        .default_width(1200)
                        .default_height(760)
                        .content(&content)
                        .build();
                    win.present();
                }
                None => status_label.set_label(&crate::i18n::t(lang, "ui-router-graph-invalid")),
            }
        });
    }

    for (button, export) in [(save_btn, false), (copy_to_own, true)] {
        let collect_form = collect_form.clone();
        let current_base_value = current_base_value.clone();
        let raw_view = raw_view.clone();
        let status_label = status_label.clone();
        let load_list = load_list.clone();
        let editing_path = editing_path.clone();
        let selected_path = selected_path.clone();
        let saved_snapshot = saved_snapshot.clone();
        let original_value = original_value.clone();
        let active_directory = active_directory.clone();
        button.connect_clicked(move |_| {
            let destination = if export {
                router_drafts::ui_drafts_dir()
            } else {
                active_directory.borrow().clone()
            };
            let Some(directory) = destination else {
                status_label.set_label(&crate::i18n::t(lang, "ui-router-source-unavailable"));
                return;
            };
            let result = router_drafts::apply_form(current_base_value(), &collect_form()).and_then(|value| {
                let opened = selected_path.borrow();
                let snapshot = saved_snapshot.borrow();
                let original = if export { None } else { opened.as_deref().zip(snapshot.as_ref()) };
                router_drafts::save_provider_to_directory(&directory, &value, original)
                    .map(|path| (path, value))
            });
            match result {
                Ok((path, value)) => {
                    let display = path.display().to_string();
                    let key = if export { "ui-router-exported" } else { "ui-router-saved-provider" };
                    status_label.set_label(&crate::i18n::tf(lang, key, &[("path", &display)]));
                    if !export {
                        if let Ok(raw) = router_drafts::format_provider_toml(&value) {
                            raw_view.buffer().set_text(&raw);
                        }
                        *selected_path.borrow_mut() = Some(path);
                        *saved_snapshot.borrow_mut() = Some(value.clone());
                        *original_value.borrow_mut() = value;
                        editing_path.set_label(&crate::i18n::tf(lang, "ui-router-loaded", &[("path", &display)]));
                        let load_list = load_list.clone();
                        gtk4::glib::idle_add_local_once(move || load_list());
                    }
                }
                Err(error) => status_label.set_label(&crate::i18n::tf(lang, "ui-router-save-failed", &[("error", &error)])),
            }
        });
    }

    (root, load_list)
}
