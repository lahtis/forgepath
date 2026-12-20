use gtk4::prelude::*;
use serde_json::Value;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

use crate::i18n::{self, Lang};

fn artifact(parent: &gtk4::Window, title: &str, text: &str) {
    let view = gtk4::TextView::builder()
        .editable(false)
        .monospace(true)
        .build();
    view.buffer().set_text(text);
    let scroller = gtk4::ScrolledWindow::builder().child(&view).build();
    gtk4::Window::builder()
        .title(title)
        .transient_for(parent)
        .default_width(850)
        .default_height(550)
        .child(&scroller)
        .build()
        .present();
}

fn field<'a>(value: &'a Value, key: &str) -> &'a str {
    value[key].as_str().unwrap_or("")
}

fn label(text: &str) -> gtk4::Label {
    gtk4::Label::builder()
        .label(text)
        .xalign(0.0)
        .wrap(true)
        .selectable(true)
        .build()
}

fn add_attempt(models: &mut Vec<Value>, data: &Value) {
    let same_attempt = models.last().is_some_and(|previous| {
        field(previous, "status") == "started"
            && matches!(field(data, "status"), "success" | "error" | "failover")
            && ["role", "provider", "model"]
                .iter()
                .all(|key| previous[*key] == data[*key])
    });
    if same_attempt {
        models.pop();
    }
    models.push(data.clone());
}

fn attempt_label(index: usize, model: &Value, lang: Lang) -> String {
    let status = match field(model, "status") {
        "started" => "history-model-started",
        "success" => "history-model-success",
        "failover" => "history-model-error",
        "error" => "history-model-error",
        "cooldown" | "cooldown_skip" => "history-model-cooldown",
        "rate_limit" => "history-model-rate-limit",
        "missing_key" => "history-model-missing-key",
        "excluded" => "history-model-excluded",
        "context_skip" => "history-model-context-skip",
        "api_budget_skip" => "history-model-api-budget-skip",
        _ => "history-pending",
    };
    let mut line = format!(
        "{}. {} · {} / {} · {}",
        index + 1,
        field(model, "role"),
        field(model, "provider"),
        field(model, "model"),
        i18n::t(lang, status)
    );
    if let (Some(window), Some(reserve)) = (
        model["context_window"].as_u64(),
        model["response_reserve"].as_u64(),
    ) {
        line.push_str(&format!(
            " · {}",
            i18n::tf(
                lang,
                "history-model-context-budget",
                &[
                    ("window", &window.to_string()),
                    ("reserve", &reserve.to_string()),
                ]
            )
        ));
    }
    if let Some(input) = model["input_limit"].as_u64().or_else(|| {
        Some(model["context_window"].as_u64()?.saturating_sub(model["response_reserve"].as_u64()?))
    }) {
        line.push_str(&format!(" · {}", i18n::tf(lang, "history-model-input-budget", &[("tokens", &input.to_string())])));
    }
    for (field, label) in [
        ("context_window_source", "history-model-window-source"),
        ("response_reserve_source", "history-model-reserve-source"),
    ] {
        if let Some(source) = model[field].as_str() {
            let key = match source {
                "gtk4_override" => "history-budget-source-gtk4",
                "model_setting" => "history-budget-source-model",
                "local_engine" => "history-budget-source-local",
                "model_role_override" => "history-budget-source-model-role",
                "role_default" => "history-budget-source-role",
                "service_default" | "provider_default" => "history-budget-source-provider",
                _ => "history-budget-source-auto",
            };
            let source = i18n::t(lang, key);
            line.push_str(&format!(" · {}", i18n::tf(lang, label, &[("source", &source)])));
        }
    }
    if let Some(tokens) = model["estimated_input_tokens"].as_u64() {
        line.push_str(&format!(
            " · {}",
            i18n::tf(
                lang,
                "history-model-estimated-input",
                &[("tokens", &tokens.to_string())],
            )
        ));
    }
    if let Some(trimmed) = model["trimmed_context"].as_object() {
        for (section, key) in [
            ("repo_map", "history-trimmed-map"),
            ("repo_evidence", "history-trimmed-evidence"),
            ("file_context", "history-trimmed-files"),
        ] {
            if let Some(lines) = trimmed
                .get(section)
                .and_then(Value::as_u64)
                .filter(|lines| *lines > 0)
            {
                line.push_str(&format!(
                    " · {}",
                    i18n::tf(lang, key, &[("lines", &lines.to_string())])
                ));
            }
        }
        if trimmed.is_empty() {
            line.push_str(&format!(" · {}", i18n::t(lang, "history-trimmed-none")));
        }
    }
    if let Some(tags) = model["node_tags"].as_array() {
        for tag in tags.iter().filter_map(Value::as_str) {
            line.push_str(&format!(" · {tag}"));
        }
    }
    if let Some(rpm) = model["node_rpm_limit"].as_u64() {
        line.push_str(&format!(
            " · {}",
            i18n::tf(lang, "history-model-node-rpm", &[("rpm", &rpm.to_string())])
        ));
    }
    if let Some(remaining) = model["node_rpm_remaining"].as_u64() {
        line.push_str(&format!(
            " · {}",
            i18n::tf(
                lang,
                "history-model-node-rpm-remaining",
                &[("count", &remaining.to_string())],
            )
        ));
    }
    if let Some(next) = model["node_rpm_next_at"].as_f64() {
        if let Ok(time) = gtk4::glib::DateTime::from_unix_local(next.ceil() as i64)
            .and_then(|date| date.format("%Y-%m-%d %H:%M:%S"))
        {
            line.push_str(&format!(
                " · {}",
                i18n::tf(
                    lang,
                    "history-model-node-rpm-next",
                    &[("time", time.as_str())],
                )
            ));
        }
    }
    if field(model, "status") == "api_budget_skip" {
        let reason = field(model, "quota_reason");
        let key = reason.replace('_', "-");
        let text = i18n::t(lang, &key);
        line.push_str(&format!(
            " · {} / {} · {text}",
            field(model, "budget_service"), field(model, "budget_route"),
        ));
        if let Some(time) = model["node_next_attempt_at"].as_f64().and_then(|next| {
            gtk4::glib::DateTime::from_unix_local(next.ceil() as i64).ok()
                .and_then(|date| date.format("%Y-%m-%d %H:%M:%S").ok())
        }) {
            line.push_str(&format!(
                " · {}",
                i18n::tf(lang, "api-budget-retry-at", &[("time", time.as_str())]),
            ));
        }
    }
    let reason = match field(model, "quota_reason") {
        "request_quota" => Some("history-quota-requests"),
        "weighted_token_budget" => Some("history-quota-weighted"),
        "shared_quota_cooldown" => Some("history-quota-pool"),
        _ => None,
    };
    if let Some(reason) = reason {
        line.push_str(&format!(" · {}", i18n::t(lang, reason)));
    }
    if let Some(wait) = model["wait_seconds"].as_f64() {
        let seconds = format!("{:.0}", wait.ceil());
        if reason == Some("history-quota-pool") {
            line.push_str(&format!(
                " · {}",
                i18n::tf(lang, "history-cooldown-at-skip", &[("seconds", &seconds)])
            ));
        } else {
            line.push_str(&format!(" · {seconds} s"));
        }
    }
    if field(model, "quota_accounting") == "estimated" {
        line.push_str(&format!(" · {}", i18n::t(lang, "history-quota-uncertain")));
    }
    for key in ["error", "provider_code"] {
        let reason = field(model, key);
        if !reason.is_empty() {
            line.push_str(&format!(" · {reason}"));
        }
    }
    if let Some(code) = model["http_status"].as_u64().filter(|code| *code >= 400) {
        line.push_str(&format!(" · HTTP {code}"));
    }
    line
}

fn cooldown_text(until: f64, now: f64, ending: &str, lang: Lang) -> String {
    if until <= now {
        return i18n::tf(lang, "history-cooldown-ended", &[("time", ending)]);
    }
    let seconds = format!("{:.0}", (until - now).ceil());
    i18n::tf(
        lang,
        "history-cooldown-live",
        &[("seconds", &seconds), ("time", ending)],
    )
}

fn read_cooldown(path: &std::path::Path, scope: &str) -> Option<f64> {
    let conn =
        rusqlite::Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
            .ok()?;
    conn.busy_timeout(std::time::Duration::ZERO).ok()?;
    conn.query_row(
        "SELECT expires FROM quota_cooldowns WHERE scope = ?1",
        [scope],
        |row| row.get::<_, f64>(0),
    )
    .ok()
    .filter(|value| value.is_finite())
}

fn read_rpm_window(
    path: &std::path::Path,
    scope: &str,
    limit: u64,
    now: f64,
) -> Option<(u64, Option<f64>)> {
    let conn =
        rusqlite::Connection::open_with_flags(path, rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY)
            .ok()?;
    conn.busy_timeout(std::time::Duration::ZERO).ok()?;
    let mut statement = conn
        .prepare(
            "SELECT expires FROM quota_reservations
         WHERE scope = ?1 AND kind = 'request' AND period = 60 AND expires > ?2
         ORDER BY expires DESC",
        )
        .ok()?;
    let mut count = 0;
    let mut next = None;
    for expiry in statement
        .query_map(rusqlite::params![scope, now], |row| row.get::<_, f64>(0))
        .ok()?
    {
        let expiry = expiry.ok()?;
        count += 1;
        if count == limit {
            next = Some(expiry);
        }
    }
    let remaining = limit.saturating_sub(count);
    Some((remaining, next))
}

fn rpm_live_row(model: &Value, lang: Lang) -> Option<gtk4::Label> {
    let path = std::path::PathBuf::from(model["node_rpm_db"].as_str()?);
    let scope = model["node_rpm_scope"].as_str()?.to_owned();
    let limit = model["node_rpm_limit"].as_u64()?;
    let row = label("");
    let update = move |row: &gtk4::Label| {
        let now = gtk4::glib::real_time() as f64 / 1_000_000.0;
        let mut text = i18n::t(lang, "history-model-node-rpm-unavailable");
        if let Some((remaining, next)) = read_rpm_window(&path, &scope, limit, now) {
            text = i18n::tf(
                lang,
                "history-model-node-rpm-live",
                &[("count", &remaining.to_string())],
            );
            if let Some(time) = next.and_then(|next| {
                gtk4::glib::DateTime::from_unix_local(next.ceil() as i64)
                    .and_then(|date| date.format("%Y-%m-%d %H:%M:%S"))
                    .ok()
            }) {
                text.push_str(&format!(
                    " · {}",
                    i18n::tf(
                        lang,
                        "history-model-node-rpm-next",
                        &[("time", time.as_str())],
                    )
                ));
            }
        }
        row.set_text(&text);
    };
    update(&row);
    let weak = row.downgrade();
    gtk4::glib::timeout_add_seconds_local(1, move || {
        let Some(row) = weak.upgrade() else {
            return gtk4::glib::ControlFlow::Break;
        };
        if row.is_mapped() {
            update(&row);
        }
        gtk4::glib::ControlFlow::Continue
    });
    Some(row)
}

type RetryPlan = std::rc::Rc<dyn Fn(&str, &str) -> bool>;

fn cooldown_row(model: &Value, lang: Lang, retry: Option<Box<dyn Fn()>>) -> Option<gtk4::Box> {
    let mut until = model["cooldown_until"]
        .as_f64()
        .filter(|value| value.is_finite())?;
    let source = model["cooldown_db"]
        .as_str()
        .zip(model["cooldown_scope"].as_str())
        .map(|(path, scope)| (std::path::PathBuf::from(path), scope.to_owned()));
    let update = move |row: &gtk4::Label, button: Option<&gtk4::Button>, until: &mut f64| {
        if let Some((path, scope)) = &source {
            if let Some(latest) = read_cooldown(path, scope) {
                *until = latest;
            }
        }
        let now = gtk4::glib::real_time() as f64 / 1_000_000.0;
        if let Some(ending) = gtk4::glib::DateTime::from_unix_local(until.ceil() as i64)
            .ok()
            .and_then(|time| time.format("%Y-%m-%d %H:%M:%S %Z").ok())
        {
            row.set_text(&cooldown_text(*until, now, &ending, lang));
        }
        if let Some(button) = button {
            button.set_sensitive(*until <= now);
        }
        source.is_some() || *until > now
    };
    let row = label("");
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
    content.append(&row);
    let button = retry.map(|retry| {
        let button = gtk4::Button::with_label(&i18n::t(lang, "history-cooldown-retry"));
        button.set_halign(gtk4::Align::Start);
        button.connect_clicked(move |button| {
            if button.is_sensitive() {
                retry();
            }
        });
        content.append(&button);
        button
    });
    if update(&row, button.as_ref(), &mut until) {
        let button = button.as_ref().map(|button| button.downgrade());
        let weak = row.downgrade();
        gtk4::glib::timeout_add_seconds_local(1, move || {
            let Some(row) = weak.upgrade() else {
                return gtk4::glib::ControlFlow::Break;
            };
            let button = button.as_ref().and_then(|button| button.upgrade());
            if update(&row, button.as_ref(), &mut until) {
                gtk4::glib::ControlFlow::Continue
            } else {
                gtk4::glib::ControlFlow::Break
            }
        });
    }
    Some(content)
}

fn refresh(
    list: &gtk4::Box,
    parent: &gtk4::Window,
    project: &str,
    lang: Lang,
    retry_plan: &RetryPlan,
) {
    let mut expanded = BTreeSet::new();
    while let Some(child) = list.first_child() {
        if let Some(run) = child.downcast_ref::<gtk4::Expander>() {
            if run.is_expanded() {
                expanded.extend(run.label().map(|title| title.to_string()));
            }
        }
        list.remove(&child);
    }
    let Some(directory) = dirs::cache_dir().map(|path| path.join("forgepath/ui/gtk4/plan-runs"))
    else {
        return;
    };
    let entries = match fs::read_dir(directory) {
        Ok(entries) => entries,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            list.append(&label(&i18n::t(lang, "history-empty")));
            return;
        }
        Err(error) => {
            list.append(&label(&error.to_string()));
            return;
        }
    };
    let mut files: Vec<_> = entries
        .flatten()
        .filter(|entry| {
            entry.path().extension().is_some_and(|ext| ext == "jsonl")
                && entry.file_type().is_ok_and(|kind| kind.is_file())
        })
        .collect();
    files.sort_by_cached_key(|entry| {
        std::cmp::Reverse(entry.metadata().and_then(|meta| meta.modified()).ok())
    });
    for file in files {
        let Ok(text) = fs::read_to_string(file.path()) else {
            continue;
        };
        let mut rows = text
            .lines()
            .filter_map(|line| serde_json::from_str::<Value>(line).ok());
        let Some(header) = rows.next() else { continue };
        let data = &header["data"];
        if Path::new(field(data, "project")) != Path::new(project) {
            continue;
        }
        let plan = field(data, "plan");
        let title = format!("{plan} · {}", field(data, "run_id"));
        let run = gtk4::Expander::builder()
            .label(&title)
            .expanded(expanded.contains(&title))
            .build();
        let tasks_box = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
        let mut tasks = BTreeMap::<u64, Vec<Value>>::new();
        for row in rows {
            if let Some(task) = row["task"].as_u64() {
                tasks.entry(task).or_default().push(row);
            }
        }
        for (number, rows) in tasks {
            let mut task = String::new();
            let mut outcome = i18n::t(lang, "history-pending");
            let mut models: Vec<Value> = Vec::new();
            let mut routing_stopped = false;
            let mut diff = None;
            let mut tests = None;
            for row in rows {
                let data = &row["data"];
                match field(&row, "event") {
                    "task_started" => task = field(data, "text").to_owned(),
                    "model" => {
                        add_attempt(&mut models, data);
                    }
                    "routing_stopped" => routing_stopped = true,
                    "diff" => diff = data["text"].as_str().map(str::to_owned),
                    "test_result" => {
                        let status = field(data, "status");
                        let key = match status {
                            "passed" => "history-tests-passed",
                            "no_tests" => "history-tests-none",
                            "not_required" => continue,
                            _ => "history-tests-failed",
                        };
                        let summary = i18n::t(lang, key);
                        if status != "passed" {
                            outcome = summary.clone();
                        }
                        tests = Some(format!(
                            "{}\n{}\n{}\n{}",
                            summary,
                            field(data, "stdout"),
                            field(data, "stderr"),
                            field(data, "error")
                        ));
                    }
                    "task_completed" => outcome = i18n::t(lang, "history-completed"),
                    "task_cancelled" => outcome = i18n::t(lang, "history-cancelled"),
                    "task_failed" | "cli_error" | "completion_save_failed" => {
                        outcome = data.as_str().unwrap_or_default().to_owned();
                    }
                    "cli_finished"
                        if data.as_i64().is_some_and(|code| code != 0)
                            && outcome == i18n::t(lang, "history-pending") =>
                    {
                        outcome = format!("{} ({data})", i18n::t(lang, "history-failed"));
                    }
                    _ => {}
                }
            }
            tasks_box.append(&label(&format!("{number}. {task}\n{outcome}")));
            if routing_stopped
                && outcome != i18n::t(lang, "history-cancelled")
                && outcome != i18n::t(lang, "history-completed")
            {
                tasks_box.append(&label(&i18n::t(lang, "history-quota-stopped")));
            }
            if models.is_empty() {
                tasks_box.append(&label(&i18n::t(lang, "history-model-unknown")));
            } else {
                let chain = gtk4::Expander::builder()
                    .label(i18n::t(lang, "history-model-chain"))
                    .expanded(true)
                    .build();
                let attempts = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
                for (index, model) in models.iter().enumerate() {
                    let mut line = attempt_label(index, model, lang);
                    if index > 0 {
                        let previous = &models[index - 1];
                        if field(previous, "status") == "failover"
                            && field(previous, "role") == field(model, "role")
                            && (previous["provider"] != model["provider"]
                                || previous["model"] != model["model"])
                            && matches!(
                                field(model, "status"),
                                "started" | "success" | "error" | "failover"
                            )
                        {
                            line.push_str(&format!(
                                " · {}",
                                i18n::t(lang, "history-model-failover")
                            ));
                        }
                    }
                    attempts.append(&label(&line));
                    if let Some(rpm) = rpm_live_row(model, lang) {
                        attempts.append(&rpm);
                    }
                    let retry = (routing_stopped
                        && outcome != i18n::t(lang, "history-completed")
                        && outcome != i18n::t(lang, "history-cancelled")
                        && field(model, "quota_reason") == "shared_quota_cooldown"
                        && plan.ends_with(".md")
                        && Path::new(plan).file_name().and_then(|name| name.to_str())
                            == Some(plan))
                    .then(|| {
                        let retry_plan = retry_plan.clone();
                        let project = project.to_owned();
                        let plan = plan.to_owned();
                        let window = parent.downgrade();
                        Box::new(move || {
                            if retry_plan(&project, &plan) {
                                if let Some(window) = window.upgrade() {
                                    window.close();
                                }
                            }
                        }) as Box<dyn Fn()>
                    });
                    if let Some(countdown) = cooldown_row(model, lang, retry) {
                        attempts.append(&countdown);
                    }
                }
                chain.set_child(Some(&attempts));
                tasks_box.append(&chain);
            }
            let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
            for (key, text) in [("history-open-diff", diff), ("history-open-tests", tests)] {
                if let Some(text) = text {
                    let title = i18n::t(lang, key);
                    let button = gtk4::Button::with_label(&title);
                    let parent = parent.downgrade();
                    button.connect_clicked(move |_| {
                        if let Some(parent) = parent.upgrade() {
                            artifact(&parent, &title, &text);
                        }
                    });
                    actions.append(&button);
                }
            }
            tasks_box.append(&actions);
        }
        run.set_child(Some(&tasks_box));
        list.append(&run);
    }
    if list.first_child().is_none() {
        list.append(&label(&i18n::t(lang, "history-empty")));
    }
}

pub fn present(parent: &gtk4::Window, project: Option<String>, lang: Lang, retry_plan: RetryPlan) {
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 10);
    content.set_margin_top(12);
    content.set_margin_bottom(12);
    content.set_margin_start(12);
    content.set_margin_end(12);
    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .child(&list)
        .build();
    let window = gtk4::Window::builder()
        .title(i18n::t(lang, "history-title"))
        .transient_for(parent)
        .default_width(750)
        .default_height(550)
        .child(&content)
        .build();
    if let Some(project) = project {
        let refresh_button = gtk4::Button::with_label(&i18n::t(lang, "history-refresh"));
        refresh_button.set_halign(gtk4::Align::Start);
        content.append(&refresh_button);
        refresh(&list, &window, &project, lang, &retry_plan);
        let window_ref = window.downgrade();
        let list_ref = list.downgrade();
        refresh_button.connect_clicked(move |_| {
            if let (Some(window), Some(list)) = (window_ref.upgrade(), list_ref.upgrade()) {
                refresh(&list, &window, &project, lang, &retry_plan);
            }
        });
    } else {
        list.append(&label(&i18n::t(lang, "chat-select-project-first")));
    }
    content.append(&scroller);
    window.present();
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn shows_effective_budget_and_sources_for_context_skip() {
        let row = json!({
            "role": "coder", "provider": "ollama", "model": "small",
            "status": "context_skip", "context_window": 4096,
            "input_limit": 2596, "response_reserve": 1500,
            "context_window_source": "local_engine", "response_reserve_source": "role_default",
        });
        let text = attempt_label(0, &row, Lang::Fi);
        for expected in [
            "Syöte ei mahtunut kontekstiin", "Konteksti-ikkuna 4096 tokenia",
            "Vastausvaraus 1500 tokenia", "Syötebudjetti 2596 tokenia",
            "paikallisen moottorin raja", "roolin oletus",
        ] {
            assert!(text.contains(expected), "{text}");
        }
    }

    #[test]
    fn shows_api_budget_skip_and_retry_time() {
        let row = json!({
            "role": "coder", "provider": "service", "model": "small",
            "status": "api_budget_skip", "budget_service": "service", "budget_route": "free",
            "quota_reason": "api_budget_tokens_exhausted", "node_next_attempt_at": 1800000000,
        });
        let text = attempt_label(0, &row, Lang::Fi);
        for expected in ["API-budjetti esti kutsun", "service / free", "Tokenbudjetti ei riitä", "Mahdollinen uusi yritys"] {
            assert!(text.contains(expected), "{text}");
        }
    }

    #[test]
    fn countdown_is_relative_to_current_time_and_preserves_end() {
        assert!(cooldown_text(1040.0, 1012.0, "12:00:40", Lang::Fi).contains("28"));
        assert!(cooldown_text(1040.0, 1013.0, "12:00:40", Lang::Fi).contains("27"));
        assert!(cooldown_text(1040.0, 1040.0, "12:00:40", Lang::Fi)
            .contains("Mallia voi kokeilla uudelleen"));
    }

    #[test]
    fn shows_same_provider_switch_then_provider_fallback_with_reasons() {
        let mut models = Vec::new();
        for row in [
            json!({"role":"coder","provider":"p1","model":"a","status":"started"}),
            json!({"role":"coder","provider":"p1","model":"a","status":"failover","error":"RATE_LIMIT","http_status":429}),
            json!({"role":"coder","provider":"p1","model":"b","status":"started"}),
            json!({"role":"coder","provider":"p1","model":"b","status":"failover","error":"SERVICE_UNAVAILABLE","http_status":503}),
            json!({"role":"coder","provider":"p2","model":"c","status":"started"}),
            json!({"role":"coder","provider":"p2","model":"c","status":"success"}),
        ] {
            add_attempt(&mut models, &row);
        }
        let labels: Vec<_> = models
            .iter()
            .enumerate()
            .map(|(index, model)| attempt_label(index, model, Lang::Fi))
            .collect();
        assert_eq!(
            labels,
            [
                "1. coder · p1 / a · Epäonnistui · RATE_LIMIT · HTTP 429",
                "2. coder · p1 / b · Epäonnistui · SERVICE_UNAVAILABLE · HTTP 503",
                "3. coder · p2 / c · Onnistui",
            ]
        );
    }
}
