use std::ffi::OsStr;
use std::process::Command;
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::thread;

use eframe::egui;
use serde::Deserialize;
use serde_json::{Value, json};

use crate::simulation::{Case, simulation_input};

use super::packages::run_json;

#[derive(Default)]
pub(super) struct ArchiveView {
    runs: Vec<RunSummary>,
    selected: Option<i64>,
    pending: Option<Receiver<Result<Reply, String>>>,
    report: Option<String>,
    message: String,
}

struct Reply {
    runs: Option<Vec<RunSummary>>,
    selected: Option<i64>,
    report: Option<String>,
}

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

impl ArchiveView {
    pub(super) fn refresh(&mut self, ctx: &egui::Context, program: &OsStr) {
        if self.pending.is_none() {
            self.start(ctx, program, json!({"action": "list"}));
        }
    }

    pub(super) fn show(
        &mut self,
        ui: &mut egui::Ui,
        program: &OsStr,
        policy: &str,
        case: &Case,
        label: &str,
    ) {
        self.poll();
        let idle = self.pending.is_none();
        if ui
            .add_enabled(idle, egui::Button::new("Refresh archive"))
            .clicked()
        {
            self.refresh(ui.ctx(), program);
        }
        let current = self.runs.iter().find(|run| Some(run.id) == self.selected);
        let selected_text =
            current.map_or_else(|| "Select an archived run".into(), RunSummary::label);
        egui::ComboBox::from_id_salt("archive-run")
            .selected_text(selected_text)
            .show_ui(ui, |ui| {
                for run in &self.runs {
                    if ui
                        .selectable_value(&mut self.selected, Some(run.id), run.label())
                        .changed()
                    {
                        self.report = None;
                    }
                }
            });
        ui.horizontal_wrapped(|ui| {
            if ui.add_enabled(idle, egui::Button::new("Simulate and archive")).clicked() {
                let request = parse_policy(policy).and_then(|rules| {
                    let input = simulation_input(case)?;
                    Ok(json!({"action": "record", "label": label, "rules": rules, "events": [{"input": input}]}))
                });
                match request {
                    Ok(request) => self.start(ui.ctx(), program, request),
                    Err(error) => self.message = error,
                }
            }
            if ui.add_enabled(idle && self.selected.is_some(), egui::Button::new("Replay")).clicked() {
                self.start(ui.ctx(), program, json!({"action": "replay", "id": self.selected}));
            }
            if ui.add_enabled(idle && self.selected.is_some(), egui::Button::new("Compare with current")).clicked() {
                match parse_policy(policy) {
                    Ok(rules) => self.start(
                        ui.ctx(), program, json!({"action": "compare", "id": self.selected, "rules": rules}),
                    ),
                    Err(error) => self.message = error,
                }
            }
        });
        if !self.message.is_empty() {
            ui.label(&self.message);
        }
        if let Some(report) = &self.report {
            egui::ScrollArea::vertical().show(ui, |ui| {
                ui.monospace(report);
            });
        }
    }

    fn poll(&mut self) {
        let Some(pending) = &self.pending else { return };
        let result = match pending.try_recv() {
            Ok(result) => result,
            Err(TryRecvError::Disconnected) => Err("Archive operation interrupted".into()),
            Err(TryRecvError::Empty) => return,
        };
        self.pending = None;
        match result {
            Ok(reply) => {
                if let Some(runs) = reply.runs {
                    self.runs = runs;
                    let previous = reply.selected.or(self.selected);
                    self.selected = previous
                        .filter(|id| self.runs.iter().any(|run| run.id == *id))
                        .or_else(|| self.runs.first().map(|run| run.id));
                }
                if let Some(report) = reply.report {
                    self.report = Some(report);
                }
                self.message.clear();
            }
            Err(error) => self.message = error,
        }
    }

    fn start(&mut self, ctx: &egui::Context, program: &OsStr, request: Value) {
        let (send, receive) = mpsc::channel();
        self.pending = Some(receive);
        self.report = None;
        self.message = "Working with simulation archive…".into();
        let ctx = ctx.clone();
        let program = program.to_os_string();
        thread::spawn(move || {
            let _ = send.send(execute(&program, request));
            ctx.request_repaint();
        });
    }
}

impl RunSummary {
    fn label(&self) -> String {
        format!(
            "#{} · {} · {} ({})",
            self.id, self.created, self.label, self.events
        )
    }
}

fn parse_policy(source: &str) -> Result<toml::Value, String> {
    source
        .parse::<toml::Value>()
        .map_err(|error| error.to_string())
}

fn request_archive<T: serde::de::DeserializeOwned>(
    program: &OsStr,
    request: Value,
) -> Result<T, String> {
    let mut command = Command::new(program);
    command.args(["errors", "archive"]);
    run_json(command, Some(request.to_string()))
}

fn execute(program: &OsStr, request: Value) -> Result<Reply, String> {
    let action = request["action"].as_str().unwrap_or_default().to_owned();
    if action == "list" {
        let list: RunList = request_archive(program, request)?;
        return Ok(Reply {
            runs: Some(list.runs),
            selected: None,
            report: None,
        });
    }
    let report: Value = request_archive(program, request)?;
    let selected = report["id"].as_i64();
    let runs = if action == "record" {
        let list: RunList = request_archive(program, json!({"action": "list"}))?;
        Some(list.runs)
    } else {
        None
    };
    Ok(Reply {
        runs,
        selected,
        report: Some(serde_json::to_string_pretty(&report).map_err(|error| error.to_string())?),
    })
}
