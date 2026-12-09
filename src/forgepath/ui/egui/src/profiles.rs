use std::ffi::OsStr;
use std::process::Command;

use eframe::egui;
use serde::Deserialize;

#[derive(Deserialize)]
struct Report {
    path: String,
    profiles: Vec<Profile>,
}

#[derive(Deserialize)]
struct Profile {
    id: String,
    models: Vec<String>,
    roles: Vec<String>,
    api_mode: String,
    error_policy: String,
    pool_node: bool,
    deployment: String,
}

#[derive(Default)]
pub struct Profiles {
    config_path: String,
    report: Option<Result<Report, String>>,
}

impl Profiles {
    fn load(&self, program: &OsStr) -> Result<Report, String> {
        let mut command = Command::new(program);
        command.args(["errors", "profiles"]);
        let config_path = self.config_path.trim();
        if !config_path.is_empty() {
            command.args(["--config", config_path]);
        } else {
            command.arg("--prefer-global");
        }
        let output = command.output().map_err(|error| error.to_string())?;
        if !output.status.success() {
            return Err(
                "Could not load profiles. Check the configuration and ForgePath CLI version."
                    .into(),
            );
        }
        serde_json::from_slice(&output.stdout).map_err(|error| error.to_string())
    }

    pub fn show(&mut self, ui: &mut egui::Ui, program: &OsStr, provider_id: &mut String) {
        ui.horizontal_wrapped(|ui| {
            ui.add(
                egui::TextEdit::singleline(&mut self.config_path)
                    .hint_text("Config path (global by default)")
                    .desired_width(200.0),
            );
            if ui.button("Refresh").clicked() || self.report.is_none() {
                self.report = Some(self.load(program));
            }
        });
        let Some(report) = &self.report else { return };
        match report {
            Ok(report) => {
                ui.add(egui::Label::new(&report.path).truncate())
                    .on_hover_text(&report.path);
                if report.profiles.is_empty() {
                    ui.label("No providers configured");
                }
                egui::ScrollArea::vertical().show(ui, |ui| {
                    for profile in &report.profiles {
                        ui.separator();
                        ui.horizontal_wrapped(|ui| {
                            ui.strong(&profile.id);
                            if ui.button("Use provider ID").clicked() {
                                provider_id.clone_from(&profile.id);
                            }
                        });
                        ui.label(format!("{} · {}", profile.deployment, profile.api_mode));
                        ui.label(profile.models.join(", "));
                        if profile.pool_node {
                            ui.label("Node pool");
                        } else if profile.roles.is_empty() {
                            ui.label("No enabled role chain");
                        } else {
                            ui.label(format!("Roles: {}", profile.roles.join(", ")));
                        }
                        if !profile.error_policy.is_empty() {
                            ui.label(format!("Error policy: {}", profile.error_policy));
                        }
                    }
                });
            }
            Err(error) => {
                ui.label(error);
            }
        }
    }
}
