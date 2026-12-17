use std::ffi::OsStr;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::thread;

use eframe::egui;
use serde::Deserialize;
use serde_json::Value;

#[derive(Default)]
pub(super) struct PackageView {
    path: Option<PathBuf>,
    pending: Option<Receiver<Result<PackageResult, String>>>,
    import: Option<EditablePackage>,
    result: Option<Result<Report, String>>,
}

#[derive(Clone)]
pub(super) struct PackageSource {
    pub(super) path: PathBuf,
    revision: String,
}

struct EditablePackage {
    policy_toml: String,
    revision: String,
    report: Report,
}

#[derive(Deserialize)]
struct ImportReport {
    revision: String,
    report: Report,
}

pub(super) struct ImportedDraft {
    pub(super) policy_toml: String,
    pub(super) source: PackageSource,
}

enum PackageResult {
    Report(Report),
    Import(EditablePackage),
}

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
    cases: Vec<TestCase>,
}

#[derive(Deserialize)]
struct TestCase {
    index: usize,
    id: Option<Value>,
    ok: bool,
    expected: Value,
    actual: Value,
}

impl PackageView {
    pub(super) fn show(
        &mut self,
        ui: &mut egui::Ui,
        frame: &eframe::Frame,
        program: &OsStr,
        policy: &str,
        source: Option<&PackageSource>,
        dirty: bool,
    ) -> Option<ImportedDraft> {
        if let Some(pending) = &self.pending {
            let ready = match pending.try_recv() {
                Ok(result) => Some(result),
                Err(TryRecvError::Disconnected) => {
                    Some(Err("Package operation interrupted".into()))
                }
                Err(TryRecvError::Empty) => None,
            };
            if let Some(result) = ready {
                match result {
                    Ok(PackageResult::Import(import)) => self.import = Some(import),
                    Ok(PackageResult::Report(report)) => self.result = Some(Ok(report)),
                    Err(error) => self.result = Some(Err(error)),
                }
                self.pending = None;
            }
        }

        ui.horizontal_wrapped(|ui| {
            let idle = self.pending.is_none();
            if ui
                .add_enabled(idle, egui::Button::new("Open provider package…"))
                .clicked()
            {
                let mut dialog = rfd::FileDialog::new()
                    .set_title("Open provider package")
                    .add_filter("Forgepath provider package", &["fpp"])
                    .set_parent(frame);
                if let Some(directory) = self.path.as_deref().and_then(Path::parent) {
                    dialog = dialog.set_directory(directory);
                }
                if let Some(path) = dialog.pick_file() {
                    let runner = program.to_os_string();
                    let package = path.clone();
                    self.start(ui.ctx(), path, move || {
                        inspect(&runner, &package).map(PackageResult::Report)
                    });
                }
            }
            if ui
                .add_enabled(idle && self.path.is_some(), egui::Button::new("Run again"))
                .clicked()
                && let Some(path) = self.path.clone()
            {
                let runner = program.to_os_string();
                let package = path.clone();
                self.start(ui.ctx(), path, move || {
                    inspect(&runner, &package).map(PackageResult::Report)
                });
            }
            if ui
                .add_enabled(
                    idle && self
                        .result
                        .as_ref()
                        .and_then(|result| result.as_ref().ok())
                        .is_some_and(|report| report.validation.ok),
                    egui::Button::new("Import rules…"),
                )
                .clicked()
                && let Some(path) = self.path.clone()
            {
                let runner = program.to_os_string();
                let package = path.clone();
                self.start(ui.ctx(), path, move || {
                    import(&runner, &package).map(PackageResult::Import)
                });
            }
            if ui
                .add_enabled(
                    idle && source.is_some(),
                    egui::Button::new("Export edited package…"),
                )
                .clicked()
                && let Some(source) = source
                && let Some(path) = rfd::FileDialog::new()
                    .set_title("Export provider package")
                    .add_filter("Forgepath provider package", &["fpp"])
                    .set_file_name("edited.fpp")
                    .set_parent(frame)
                    .save_file()
            {
                let runner = program.to_os_string();
                let output = path.clone();
                let (source, policy) = (source.clone(), policy.to_owned());
                self.start(ui.ctx(), path, move || {
                    export(&runner, &source, &output, &policy).map(PackageResult::Report)
                });
            }
        });
        if let Some(path) = &self.path {
            ui.label(path.display().to_string());
        }
        if self.pending.is_some() {
            ui.horizontal(|ui| {
                ui.spinner();
                ui.label("Working on provider package…");
            });
        }
        if self.import.is_some() {
            if dirty {
                ui.label("The current draft has unsaved changes.");
            }
            let mut accept = false;
            let mut cancel = false;
            ui.horizontal_wrapped(|ui| {
                accept = ui
                    .button(if dirty {
                        "Discard draft and import rules"
                    } else {
                        "Open rules in editor"
                    })
                    .clicked();
                cancel = ui.button("Cancel import").clicked();
            });
            if (accept || cancel)
                && let (Some(import), Some(path)) = (self.import.take(), self.path.clone())
            {
                self.result = Some(Ok(import.report));
                if accept {
                    return Some(ImportedDraft {
                        policy_toml: import.policy_toml,
                        source: PackageSource {
                            path,
                            revision: import.revision,
                        },
                    });
                }
            }
        }
        egui::ScrollArea::vertical().show(ui, |ui| {
            let result = self
                .import
                .as_ref()
                .map(|import| Ok(&import.report))
                .or_else(|| self.result.as_ref().map(Result::as_ref));
            match result {
                Some(Ok(report)) => report.show(ui),
                Some(Err(error)) => {
                    ui.label(format!("Package operation failed: {error}"));
                }
                None => {}
            }
        });
        None
    }

    fn start(
        &mut self,
        ctx: &egui::Context,
        path: PathBuf,
        run: impl FnOnce() -> Result<PackageResult, String> + Send + 'static,
    ) {
        self.path = Some(path);
        self.result = None;
        self.import = None;
        let (send, receive) = mpsc::channel();
        self.pending = Some(receive);
        let ctx = ctx.clone();
        thread::spawn(move || {
            let _ = send.send(run());
            ctx.request_repaint();
        });
    }
}

impl Report {
    fn show(&self, ui: &mut egui::Ui) {
        ui.heading(format!(
            "{} ({}) {}",
            self.name, self.provider_id, self.version
        ));
        ui.collapsing("Package files", |ui| {
            ui.label(format!("Main file: {}", self.main_file));
            for file in &self.files {
                ui.label(file);
            }
        });
        self.validation.show(ui, "Validation");
        self.tests.show(ui, "Package tests");
        ui.collapsing("Parser profile", |ui| {
            ui.monospace(json_details(&self.parser_profile));
        });
    }
}

impl Outcome {
    fn show(&self, ui: &mut egui::Ui, label: &str) {
        let status = if self.skipped {
            "Skipped because validation failed"
        } else if !self.ok {
            "Failed"
        } else if !self.warnings.is_empty() {
            "Completed with warnings"
        } else {
            "Passed"
        };
        egui::CollapsingHeader::new(format!("{label} · {status}"))
            .id_salt(label)
            .default_open(true)
            .show(ui, |ui| {
                for issue in self.errors.iter().chain(&self.warnings) {
                    ui.label(issue);
                }
                for case in &self.cases {
                    let name = case
                        .id
                        .as_ref()
                        .and_then(Value::as_str)
                        .unwrap_or("Unnamed");
                    let status = if case.ok { "Passed" } else { "Failed" };
                    egui::CollapsingHeader::new(format!("{}. {name} · {status}", case.index))
                        .id_salt(case.index)
                        .show(ui, |ui| {
                            ui.label("Expected");
                            ui.monospace(json_details(&case.expected));
                            ui.label("Actual");
                            ui.monospace(json_details(&case.actual));
                        });
                }
            });
    }
}

fn json_details(value: &Value) -> String {
    serde_json::to_string_pretty(value).unwrap_or_else(|_| value.to_string())
}

fn inspect(program: &OsStr, path: &Path) -> Result<Report, String> {
    let mut command = Command::new(program);
    command
        .args(["providers", "package-view", "--json", "--"])
        .arg(path);
    run_json(command, None)
}

fn import(program: &OsStr, path: &Path) -> Result<EditablePackage, String> {
    let directory = tempfile::tempdir().map_err(|error| error.to_string())?;
    let policy = directory.path().join("policy.toml");
    let mut command = Command::new(program);
    command
        .args(["providers", "package-edit", "--policy-output"])
        .arg(&policy)
        .arg("--")
        .arg(path);
    let response: ImportReport = run_json(command, None)?;
    let policy_toml = std::fs::read_to_string(policy).map_err(|error| error.to_string())?;
    Ok(EditablePackage {
        policy_toml,
        revision: response.revision,
        report: response.report,
    })
}

fn export(
    program: &OsStr,
    source: &PackageSource,
    output: &Path,
    policy_toml: &str,
) -> Result<Report, String> {
    let mut command = Command::new(program);
    command
        .args(["providers", "package-export", "--"])
        .arg(&source.path)
        .arg(output);
    let request = serde_json::json!({"revision": source.revision, "policy_toml": policy_toml});
    run_json(command, Some(request.to_string()))
}

pub(super) fn run_json<T: serde::de::DeserializeOwned>(
    mut command: Command,
    input: Option<String>,
) -> Result<T, String> {
    let mut child = command
        .stdin(if input.is_some() {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("Could not start Forgepath: {error}"))?;
    let sent = match (input, child.stdin.take()) {
        (Some(input), Some(mut stdin)) => stdin.write_all(input.as_bytes()),
        _ => Ok(()),
    };
    let output = child
        .wait_with_output()
        .map_err(|error| error.to_string())?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!(
            "Forgepath exited with {}: {}",
            output.status,
            stderr.trim()
        ));
    }
    sent.map_err(|error| error.to_string())?;
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("Invalid Forgepath package response: {error}"))
}
