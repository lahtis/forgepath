use std::ffi::OsStr;
use std::rc::Rc;

use gtk4::{glib, prelude::*};
use serde::Deserialize;
use serde_json::{json, Value};

use crate::{
    i18n::{t, Lang},
    services::{
        router_graph::SimInput,
        runner::{forgepath_json, forgepath_json_args},
    },
};

#[derive(Deserialize)]
struct RunList {
    runs: Vec<RunSummary>,
}

#[derive(Deserialize)]
struct RunSummary {
    id: i64,
    created: String,
    label: String,
    events: usize,
}

pub fn controls(
    lang: Lang,
    reference: &str,
    read_rules: impl Fn() -> Result<toml::Value, String> + 'static,
    read_input: impl Fn() -> Result<SimInput, String> + 'static,
) -> gtk4::Box {
    let controls = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    let picker = crate::ui::combo_box_text();
    picker.set_hexpand(true);
    picker.update_property(&[gtk4::accessible::Property::Label(&t(
        lang,
        "ui-archive-title",
    ))]);
    let status = gtk4::Label::builder()
        .selectable(true)
        .wrap(true)
        .xalign(0.0)
        .build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    let read_rules = Rc::new(read_rules);
    let read_input = Rc::new(read_input);
    let reference = std::path::Path::new(reference)
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or(reference);
    for (action, key) in [
        ("list", "ui-archive-refresh"),
        ("record", "ui-archive-record"),
        ("replay", "ui-archive-replay"),
        ("compare", "ui-archive-compare"),
    ] {
        let button = gtk4::Button::with_label(&t(lang, key));
        let weak_actions = actions.downgrade();
        let picker = picker.clone();
        let status = status.clone();
        let reference = reference.to_owned();
        let (read_rules, read_input) = (read_rules.clone(), read_input.clone());
        if matches!(action, "replay" | "compare") {
            button.set_sensitive(false);
            let button = button.downgrade();
            picker.connect_changed(move |picker| {
                if let Some(button) = button.upgrade() {
                    button.set_sensitive(picker.active_id().is_some());
                }
            });
        }
        button.connect_clicked(move |button| {
            let Some(actions) = weak_actions.upgrade() else { return };
            let id = picker.active_id().and_then(|id| id.parse::<i64>().ok());
            let request = match action {
                "record" | "compare" => {
                    let rules = match read_rules() {
                        Ok(rules) => rules,
                        Err(error) => { status.set_text(&error); return; }
                    };
                    if action == "record" {
                        let input = match read_input() {
                            Ok(input) => input,
                            Err(error) => { status.set_text(&error); return; }
                        };
                        json!({"action": action, "label": reference, "rules": rules, "events": [{"input": input}]})
                    } else {
                        json!({"action": action, "id": id, "rules": rules})
                    }
                }
                _ => json!({"action": action, "id": id}),
            };
            let parent = button.root().and_downcast::<gtk4::Window>().map(|window| window.downgrade());
            actions.set_sensitive(false);
            status.set_text(&t(lang, "ui-archive-working"));
            let (picker, status) = (picker.clone(), status.clone());
            glib::MainContext::default().spawn_local(async move {
                let result = execute(lang, action, &request, &picker, parent).await;
                match result {
                    Ok(message) => status.set_text(&message),
                    Err(error) => status.set_text(&error),
                }
                actions.set_sensitive(true);
            });
        });
        actions.append(&button);
    }
    actions.prepend(&picker);
    actions.append(&chain_button(lang, &status));
    controls.append(&actions);
    controls.append(&status);
    controls
}

async fn execute(
    lang: Lang,
    action: &str,
    request: &Value,
    picker: &gtk4::ComboBoxText,
    parent: Option<glib::WeakRef<gtk4::Window>>,
) -> Result<String, String> {
    let result: Value = forgepath_json("errors", "archive", request).await?;
    if matches!(action, "list" | "record") {
        let id = result.get("id").and_then(Value::as_i64);
        let code = result["steps"][0]["actual"]["code"]
            .as_str()
            .map(str::to_owned);

        let cursor = picker.active_id();
        let list: RunList = if action == "list" {
            serde_json::from_value(result).map_err(|error| error.to_string())?
        } else {
            forgepath_json("errors", "archive", &json!({"action": "list"})).await?
        };
        picker.remove_all();
        for run in list.runs {
            picker.append(
                Some(&run.id.to_string()),
                &format!(
                    "#{} · {} · {} ({})",
                    run.id, run.created, run.label, run.events
                ),
            );
        }
        if let Some(id) = id {
            picker.set_active_id(Some(&id.to_string()));
        } else if !picker.set_active_id(cursor.as_deref()) {
            picker.set_active(Some(0));
        }
        return Ok(if let Some(id) = id {
            let code = code.unwrap_or_else(|| t(lang, "ui-router-no-matching-rule"));
            format!("{} #{id} · {code}", t(lang, "ui-archive-recorded"))
        } else {
            String::new()
        });
    }
    if let Some(parent) = parent.and_then(|parent| parent.upgrade()) {
        show_report(&t(lang, "ui-archive-title"), &parent, &result)?;
    }
    Ok(String::new())
}

fn chain_button(lang: Lang, status: &gtk4::Label) -> gtk4::Button {
    let title = t(lang, "ui-archive-chain");
    let button = gtk4::Button::with_label(&title);
    let status = status.clone();
    button.connect_clicked(move |button| {
        let Some(parent) = button.root().and_downcast::<gtk4::Window>() else {
            return;
        };
        let chooser = gtk4::FileChooserDialog::new(
            Some(&title),
            Some(&parent),
            gtk4::FileChooserAction::Open,
            &[
                (&t(lang, "ui-fpp-cancel"), gtk4::ResponseType::Cancel),
                (&title, gtk4::ResponseType::Accept),
            ],
        );
        chooser.set_modal(true);
        let filter = gtk4::FileFilter::new();
        filter.set_name(Some("JSON"));
        filter.add_pattern("*.json");
        chooser.add_filter(&filter);
        let (button, status, parent) = (button.downgrade(), status.clone(), parent.downgrade());
        chooser.connect_response(move |chooser, response| {
            let path = (response == gtk4::ResponseType::Accept)
                .then(|| chooser.file().and_then(|file| file.path()))
                .flatten();
            chooser.close();
            let Some(path) = path else { return };
            let (button, status, parent) = (button.clone(), status.clone(), parent.clone());
            if let Some(button) = button.upgrade() {
                button.set_sensitive(false);
            }
            status.set_text(&t(lang, "ui-archive-working"));
            glib::MainContext::default().spawn_local(async move {
                let args = [
                    OsStr::new("errors"),
                    OsStr::new("chain"),
                    OsStr::new("--"),
                    path.as_os_str(),
                ];
                let report: Result<Value, _> = forgepath_json_args(&args, None).await;
                if let Some(parent) = parent.upgrade() {
                    let result = report.and_then(|report| {
                        show_report(&t(lang, "ui-archive-chain-report"), &parent, &report)
                    });
                    status.set_text(result.err().as_deref().unwrap_or(""));
                }
                if let Some(button) = button.upgrade() {
                    button.set_sensitive(true);
                }
            });
        });
        chooser.show();
    });
    button
}

fn show_report(title: &str, parent: &gtk4::Window, result: &Value) -> Result<(), String> {
    let text = serde_json::to_string_pretty(result).map_err(|error| error.to_string())?;
    let view = gtk4::TextView::builder()
        .editable(false)
        .monospace(true)
        .wrap_mode(gtk4::WrapMode::WordChar)
        .build();
    view.buffer().set_text(&text);
    let window = gtk4::Window::builder()
        .title(title)
        .default_width(700)
        .default_height(530)
        .transient_for(parent)
        .destroy_with_parent(true)
        .child(&gtk4::ScrolledWindow::builder().child(&view).build())
        .build();
    window.present();
    Ok(())
}
