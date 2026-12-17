use std::ffi::OsStr;
use std::path::{Path, PathBuf};
use std::rc::Rc;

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

#[derive(Clone)]
pub(crate) struct PackageSource {
    pub(crate) path: PathBuf,
    revision: String,
}

#[derive(Deserialize)]
struct EditablePackage {
    revision: String,
}

type ImportPolicy = Rc<dyn Fn(Option<&gtk4::Window>, toml::Value, PackageSource)>;

fn choose_package(
    lang: Lang,
    parent: Option<&gtk4::Window>,
    save_as: Option<&str>,
    selected: impl Fn(PathBuf) + 'static,
) {
    let (key, action) = if save_as.is_some() {
        ("ui-fpp-export", gtk4::FileChooserAction::Save)
    } else {
        ("ui-fpp-open", gtk4::FileChooserAction::Open)
    };
    let title = t(lang, key);
    let chooser = gtk4::FileChooserDialog::new(
        Some(&title),
        parent,
        action,
        &[
            (&t(lang, "ui-fpp-cancel"), gtk4::ResponseType::Cancel),
            (&title, gtk4::ResponseType::Accept),
        ],
    );
    let filter = gtk4::FileFilter::new();
    filter.set_name(Some(&t(lang, "ui-fpp-files")));
    filter.add_pattern("*.fpp");
    chooser.add_filter(&filter);
    if let Some(name) = save_as {
        chooser.set_current_name(name);
    }
    chooser.set_modal(true);
    chooser.connect_response(move |chooser, response| {
        let path = (response == gtk4::ResponseType::Accept)
            .then(|| chooser.file().and_then(|file| file.path()))
            .flatten();
        chooser.close();
        if let Some(path) = path {
            selected(path);
        }
    });
    chooser.present();
}

pub(crate) fn button(
    lang: Lang,
    import_policy: impl Fn(Option<&gtk4::Window>, toml::Value, PackageSource) + 'static,
) -> gtk4::Button {
    let button = gtk4::Button::with_label(&t(lang, "ui-fpp-open"));
    let import_policy: ImportPolicy = Rc::new(import_policy);
    button.connect_clicked(move |button| {
        let parent = button.root().and_downcast::<gtk4::Window>();
        let report_parent = parent.clone();
        let import_policy = import_policy.clone();
        choose_package(lang, parent.as_ref(), None, move |path| {
            show_report(lang, report_parent.as_ref(), path, import_policy.clone());
        });
    });
    button
}

pub(crate) async fn import_draft(path: PathBuf) -> Result<(toml::Value, PackageSource), String> {
    let directory = tempfile::tempdir().map_err(|error| error.to_string())?;
    let policy = directory.path().join("policy.toml");
    let args = [
        OsStr::new("providers"),
        OsStr::new("package-edit"),
        OsStr::new("--policy-output"),
        policy.as_os_str(),
        OsStr::new("--"),
        path.as_os_str(),
    ];
    let draft: EditablePackage = forgepath_json_args(&args, None).await?;
    let value = std::fs::read_to_string(policy)
        .map_err(|error| error.to_string())?
        .parse::<toml::Value>()
        .map_err(|error| error.to_string())?;
    Ok((
        value,
        PackageSource {
            path,
            revision: draft.revision,
        },
    ))
}

async fn write_draft(
    source: &PackageSource,
    output: &Path,
    policy_toml: &str,
) -> Result<Report, String> {
    let args = [
        OsStr::new("providers"),
        OsStr::new("package-export"),
        OsStr::new("--"),
        source.path.as_os_str(),
        output.as_os_str(),
    ];
    let request = serde_json::json!({"revision": source.revision, "policy_toml": policy_toml});
    forgepath_json_args(&args, Some(request.to_string())).await
}

pub(crate) fn export_button(
    lang: Lang,
    source: PackageSource,
    status: &gtk4::Label,
    draft: impl Fn() -> Result<String, String> + 'static,
) -> gtk4::Button {
    let button = gtk4::Button::with_label(&t(lang, "ui-fpp-export"));
    let status = status.clone();
    button.connect_clicked(move |button| {
        let policy = match draft() {
            Ok(policy) => policy,
            Err(error) => {
                status.set_text(&error);
                return;
            }
        };
        let parent = button.root().and_downcast::<gtk4::Window>();
        let button = button.clone();
        let status = status.clone();
        let source = source.clone();
        choose_package(lang, parent.as_ref(), Some("edited.fpp"), move |output| {
            button.set_sensitive(false);
            status.set_text(&t(lang, "ui-fpp-exporting"));
            let (button, status, source, policy) = (
                button.clone(),
                status.clone(),
                source.clone(),
                policy.clone(),
            );
            glib::MainContext::default().spawn_local(async move {
                match write_draft(&source, &output, &policy).await {
                    Ok(report) => {
                        let path = output.display().to_string();
                        status.set_text(&format!("{path}\n{}", outcome(lang, &report.tests)));
                    }
                    Err(error) => status.set_text(&error),
                }
                button.set_sensitive(true);
            });
        });
    });
    button
}

fn show_report(
    lang: Lang,
    parent: Option<&gtk4::Window>,
    path: PathBuf,
    import_policy: ImportPolicy,
) {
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
        if report.validation.ok {
            let import = gtk4::Button::with_label(&t(lang, "ui-fpp-import"));
            let feedback = gtk4::Label::builder()
                .wrap(true)
                .selectable(true)
                .xalign(0.0)
                .build();
            feedback.set_accessible_role(gtk4::AccessibleRole::Status);
            content.prepend(&feedback);
            content.prepend(&import);
            let parent = window.transient_for().map(|parent| parent.downgrade());
            let window = window.downgrade();
            import.connect_clicked(move |button| {
                button.set_sensitive(false);
                feedback.set_text(&t(lang, "ui-fpp-loading"));
                let (button, feedback, path, window, parent, import_policy) = (
                    button.clone(),
                    feedback.clone(),
                    path.clone(),
                    window.clone(),
                    parent.clone(),
                    import_policy.clone(),
                );
                glib::MainContext::default().spawn_local(async move {
                    let result = import_draft(path).await;
                    let Some(window) = window.upgrade().filter(|window| window.is_visible()) else {
                        return;
                    };
                    match result {
                        Ok((value, source)) => {
                            window.close();
                            import_policy(
                                parent.and_then(|parent| parent.upgrade()).as_ref(),
                                value,
                                source,
                            );
                        }
                        Err(error) => {
                            feedback.set_text(&error);
                            button.set_sensitive(true);
                        }
                    }
                });
            });
        }
    });
}
