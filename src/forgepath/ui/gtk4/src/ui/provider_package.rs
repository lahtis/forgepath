use std::ffi::OsStr;

use gtk4::{glib, prelude::*};
use serde::Deserialize;
use serde_json::Value;

use crate::i18n::{t, Lang};
use crate::services::runner::forgepath_json_args;

#[derive(Deserialize)]
struct Report {
    name: String,
    provider_id: String,
    version: String,
    main_file: String,
    files: Vec<String>,
    validation: Outcome,
    tests: Outcome,
    parser_profile: Value,
}

#[derive(Deserialize)]
struct Outcome {
    ok: bool,
    #[serde(default)]
    skipped: bool,
    #[serde(default)]
    errors: Vec<String>,
    #[serde(default)]
    warnings: Vec<String>,
    #[serde(default)]
    cases: Vec<Value>,
}

fn outcome(lang: Lang, result: &Outcome) -> String {
    let key = if result.skipped {
        "ui-fpp-skipped"
    } else if !result.ok {
        "ui-fpp-failed"
    } else if !result.warnings.is_empty() {
        "ui-fpp-warnings"
    } else {
        "ui-fpp-passed"
    };
    let mut lines = vec![t(lang, key)];
    lines.extend(result.errors.iter().chain(&result.warnings).cloned());
    lines.extend(result.cases.iter().map(json_details));
    lines.join("\n")
}

fn json_details(value: &Value) -> String {
    serde_json::to_string_pretty(value).unwrap_or_else(|_| value.to_string())
}

fn add_section(content: &gtk4::Box, heading: &str, text: &str) {
    let title = gtk4::Label::builder()
        .label(heading)
        .xalign(0.0)
        .css_classes(["heading"])
        .build();
    title.set_accessible_role(gtk4::AccessibleRole::Heading);
    title.update_property(&[gtk4::accessible::Property::Level(2)]);
    let body = gtk4::Label::builder()
        .label(text)
        .wrap(true)
        .wrap_mode(gtk4::pango::WrapMode::WordChar)
        .selectable(true)
        .xalign(0.0)
        .build();
    content.append(&title);
    content.append(&body);
}

pub fn button(lang: Lang) -> gtk4::Button {
    let title = t(lang, "ui-fpp-open");
    let button = gtk4::Button::with_label(&title);
    button.connect_clicked(move |button| {
        let parent = button.root().and_downcast::<gtk4::Window>();
        let chooser = gtk4::FileChooserDialog::new(
            Some(&title),
            parent.as_ref(),
            gtk4::FileChooserAction::Open,
            &[
                (&t(lang, "ui-fpp-cancel"), gtk4::ResponseType::Cancel),
                (&title, gtk4::ResponseType::Accept),
            ],
        );
        let filter = gtk4::FileFilter::new();
        filter.set_name(Some(&t(lang, "ui-fpp-files")));
        filter.add_pattern("*.fpp");
        chooser.add_filter(&filter);
        chooser.set_modal(true);
        chooser.connect_response(move |chooser, response| {
            let parent = chooser.transient_for();
            let path = (response == gtk4::ResponseType::Accept)
                .then(|| chooser.file().and_then(|file| file.path()))
                .flatten();
            chooser.close();
            if let Some(path) = path {
                show_report(lang, parent.as_ref(), path);
            }
        });
        chooser.present();
    });
    button
}

fn show_report(lang: Lang, parent: Option<&gtk4::Window>, path: std::path::PathBuf) {
    let window = gtk4::Window::builder()
        .title(t(lang, "ui-fpp-report"))
        .default_width(620)
        .default_height(520)
        .modal(true)
        .destroy_with_parent(true)
        .build();
    window.set_transient_for(parent);
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 10);
    content.set_margin_top(16);
    content.set_margin_bottom(16);
    content.set_margin_start(16);
    content.set_margin_end(16);
    window.set_child(Some(
        &gtk4::ScrolledWindow::builder().child(&content).build(),
    ));
    let status = gtk4::Label::builder()
        .label(t(lang, "ui-fpp-loading"))
        .selectable(true)
        .wrap(true)
        .xalign(0.0)
        .build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    content.append(&status);
    window.present();
    glib::MainContext::default().spawn_local(async move {
        let args = [
            OsStr::new("providers"),
            OsStr::new("package-view"),
            OsStr::new("--json"),
            OsStr::new("--"),
            path.as_os_str(),
        ];
        let report: Report = match forgepath_json_args(&args, None).await {
            Ok(report) => report,
            Err(error) => {
                status.set_text(&format!("{}\n{error}", t(lang, "ui-fpp-failed")));
                return;
            }
        };
        status.set_text(&format!(
            "{} ({}) {}",
            report.name, report.provider_id, report.version
        ));
        let files = std::iter::once(&report.main_file)
            .chain(
                report
                    .files
                    .iter()
                    .filter(|file| **file != report.main_file),
            )
            .map(String::as_str)
            .collect::<Vec<_>>()
            .join("\n");
        add_section(&content, &t(lang, "ui-fpp-inspection"), &files);
        add_section(
            &content,
            &t(lang, "ui-fpp-validation"),
            &outcome(lang, &report.validation),
        );
        add_section(
            &content,
            &t(lang, "ui-fpp-tests"),
            &outcome(lang, &report.tests),
        );
        add_section(
            &content,
            &t(lang, "ui-fpp-parser"),
            &json_details(&report.parser_profile),
        );
    });
}
