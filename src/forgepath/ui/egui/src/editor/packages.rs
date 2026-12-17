use std::ffi::OsStr;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::thread;

use eframe::egui;
use serde::Deserialize;
use serde_json::Value;

#[derive(Default)]
pub(super) struct PackageView {
    path: Option<PathBuf>,
    pending: Option<Receiver<Result<Report, String>>>,
    result: Option<Result<Report, String>>,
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
    pub(super) fn show(&mut self, ui: &mut egui::Ui, frame: &eframe::Frame, program: &OsStr) {
        if let Some(pending) = &self.pending {
            let ready = match pending.try_recv() {
                Ok(report) => Some(report),
                Err(TryRecvError::Disconnected) => {
                    Some(Err("Package inspection interrupted".into()))
                }
                Err(TryRecvError::Empty) => None,
            };
            if let Some(result) = ready {
                self.result = Some(result);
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
                    self.start(ui.ctx(), program, path);
                }
            }
            if ui
                .add_enabled(idle && self.path.is_some(), egui::Button::new("Run again"))
                .clicked()
                && let Some(path) = self.path.clone()
            {
                self.start(ui.ctx(), program, path);
            }
        });
        if let Some(path) = &self.path {
            ui.label(path.display().to_string());
        }
        if self.pending.is_some() {
            ui.horizontal(|ui| {
                ui.spinner();
                ui.label("Inspecting and testing package…");
            });
        }
        egui::ScrollArea::vertical().show(ui, |ui| match &self.result {
            Some(Ok(report)) => report.show(ui),
            Some(Err(error)) => {
                ui.label(format!("Could not inspect package: {error}"));
            }
            None => {}
        });
    }

    fn start(&mut self, ctx: &egui::Context, program: &OsStr, path: PathBuf) {
        self.path = Some(path.clone());
        self.result = None;
        let (send, receive) = mpsc::channel();
        self.pending = Some(receive);
        let ctx = ctx.clone();
        let program = program.to_os_string();
        thread::spawn(move || {
            let _ = send.send(inspect(&program, &path));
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
    let output = Command::new(program)
        .args(["providers", "package-view", "--json", "--"])
        .arg(path)
        .output()
        .map_err(|error| format!("Could not start Forgepath: {error}"))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!(
            "Forgepath exited with {}: {}",
            output.status,
            stderr.trim()
        ));
    }
    serde_json::from_slice(&output.stdout)
        .map_err(|error| format!("Invalid Forgepath package report: {error}"))
}
