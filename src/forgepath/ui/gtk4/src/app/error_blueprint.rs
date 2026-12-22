use gtk4::glib;
use gtk4::prelude::*;
use libadwaita as adw;
use std::rc::Rc;

use crate::i18n::Lang;
use crate::ui;

pub(super) fn open_error_blueprint(parent: Option<&gtk4::Window>, reference: &str, value: toml::Value, lang: Lang) {
    open_blueprint(parent, reference, value, lang, None);
}

pub(super) fn open_package_blueprint(
    parent: Option<&gtk4::Window>,
    value: toml::Value,
    source: ui::provider_package::PackageSource,
    lang: Lang,
) {
    let reference = source.path.display().to_string();
    open_blueprint(parent, &reference, value, lang, Some(source));
}

fn open_blueprint(
    parent: Option<&gtk4::Window>,
    reference: &str,
    value: toml::Value,
    lang: Lang,
    source: Option<ui::provider_package::PackageSource>,
) {
    let t = crate::i18n::I18n::new(lang);
    let original = std::rc::Rc::new(std::cell::RefCell::new(value.clone()));
    let base_dir = std::rc::Rc::new(std::path::Path::new(reference).parent().map(|p| p.to_path_buf()));
    let graph = crate::services::router_graph::graph_from_toml(&value, base_dir.as_deref());
    let editor = ui::graph_view::GraphEditor::new(lang);
    editor.view.set_graph(graph);
    editor.view.widget.set_content_width(1600);
    editor.view.widget.set_content_height(2400);

    // inspector
    let inspector = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    inspector.set_margin_top(8); inspector.set_margin_bottom(8); inspector.set_margin_start(8); inspector.set_margin_end(8);
    inspector.set_width_request(320);
    let insp_title = gtk4::Label::builder().label(&t.text("ui-router-inspector")).halign(gtk4::Align::Start).css_classes(["title-4"]).build();
    let insp_kind = gtk4::Label::builder().label(&t.text("ui-router-select-node")).halign(gtk4::Align::Start).wrap(true).selectable(true).build();
    inspector.append(&insp_title);
    inspector.append(&insp_kind);

    let rule_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let rule_id = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-rule-id-placeholder")).build();
    let rule_code = crate::ui::combo_box_text();
    rule_code.append_text("RATE_LIMIT_EXCEEDED");
    rule_code.append_text("QUOTA_EXCEEDED");
    rule_code.append_text("DAILY_LIMIT_EXCEEDED");
    rule_code.append_text("CONCURRENCY_LIMIT_EXCEEDED");
    rule_code.append_text("AUTH_FAILED");
    rule_code.append_text("ACCESS_DENIED");
    rule_code.append_text("AUTH_BLOCKED");
    rule_code.append_text("MISSING_SESSION_ID");
    rule_code.append_text("MODEL_REQUIRES_PAID_PLAN");
    rule_code.append_text("INVALID_REQUEST");
    rule_code.append_text("REQUEST_TOO_LONG");
    rule_code.append_text("TEXT_TOO_LONG");
    rule_code.append_text("METHOD_NOT_ALLOWED");
    rule_code.append_text("ALREADY_EXISTS");
    rule_code.append_text("NOT_FOUND");
    rule_code.append_text("TIMEOUT");
    rule_code.append_text("SERVICE_UNAVAILABLE");
    rule_code.append_text("ENDPOINT_UNAVAILABLE");
    rule_code.append_text("REQUEST_CANCELLED");
    rule_code.append_text("UNKNOWN_ERROR");
    let rule_when = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-rule-when-placeholder")).build();
    let rule_apply = gtk4::Button::with_label(&t.text("ui-router-apply-rule"));
    for (lbl, w) in [("id", rule_id.upcast_ref::<gtk4::Widget>()), ("code", rule_code.upcast_ref::<gtk4::Widget>()), ("when (TOML)", rule_when.upcast_ref::<gtk4::Widget>())] {
        let b = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        b.append(&gtk4::Label::builder().label(lbl).halign(gtk4::Align::Start).css_classes(["dim-label"]).build());
        b.append(w);
        rule_box.append(&b);
    }
    rule_box.append(&rule_apply);
    rule_box.set_visible(false);
    inspector.append(&rule_box);

    let policy_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let policy_code = gtk4::Label::builder().label("-").halign(gtk4::Align::Start).selectable(true).build();
    let policy_cooldown = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-policy-cooldown-placeholder")).build();
    let policy_failure = crate::ui::combo_box_text();
    for v in ["provider_transient","provider_permanent_model","provider_auth","provider_request_shape","provider_quota","provider_daily_limit","provider_rate_limit","provider_concurrency_limit","provider_unknown"] { policy_failure.append_text(v); }
    let policy_apply = gtk4::Button::with_label(&t.text("ui-router-apply-policy"));
    for (lbl, w) in [("code", policy_code.upcast_ref::<gtk4::Widget>()), ("cooldown", policy_cooldown.upcast_ref::<gtk4::Widget>()), ("failure_class", policy_failure.upcast_ref::<gtk4::Widget>())] {
        let b = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        b.append(&gtk4::Label::builder().label(lbl).halign(gtk4::Align::Start).css_classes(["dim-label"]).build());
        b.append(w);
        policy_box.append(&b);
    }
    policy_box.append(&policy_apply);
    policy_box.set_visible(false);
    inspector.append(&policy_box);

    let sep_insp = gtk4::Separator::new(gtk4::Orientation::Vertical);
    editor.root.append(&sep_insp);
    editor.root.append(&inspector);

    // inspector wiring
    {
        let original = original.clone();
        let insp_kind = insp_kind.clone();
        let rule_box = rule_box.clone();
        let policy_box = policy_box.clone();
        let rule_id = rule_id.clone();
        let rule_code = rule_code.clone();
        let rule_when = rule_when.clone();
        let policy_code = policy_code.clone();
        let policy_cooldown = policy_cooldown.clone();
        let policy_failure = policy_failure.clone();
        editor.view.set_on_select(move |sel| {
            rule_box.set_visible(false);
            policy_box.set_visible(false);
            let Some(id) = sel else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-select-node")); return; };
            let value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            if let Some(idx_str) = id.strip_prefix("rule:") {
                if let Ok(idx) = idx_str.parse::<usize>() {
                    if let Some(rule) = value.get("rule").and_then(|v| v.as_array()).and_then(|a| a.get(idx)) {
                        insp_kind.set_label(&crate::i18n::tf(lang, "ui-router-rule-label", &[("id", &id)]));
                        rule_id.set_text(rule.get("id").and_then(|v| v.as_str()).unwrap_or(""));
                        let code = rule.get("code").and_then(|v| v.as_str()).unwrap_or("");
                        rule_code.set_active_id(Some(code));
                        // fallback: set by matching text
                        if rule_code.active_text().as_deref() != Some(code) {
                            // try to select by scanning
                            let mut i = 0;
                            loop {
                                rule_code.set_active(Some(i));
                                if rule_code.active_text().is_none() { rule_code.set_active(None); break; }
                                if rule_code.active_text().as_deref() == Some(code) { break; }
                                i += 1;
                                if i > 50 { rule_code.set_active(None); break; }
                            }
                        }
                        rule_when.set_text(&rule.get("when").map(|v| v.to_string()).unwrap_or_default());
                        rule_box.set_visible(true);
                        return;
                    }
                }
            }
            if let Some(code) = id.strip_prefix("code:") {
                insp_kind.set_label(&format!("Policy: {}", code));
                policy_code.set_label(code);
                let pol = value.get("policy").and_then(|v| v.as_table()).and_then(|t| t.get(code)).and_then(|v| v.as_table());
                let cooldown = pol.and_then(|p| p.get("cooldown")).and_then(|v| v.as_str()).unwrap_or("");
                policy_cooldown.set_text(cooldown);
                let fc = pol.and_then(|p| p.get("failure_class")).and_then(|v| v.as_str()).unwrap_or("");
                let mut i = 0;
                loop {
                    policy_failure.set_active(Some(i));
                    if policy_failure.active_text().is_none() { policy_failure.set_active(None); break; }
                    if policy_failure.active_text().as_deref() == Some(fc) { break; }
                    i += 1;
                    if i > 50 { policy_failure.set_active(None); break; }
                }
                policy_box.set_visible(true);
                return;
            }
            insp_kind.set_label(&format!("Solmu: {}", id));
        });
    }

    {
        let original = original.clone();
        let view_c = editor.view.clone();
        let rule_id = rule_id.clone();
        let rule_code = rule_code.clone();
        let rule_when = rule_when.clone();
        let insp_kind = insp_kind.clone();
        let base_dir = base_dir.clone();
        rule_apply.connect_clicked(move |_| {
            let Some(sel) = view_c.selected_node_id() else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-no-rule-selected")); return; };
            let Some(idx_str) = sel.strip_prefix("rule:") else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-selected-not-rule")); return; };
            let Ok(idx) = idx_str.parse::<usize>() else { return; };
            let mut value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            let Some(rules) = value.get_mut("rule").and_then(|v| v.as_array_mut()) else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-rules-missing")); return; };
            let Some(rule) = rules.get_mut(idx).and_then(|v| v.as_table_mut()) else { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-rule-index-missing")); return; };
            let new_id = rule_id.text().trim().to_string();
            if !new_id.is_empty() { rule.insert("id".into(), toml::Value::String(new_id)); }
            if let Some(code) = rule_code.active_text() { rule.insert("code".into(), toml::Value::String(code.to_string())); }
            let source = format!("when = {}", rule_when.text().trim());
            let Ok(mut entry) = toml::from_str::<toml::Table>(&source) else {
                insp_kind.set_label(&crate::i18n::t(lang, "ui-router-invalid-toml-condition"));
                return;
            };
            let Some(toml::Value::Table(when)) = entry.remove("when") else {
                insp_kind.set_label(&crate::i18n::t(lang, "ui-router-condition-must-be-table"));
                return;
            };
            rule.insert("when".into(), toml::Value::Table(when));
            let mut graph = crate::services::router_graph::graph_from_toml(&value, base_dir.as_deref());
            let old = view_c.graph();
            for n in &mut graph.nodes { if let Some(on) = old.nodes.iter().find(|x| x.id == n.id) { n.x = on.x; n.y = on.y; } }
            view_c.set_graph(graph);
            if let Ok(mut o) = original.try_borrow_mut() { *o = value; }
            insp_kind.set_label(&crate::i18n::t(lang, "ui-router-rule-updated"));
        });
    }

    {
        let original = original.clone();
        let view_c = editor.view.clone();
        let policy_code = policy_code.clone();
        let policy_cooldown = policy_cooldown.clone();
        let policy_failure = policy_failure.clone();
        let insp_kind = insp_kind.clone();
        let base_dir = base_dir.clone();
        policy_apply.connect_clicked(move |_| {
            let code = policy_code.label().to_string();
            if code.is_empty() || code == "-" { insp_kind.set_label(&crate::i18n::t(lang, "ui-router-no-policy-selected")); return; }
            let mut value = original.try_borrow().map(|v| v.clone()).unwrap_or(toml::Value::Table(Default::default()));
            let root = value.as_table_mut();
            let Some(root) = root else { return; };
            let policy = root.entry("policy").or_insert_with(|| toml::Value::Table(Default::default()));
            let Some(policy_tbl) = policy.as_table_mut() else { return; };
            let entry = policy_tbl.entry(code.clone()).or_insert_with(|| toml::Value::Table(Default::default()));
            let Some(entry_tbl) = entry.as_table_mut() else { return; };
            let cd = policy_cooldown.text().trim().to_string();
            if cd.is_empty() { entry_tbl.remove("cooldown"); } else { entry_tbl.insert("cooldown".into(), toml::Value::String(cd)); }
            if let Some(fc) = policy_failure.active_text() { entry_tbl.insert("failure_class".into(), toml::Value::String(fc.to_string())); }
            let mut graph = crate::services::router_graph::graph_from_toml(&value, base_dir.as_deref());
            let old = view_c.graph();
            for n in &mut graph.nodes { if let Some(on) = old.nodes.iter().find(|x| x.id == n.id) { n.x = on.x; n.y = on.y; } }
            view_c.set_graph(graph);
            if let Ok(mut o) = original.try_borrow_mut() { *o = value; }
            insp_kind.set_label(&crate::i18n::tf(lang, "ui-router-policy-updated", &[("code", &code)]));
        });
    }
    let toolbar = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    toolbar.set_margin_start(8); toolbar.set_margin_end(8); toolbar.set_margin_top(6); toolbar.set_margin_bottom(6);
    let del = gtk4::Button::with_label(&t.text("ui-router-remove-link"));
    let del_node = gtk4::Button::with_label(&t.text("ui-router-remove-node"));
    let save = gtk4::Button::with_label(&t.text("ui-router-export-error-toml"));
    let status = gtk4::Label::builder().label(reference).halign(gtk4::Align::Start).hexpand(true).wrap(true).selectable(true).css_classes(["dim-label"]).build();
    toolbar.append(&del); toolbar.append(&del_node); toolbar.append(&save);
    if let Some(source) = source {
        let (original, view) = (original.clone(), editor.view.clone());
        let export = ui::provider_package::export_button(lang, source, &status, move || {
            let value = crate::services::router_graph::apply_error_rules_graph(
                original.borrow().clone(), &view.graph(),
            )?;
            toml::to_string_pretty(&value).map_err(|error| error.to_string())
        });
        toolbar.append(&export);
    }
    toolbar.append(&status);

    let sim_row = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    sim_row.set_margin_start(8); sim_row.set_margin_end(8); sim_row.set_margin_bottom(6);
    let sim_status = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-status-placeholder")).width_chars(10).build();
    let sim_provider = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-provider-placeholder")).width_chars(14).build();
    let sim_code = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-code-placeholder")).width_chars(18).build();
    let sim_msg = gtk4::Entry::builder().placeholder_text(&t.text("ui-router-sim-message-placeholder")).hexpand(true).build();
    let sim_btn = gtk4::Button::with_label(&t.text("ui-router-simulate"));
    let sim_out = gtk4::Label::builder().label(&t.text("ui-router-simulation-none")).halign(gtk4::Align::Start).selectable(true).css_classes(["dim-label"]).build();
    sim_row.append(&gtk4::Label::new(Some("Sim:")));
    sim_row.append(&sim_status);
    sim_row.append(&sim_provider);
    sim_row.append(&sim_code);
    sim_row.append(&sim_msg);
    sim_row.append(&sim_btn);
    sim_row.append(&sim_out);
    let show_result = {
        let sim_out = sim_out.clone();
        let view = editor.view.clone();
        move |outcome: &crate::services::router_graph::SimResult| {
            view.clear_sim();
            let Some(code) = &outcome.code else {
                sim_out.set_label(&crate::i18n::t(lang, "ui-router-no-matching-rule"));
                return;
            };
            let rule = outcome.rule_id.as_deref().unwrap_or("fallback");
            let cooldown = outcome.cooldown.as_deref().unwrap_or("–");
            sim_out.set_label(&format!("{rule} → {code} | Cooldown: {cooldown}"));
        }
    };
    let history = Rc::new(ui::simulation_history::History::new(reference, lang, show_result.clone(), {
        let (status, provider, code, message) =
            (sim_status.clone(), sim_provider.clone(), sim_code.clone(), sim_msg.clone());
        move |input| {
            status.set_text(&input.status.map(|value| value.to_string()).unwrap_or_default());
            provider.set_text(input.provider.as_deref().unwrap_or_default());
            code.set_text(&input.body_code);
            message.set_text(&input.text);
        }
    }));
    let read_rules = {
        let (original, view) = (original.clone(), editor.view.clone());
        move || crate::services::router_graph::apply_error_rules_graph(
            original.borrow().clone(), &view.graph(),
        )
    };
    let read_input = {
        let (status, provider, code, message) =
            (sim_status.clone(), sim_provider.clone(), sim_code.clone(), sim_msg.clone());
        move || {
            let status = match status.text().trim() {
                "" => None,
                text => Some(text.parse::<i64>().map_err(|_| {
                    crate::i18n::t(lang, "ui-router-invalid-http-status")
                })?),
            };
            let provider = provider.text().trim().to_string();
            Ok(crate::services::router_graph::SimInput {
                status,
                provider: (!provider.is_empty()).then_some(provider),
                body_code: code.text().to_string(),
                text: message.text().to_string(),
            })
        }
    };
    let archive = ui::simulation_archive::controls(lang, reference, read_rules.clone(), read_input.clone());
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    let header = adw::HeaderBar::new();
    content.append(&header); content.append(&toolbar); content.append(&sim_row); content.append(&history.root); content.append(&archive); content.append(&editor.root);
    {
        let view_c = editor.view.clone();
        del.connect_clicked(move |_| { view_c.remove_selected_link(); });
    }
    {
        let view_c = editor.view.clone();
        del_node.connect_clicked(move |_| { view_c.remove_selected_node(); });
    }
    {
        let view_c = editor.view.clone();
        sim_btn.connect_clicked(move |button| {
            let (value, input) = match read_input().and_then(|input| read_rules().map(|rules| (rules, input))) {
                Ok(data) => data,
                Err(error) => {
                    view_c.clear_sim();
                    sim_out.set_label(&error);
                    return;
                }
            };
            let graph = view_c.graph();
            view_c.clear_sim();
            sim_out.set_label(&crate::i18n::t(lang, "ui-router-simulating"));
            button.set_sensitive(false);
            let button = button.clone();
            let sim_out = sim_out.clone();
            let view = view_c.clone();
            let history = history.clone();
            let show_result = show_result.clone();
            glib::MainContext::default().spawn_local(async move {
                let result = crate::services::router_graph::simulate_error_rules(&value, &input).await;
                button.set_sensitive(true);
                let outcome = match result {
                    Ok(outcome) => outcome,
                    Err(error) => {
                        sim_out.set_label(&format!("Simulation error: {error}"));
                        return;
                    }
                };
                history.record(&input, &outcome);
                show_result(&outcome);
                let Some(code) = outcome.code else { return; };
                let rule_title = outcome.rule_id.map(|id| format!("{id}\n"));
                let code_id = format!("code:{code}");
                let nodes = [
                    graph.nodes.iter().find(|node| node.id == "input"),
                    rule_title.as_ref().and_then(|title| graph.nodes.iter().find(|node| {
                        node.id.starts_with("rule:") && node.title.starts_with(title)
                    })),
                    graph.nodes.iter().find(|node| node.id == code_id),
                ];
                let points: Vec<_> = nodes.into_iter().flatten()
                    .map(|node| (node.x + 120.0, node.y + 40.0))
                    .collect();
                if points.len() >= 2 {
                    view.set_sim_path(points);
                }
            });
        });
    }
    {
        let view = editor.view.clone();
        let original = original.clone();
        let status = status.clone();
        save.connect_clicked(move |button| {
            let updated = match crate::services::router_graph::apply_error_rules_graph(
                original.borrow().clone(), &view.graph(),
            ).and_then(|value| toml::to_string_pretty(&value).map_err(|error| error.to_string())) {
                Ok(text) => text,
                Err(error) => { status.set_label(&error); return; }
            };
            let parent = button.root().and_downcast::<gtk4::Window>();
            let status = status.clone();
            ui::templates::choose_toml(
                parent.as_ref(), "Export error template", gtk4::FileChooserAction::Save,
                Some("error-rules.toml"),
                move |path| match crate::services::templates::write_new(&path, &updated) {
                    Ok(()) => status.set_label(&crate::i18n::tf(lang, "ui-router-exported", &[("path", &path.display().to_string())])),
                    Err(error) => status.set_label(&error),
                },
            );
        });
    }
    let win = adw::Window::builder().title(&crate::i18n::t(lang, "ui-router-open-error-blueprint")).default_width(1300).default_height(800).content(&content).build();
    if let Some(parent) = parent {
        win.set_transient_for(Some(parent));
    }
    win.present();
}

