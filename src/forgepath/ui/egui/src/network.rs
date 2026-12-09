use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom};
use std::path::Path;
use std::time::{Duration, Instant};

use eframe::egui;
use serde::Deserialize;

const PATH_DURATION_SECONDS: f32 = 1.8;
const REFRESH_INTERVAL: Duration = Duration::from_secs(1);
const TRACE_WINDOW_BYTES: u64 = 64 * 1024;

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Live,
    Simulation,
    None,
}

impl Mode {
    fn label(self) -> &'static str {
        match self {
            Self::Live => "Live",
            Self::Simulation => "Simulation",
            Self::None => "None",
        }
    }
}

pub struct Network {
    pub enabled: bool,
    pub mode: Mode,
    path: String,
    simulation_speed: f32,
    playback: Option<(Instant, f32)>,
    next_refresh: Option<Instant>,
    live: Option<Result<Option<CallRecord>, io::Error>>,
}

impl Default for Network {
    fn default() -> Self {
        Self {
            enabled: true,
            mode: Mode::Simulation,
            path: std::env::var("FORGEPATH_TRACE_FILE").unwrap_or_default(),
            simulation_speed: 1.0,
            playback: None,
            next_refresh: None,
            live: None,
        }
    }
}

impl Network {
    pub fn simulates(&self) -> bool {
        self.enabled && self.mode == Mode::Simulation
    }

    pub fn replay_path(&mut self) {
        if self.simulates() {
            self.playback = Some((Instant::now(), 0.0));
        }
    }

    pub fn animation_progress(&mut self, ctx: &egui::Context) -> Option<f32> {
        if !self.simulates() {
            self.playback = None;
            return None;
        }
        let (previous, progress) = self.playback.as_mut()?;
        let now = Instant::now();
        *progress = (*progress
            + now.duration_since(*previous).as_secs_f32() * self.simulation_speed
                / PATH_DURATION_SECONDS)
            .min(1.0);
        *previous = now;
        if *progress < 1.0 {
            ctx.request_repaint();
        }
        Some(*progress)
    }

    pub fn has_live_data(&self) -> bool {
        self.enabled && self.mode == Mode::Live && matches!(self.live, Some(Ok(Some(_))))
    }

    pub fn update(&mut self, ctx: &egui::Context) {
        if !self.enabled || self.mode != Mode::Live || self.path.trim().is_empty() {
            self.next_refresh = None;
            self.live = None;
            return;
        }
        let now = Instant::now();
        if self.next_refresh.is_none_or(|next| next <= now) {
            self.live = Some(read_latest(Path::new(self.path.trim())));
            self.next_refresh = Some(now + REFRESH_INTERVAL);
        }
        if let Some(next) = self.next_refresh {
            ctx.request_repaint_after(next.saturating_duration_since(now));
        }
    }

    pub fn show(&mut self, ui: &mut egui::Ui, simulation: Option<&str>) {
        ui.set_max_width(285.0);
        ui.horizontal(|ui| {
            let button = if self.enabled { "On" } else { "Off" };
            if ui.toggle_value(&mut self.enabled, button).changed() {
                self.next_refresh = None;
                self.live = None;
                ui.ctx().request_repaint();
            }
            egui::ComboBox::from_id_salt("network-mode")
                .selected_text(self.mode.label())
                .show_ui(ui, |ui| {
                    for mode in [Mode::Live, Mode::Simulation, Mode::None] {
                        if ui
                            .selectable_value(&mut self.mode, mode, mode.label())
                            .changed()
                        {
                            ui.ctx().request_repaint();
                        }
                    }
                });
        });
        if !self.enabled || self.mode == Mode::None {
            return;
        }
        if self.mode == Mode::Simulation {
            ui.vertical(|ui| {
                ui.add(
                    egui::Slider::new(&mut self.simulation_speed, 0.25..=4.0)
                        .text("Speed")
                        .fixed_decimals(2)
                        .suffix("×")
                        .logarithmic(true),
                );
                if ui
                    .add_enabled(simulation.is_some(), egui::Button::new("Replay path"))
                    .clicked()
                {
                    self.replay_path();
                    ui.ctx().request_repaint();
                }
                ui.add_space(2.0);
                ui.add(
                    egui::Label::new(simulation.unwrap_or("Waiting for a simulation")).wrap(),
                );
            });
            return;
        }
        if ui
            .add(egui::TextEdit::singleline(&mut self.path).hint_text("Trace JSONL path"))
            .changed()
        {
            self.live = None;
            self.next_refresh = None;
            ui.ctx().request_repaint();
        }
        match &self.live {
            Some(Ok(Some(record))) => {
                ui.label(record.summary());
                if let Some(rule) = &record.meta.error_rule {
                    ui.label(format!("Observed rule: {rule}"));
                }
            }
            Some(Err(error)) => {
                ui.label(format!("Trace unavailable: {error}"));
            }
            Some(Ok(None)) | None if !self.path.trim().is_empty() => {
                ui.label("Waiting for a provider trace record");
            }
            _ => {}
        }
    }
}

#[derive(Deserialize)]
struct CallRecord {
    provider: String,
    model: String,
    outcome: String,
    http_status: Option<i64>,
    error_code: Option<String>,
    #[serde(default)]
    meta: CallMetadata,
}

#[derive(Default, Deserialize)]
struct CallMetadata {
    error_rule: Option<String>,
    response_http_status: Option<i64>,
}

impl CallRecord {
    fn summary(&self) -> String {
        let mut summary = format!("{} · {} · {}", self.provider, self.model, self.outcome);
        if let Some(status) = self.meta.response_http_status.or(self.http_status) {
            summary.push_str(&format!(" · HTTP {status}"));
        }
        if let Some(code) = &self.error_code {
            summary.push_str(&format!(" · {code}"));
        }
        summary
    }
}

fn read_latest(path: &Path) -> io::Result<Option<CallRecord>> {
    if !fs::metadata(path)?.is_file() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "Expected a trace file",
        ));
    }
    let mut file = File::open(path)?;
    let len = file.metadata()?.len();
    let start = len.saturating_sub(TRACE_WINDOW_BYTES);
    file.seek(SeekFrom::Start(start))?;
    let mut bytes = Vec::new();
    file.take(len - start).read_to_end(&mut bytes)?;
    Ok(latest_complete_record(&bytes, start > 0))
}

fn latest_complete_record(bytes: &[u8], partial_start: bool) -> Option<CallRecord> {
    let end = bytes.iter().rposition(|byte| *byte == b'\n')?;
    let complete = &bytes[..end];
    let start = if partial_start {
        complete.iter().position(|byte| *byte == b'\n')? + 1
    } else {
        0
    };
    complete[start..]
        .rsplit(|byte| *byte == b'\n')
        .find_map(|line| serde_json::from_slice::<CallRecord>(line).ok())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_latest_complete_provider_record_and_ignores_other_events() {
        let bytes = b"partial header\n\
            {\"provider\":\"groq\",\"model\":\"test\",\"outcome\":\"failover\",\"http_status\":429,\"error_code\":\"RATE_LIMIT_EXCEEDED\",\"meta\":{\"response_http_status\":200,\"error_rule\":\"limit\"}}\n\
            {\"event\":\"circuit_open\"}\n\
            {\"provider\":";
        let record = latest_complete_record(bytes, true).unwrap();
        assert_eq!(
            record.summary(),
            "groq · test · failover · HTTP 200 · RATE_LIMIT_EXCEEDED"
        );
        assert_eq!(record.meta.error_rule.as_deref(), Some("limit"));
        assert!(latest_complete_record(b"partial header\n", true).is_none());
    }
}
