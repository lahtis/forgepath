use std::{cell::RefCell, ffi::OsStr, rc::Rc};

use gtk4::{glib, prelude::*};
use serde::Deserialize;
use serde_json::{json, Value};

use crate::{
    i18n::{t, tf, Lang},
    services::runner::forgepath_json_args,
};

#[derive(Deserialize)]
struct Report {
    project_id: String,
    as_of: i64,
    routes: Vec<Route>,
}

#[derive(Deserialize)]
struct Route {
    service: String,
    route: String,
    enabled: bool,
    mode: String,
    granted_tokens: Option<i64>,
    available_tokens: Option<i64>,
    reserved_tokens: i64,
    requests: i64,
    input_tokens: i64,
    output_tokens: i64,
    uncertain_requests: i64,
    unpriced_requests: i64,
    period_start: Option<i64>,
    period_end: Option<i64>,
    money_limit_minor: Option<i64>,
    currency: Option<String>,
    cost_numerator_by_currency: std::collections::BTreeMap<String, i128>,
    price_sources: Vec<String>,
    cooldowns: Vec<Cooldown>,
}

#[derive(Deserialize)]
struct Cooldown {
    model: Option<String>,
    until: f64,
    reason: Option<String>,
}

impl Route {
    fn can_allocate(&self) -> bool {
        self.enabled && self.route == "paid" && self.mode == "balance"
    }

    fn details(&self, lang: Lang, now: i64) -> String {
        let amount = |value: Option<i64>| value.map_or_else(|| "—".into(), |n| n.to_string());
        let access = match (self.enabled, self.period_start, self.available_tokens) {
            (false, _, _) => "api-budget-disabled",
            (true, Some(start), _) if start > now => "api-budget-period-pending",
            (true, _, Some(n)) if n <= 0 => "api-budget-empty",
            (true, _, Some(n)) if self.granted_tokens.is_some_and(|granted| n <= granted / 10) => {
                "api-budget-low"
            }
            _ => "api-budget-enabled",
        };
        let mut lines = vec![
            t(lang, access),
            tf(
                lang,
                "api-budget-tokens",
                &[
                    ("granted", &amount(self.granted_tokens)),
                    ("reserved", &self.reserved_tokens.to_string()),
                    ("available", &amount(self.available_tokens)),
                ],
            ),
            tf(
                lang,
                "api-budget-usage",
                &[
                    ("requests", &self.requests.to_string()),
                    ("input", &self.input_tokens.to_string()),
                    ("output", &self.output_tokens.to_string()),
                    ("estimated", &self.uncertain_requests.to_string()),
                ],
            ),
        ];
        if let Some((start, end)) = self.period_start.zip(self.period_end) {
            lines.push(tf(
                lang,
                "api-budget-period",
                &[("start", &date(start)), ("end", &date(end))],
            ));
        }
        let costs = self
            .cost_numerator_by_currency
            .iter()
            .map(|(currency, numerator)| {
                format!(
                    "{}.{:06} {currency}",
                    numerator / 1_000_000,
                    numerator % 1_000_000
                )
            })
            .collect::<Vec<_>>()
            .join(", ");
        lines.push(tf(
            lang,
            "api-budget-cost",
            &[
                ("cost", if costs.is_empty() { "—" } else { &costs }),
                ("unknown", &self.unpriced_requests.to_string()),
            ],
        ));
        if let Some((limit, currency)) = self.money_limit_minor.zip(self.currency.as_deref()) {
            lines.push(tf(
                lang,
                "api-budget-money-cap",
                &[("limit", &limit.to_string()), ("currency", currency)],
            ));
        }
        lines.extend(self.price_sources.iter().cloned());
        for cooldown in &self.cooldowns {
            lines.push(tf(
                lang,
                "api-budget-cooldown",
                &[
                    ("target", cooldown.model.as_deref().unwrap_or(&self.service)),
                    ("reason", cooldown.reason.as_deref().unwrap_or("—")),
                    ("time", &date(cooldown.until.ceil() as i64)),
                ],
            ));
        }
        lines.join("\n\n")
    }
}

fn date(timestamp: i64) -> String {
    glib::DateTime::from_unix_local(timestamp)
        .and_then(|date| date.format("%Y-%m-%d %H:%M:%S"))
        .map_or_else(|_| timestamp.to_string(), |date| date.to_string())
}

async fn call(project: &str, action: &str, request: Option<Value>) -> Result<Value, String> {
    let (config, temporary_config, _, _) = super::project_providers::project_run_config(project)?;
    let mut args = vec![
        OsStr::new("api-budgets"),
        OsStr::new(action),
        OsStr::new("--repo"),
        OsStr::new(project),
    ];
    if let Some(config) = &config {
        args.extend([OsStr::new("--config"), OsStr::new(config)]);
    }
    let result = forgepath_json_args(&args, request.map(|value| value.to_string())).await;
    drop(temporary_config);
    result
}

fn label() -> gtk4::Label {
    gtk4::Label::builder()
        .selectable(true)
        .wrap(true)
        .xalign(0.0)
        .build()
}

fn entry(lang: Lang, key: &str) -> gtk4::Entry {
    let placeholder = t(lang, key);
    let entry = gtk4::Entry::builder()
        .placeholder_text(&placeholder)
        .build();
    entry.update_property(&[gtk4::accessible::Property::Label(&placeholder)]);
    entry
}

fn export(parent: &gtk4::Window, lang: Lang, report: &Value, status: &gtk4::Label) {
    let dialog = gtk4::FileChooserDialog::new(
        Some(&t(lang, "api-budget-export")),
        Some(parent),
        gtk4::FileChooserAction::Save,
        &[
            (&t(lang, "api-budget-cancel"), gtk4::ResponseType::Cancel),
            (&t(lang, "api-budget-export"), gtk4::ResponseType::Accept),
        ],
    );
    dialog.set_current_name("api-budgets.json");
    dialog.set_modal(true);
    let report = report.clone();
    let status = status.clone();
    dialog.connect_response(move |dialog, response| {
        if response == gtk4::ResponseType::Accept {
            if let Some(file) = dialog.file() {
                let result = file
                    .path()
                    .ok_or_else(|| t(lang, "api-budget-local-file"))
                    .and_then(|path| {
                        let mut data = serde_json::to_string_pretty(&report)
                            .map_err(|error| error.to_string())?;
                        data.push('\n');
                        use std::io::Write;
                        let directory = path
                            .parent()
                            .ok_or_else(|| t(lang, "api-budget-local-file"))?;
                        let mut temporary = tempfile::NamedTempFile::new_in(directory)
                            .map_err(|error| error.to_string())?;
                        temporary
                            .write_all(data.as_bytes())
                            .map_err(|error| error.to_string())?;
                        temporary
                            .persist(&path)
                            .map_err(|error| error.to_string())?;
                        Ok(())
                    });
                status.set_text(
                    &result.map_or_else(|error| error, |_| t(lang, "api-budget-exported")),
                );
            }
        }
        dialog.close();
    });
    dialog.present();
}

pub fn present(parent: &gtk4::Window, project: Option<String>, lang: Lang) -> gtk4::Window {
    let window = gtk4::Window::builder()
        .title(t(lang, "api-budget-title"))
        .transient_for(parent)
        .destroy_with_parent(true)
        .default_width(720)
        .default_height(540)
        .build();
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 10);
    content.set_margin_top(12);
    content.set_margin_bottom(12);
    content.set_margin_start(12);
    content.set_margin_end(12);
    window.set_child(Some(&content));
    let Some(project) = project else {
        content.append(&gtk4::Label::new(Some(&t(
            lang,
            "api-budget-select-project",
        ))));
        window.present();
        return window;
    };
    let project_label = label();
    project_label.set_text(&project);
    content.append(&project_label);

    let picker = crate::ui::combo_box_text();
    let route_label = t(lang, "api-budget-route");
    picker.update_property(&[gtk4::accessible::Property::Label(&route_label)]);
    content.append(&picker);
    let details = label();
    let scroll = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&details)
        .build();
    content.append(&scroll);

    let tokens = entry(lang, "api-budget-amount");
    tokens.set_input_purpose(gtk4::InputPurpose::Digits);
    let expiry = entry(lang, "api-budget-expiry");
    let allocate = gtk4::Button::with_label(&t(lang, "api-budget-add"));
    let allocation = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    allocation.append(&tokens);
    allocation.append(&expiry);
    allocation.append(&allocate);
    content.append(&allocation);

    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    let refresh = gtk4::Button::with_label(&t(lang, "api-budget-refresh"));
    let export_button = gtk4::Button::with_label(&t(lang, "api-budget-export"));
    actions.append(&refresh);
    actions.append(&export_button);
    content.append(&actions);
    let status = label();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    content.append(&status);

    let snapshot = Rc::new(RefCell::new(None::<(Value, Report)>));
    let update = {
        let (snapshot, details, allocation, export_button) = (
            snapshot.clone(),
            details.clone(),
            allocation.downgrade(),
            export_button.downgrade(),
        );
        move |picker: &gtk4::ComboBoxText| {
            let (Some(allocation), Some(export_button)) =
                (allocation.upgrade(), export_button.upgrade())
            else {
                return;
            };
            let state = snapshot.borrow();
            export_button.set_sensitive(state.is_some());
            let route = state.as_ref().and_then(|(_, report)| {
                let route = report.routes.get(picker.active()? as usize)?;
                Some((route, report.as_of))
            });
            allocation.set_visible(route.is_some_and(|(route, _)| route.can_allocate()));
            details.set_text(&route.map_or_else(
                || {
                    if state.is_some() {
                        t(lang, "api-budget-no-routes")
                    } else {
                        String::new()
                    }
                },
                |(route, at)| route.details(lang, at),
            ));
        }
    };
    picker.connect_changed(update.clone());
    update(&picker);
    let run = {
        let (picker, status, snapshot, content, tokens) = (
            picker.downgrade(),
            status.clone(),
            snapshot.clone(),
            content.downgrade(),
            tokens.clone(),
        );
        move |request: Option<Value>| {
            let (Some(content), Some(picker)) = (content.upgrade(), picker.upgrade()) else {
                return;
            };
            content.set_sensitive(false);
            status.set_text(&t(lang, "api-budget-loading"));
            let (project, picker, status, snapshot, tokens, update) = (
                project.clone(),
                picker.clone(),
                status.clone(),
                snapshot.clone(),
                tokens.clone(),
                update.clone(),
            );
            glib::MainContext::default().spawn_local(async move {
                let mut saved = false;
                let result = async {
                    if let Some(request) = request {
                        call(&project, "allocate", Some(request)).await?;
                        saved = true;
                        tokens.set_text("");
                    }
                    let data = call(&project, "report", None).await?;
                    let report: Report = serde_json::from_str(&data.to_string())
                        .map_err(|error| error.to_string())?;
                    let selected = picker.active_id();
                    picker.remove_all();
                    for route in &report.routes {
                        let key = format!("{}/{}", route.service, route.route);
                        let tier = t(lang, &format!("api-budget-route-{}", route.route));
                        picker.append(Some(&key), &format!("{} · {tier}", route.service));
                    }
                    let loaded = tf(
                        lang,
                        "api-budget-updated",
                        &[
                            ("project", &report.project_id),
                            ("time", &date(report.as_of)),
                        ],
                    );
                    *snapshot.borrow_mut() = Some((data, report));
                    if !selected.is_some_and(|id| picker.set_active_id(Some(&id))) {
                        picker.set_active(Some(0));
                    }
                    update(&picker);
                    Ok::<_, String>(loaded)
                }
                .await;
                let message = result.unwrap_or_else(|error| {
                    if saved {
                        format!("{} {error}", t(lang, "api-budget-added"))
                    } else {
                        error
                    }
                });
                status.set_text(&message);
                content.set_sensitive(true);
            });
        }
    };
    {
        let run = run.clone();
        refresh.connect_clicked(move |_| run(None));
    }
    {
        let (picker, snapshot, status) = (picker.clone(), snapshot.clone(), status.clone());
        let tokens = tokens.downgrade();
        let expiry = expiry.downgrade();
        let run = run.clone();
        allocate.connect_clicked(move |_| {
            let (Some(tokens), Some(expiry)) = (tokens.upgrade(), expiry.upgrade()) else { return };
            let Some(amount) = tokens.text().trim().parse::<i64>().ok().filter(|n| *n > 0) else {
                status.set_text(&t(lang, "api-budget-bad-amount"));
                return;
            };
            let expiry = expiry.text();
            let expiry = expiry.trim();
            let expires_at = if expiry.is_empty() {
                None
            } else if let Ok(date) = glib::DateTime::from_iso8601(&format!("{expiry}T00:00:00Z"), None) {
                Some(date.to_unix())
            } else {
                status.set_text(&t(lang, "api-budget-bad-expiry"));
                return;
            };
            let target = snapshot.borrow().as_ref().and_then(|(_, report)| {
                let route = report.routes.get(picker.active()? as usize)?;
                route.can_allocate().then(|| (report.project_id.clone(), route.service.clone()))
            });
            if let Some((project_id, service)) = target {
                run(Some(json!({"project_id": project_id, "service": service, "tokens": amount, "expires_at": expires_at})));
            }
        });
    }
    let parent = window.downgrade();
    let status_for_export = status.clone();
    export_button.connect_clicked(move |_| {
        if let (Some(parent), Some((report, _))) = (parent.upgrade(), snapshot.borrow().as_ref()) {
            export(&parent, lang, report, &status_for_export);
        }
    });
    window.present();
    run(None);
    window
}
