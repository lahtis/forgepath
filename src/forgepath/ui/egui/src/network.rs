use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom};
use std::path::Path;
use std::time::{Duration, Instant};

use eframe::egui;
use serde::Deserialize;

use crate::benchmark::{self, Event};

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

struct BenchmarkReplay {
    path: String,
    events: Vec<Event>,
    revision: usize,
    current: Option<usize>,
    playing: bool,
    error: Option<String>,
}

impl Default for BenchmarkReplay {
    fn default() -> Self {
        Self {
            path: benchmark::default_path().to_string_lossy().into_owned(),
            events: Vec::new(),
            revision: 0,
            current: None,
            playing: false,
            error: None,
        }
    }
}

pub struct Network {
    pub enabled: bool,
    pub mode: Mode,
    path: String,
    simulation_speed: f32,
    benchmark_selected: bool,
    benchmark: BenchmarkReplay,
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
            benchmark_selected: false,
            benchmark: BenchmarkReplay::default(),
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

    pub fn is_benchmark(&self) -> bool {
        self.simulates() && self.benchmark_selected
    }

    pub fn select_single_input(&mut self) {
        if self.benchmark_selected {
            self.benchmark_selected = false;
            self.benchmark.playing = false;
            self.playback = None;
        }
    }

    pub fn benchmark_event(&self) -> Option<&Event> {
        self.benchmark
            .current
            .and_then(|index| self.benchmark.events.get(index))
    }

    pub fn benchmark_routes(&self) -> (usize, &[Event]) {
        (self.benchmark.revision, &self.benchmark.events)
    }

    pub fn benchmark_current(&self) -> Option<usize> {
        self.benchmark.current
    }

    fn step_benchmark(&mut self) {
        let next = self.benchmark.current.map_or(0, |index| index + 1);
        if next < self.benchmark.events.len() {
            self.benchmark.current = Some(next);
            self.replay_path();
        } else {
            self.benchmark.playing = false;
        }
    }

    fn load_benchmark(&mut self) {
        self.benchmark.revision = self.benchmark.revision.wrapping_add(1);
        self.benchmark.playing = false;
        self.benchmark.current = None;
        self.playback = None;
        match benchmark::load(Path::new(self.benchmark.path.trim())) {
            Ok(events) => {
                self.benchmark.events = events;
                self.benchmark.error = None;
            }
            Err(error) => {
                self.benchmark.events.clear();
                self.benchmark.error = Some(error);
            }
        }
    }

    fn benchmark_controls(&mut self, ui: &mut egui::Ui) {
        ui.label("1.48 · Diff · Task 02");
        ui.horizontal(|ui| {
            ui.add(
                egui::TextEdit::singleline(&mut self.benchmark.path)
                    .hint_text("Benchmark JSONL path")
                    .desired_width(170.0),
            );
            if ui.button("Load").clicked() {
                self.load_benchmark();
            }
        });
        if let Some(error) = &self.benchmark.error {
            ui.add(egui::Label::new(error).wrap());
        }
        let count = self.benchmark.events.len();
        let step = self.benchmark.current.map_or(0, |index| index + 1);
        ui.horizontal(|ui| {
            if ui
                .add_enabled(step < count, egui::Button::new("Step"))
                .clicked()
            {
                self.benchmark.playing = false;
                self.step_benchmark();
                ui.ctx().request_repaint();
            }
            let label = if self.benchmark.playing {
                "Pause"
            } else {
                "Play"
            };
            if ui
                .add_enabled(count > 0, egui::Button::new(label))
                .clicked()
            {
                self.benchmark.playing = !self.benchmark.playing;
                if self.benchmark.playing {
                    if step == 0 || step == count {
                        self.benchmark.current = None;
                        self.step_benchmark();
                    } else if let Some((previous, _)) = &mut self.playback {
                        *previous = Instant::now();
                    } else {
                        self.replay_path();
                    }
                }
                ui.ctx().request_repaint();
            }
            if ui
                .add_enabled(step > 0, egui::Button::new("Reset"))
                .clicked()
            {
                self.benchmark.playing = false;
                self.benchmark.current = None;
                self.playback = None;
                ui.ctx().request_repaint();
            }
        });
        ui.label(format!("{step} / {count}"));
        let detail = self.benchmark_event().map_or_else(
            || "Waiting for playback".into(),
            |event| event.source.clone(),
        );
        ui.add_sized(
            [240.0, ui.text_style_height(&egui::TextStyle::Body)],
            egui::Label::new(&detail).truncate(),
        )
        .on_hover_text(detail);
    }

    pub fn replay_path(&mut self) {
        if self.simulates() {
            self.playback = Some((Instant::now(), 0.0));
        }
    }

    pub fn animation_progress(&mut self, ctx: &egui::Context) -> Option<f32> {
        if !self.simulates() {
            self.playback = None;
            self.benchmark.playing = false;
            return None;
        }
        let autoplay = self.is_benchmark() && self.benchmark.playing;
        let (previous, elapsed) = self.playback.as_mut()?;
        let now = Instant::now();
        *elapsed += now.duration_since(*previous).as_secs_f32() * self.simulation_speed;
        *previous = now;
        let elapsed = *elapsed;
        if autoplay && let Some(index) = self.benchmark.current {
            let time = self.benchmark.events[index].time;
            let next_time = self
                .benchmark
                .events
                .get(index + 1)
                .and_then(|event| event.time);
            let delay = time
                .zip(next_time)
                .map_or(0.0, |(from, to)| (to - from) as f32);
            let interval = delay.clamp(PATH_DURATION_SECONDS + 0.25, PATH_DURATION_SECONDS + 2.0);
            if elapsed >= interval {
                self.step_benchmark();
                ctx.request_repaint();
                return Some(1.0);
            }
        }
        if autoplay || elapsed < PATH_DURATION_SECONDS {
            ctx.request_repaint();
        }
        Some((elapsed / PATH_DURATION_SECONDS).min(1.0))
    }

    pub fn ready_for_next_path(&self, ctx: &egui::Context) -> bool {
        let Some((_, elapsed)) = self.playback else {
            return true;
        };
        // Keep the arrival visible briefly before clearing it for the next case.
        let remaining = PATH_DURATION_SECONDS + 0.25 * self.simulation_speed - elapsed;
        if remaining <= 0.0 {
            return true;
        }
        ctx.request_repaint_after(Duration::from_secs_f32(remaining / self.simulation_speed));
        false
    }

    pub fn has_live_data(&self) -> bool {
        self.enabled && self.mode == Mode::Live && matches!(self.live, Some(Ok(Some(_))))
    }

    pub fn live_count_key(&self) -> Option<String> {
        if !self.enabled || self.mode != Mode::Live {
            return None;
        }
        match &self.live {
            Some(Ok(Some(record))) => Some(record.summary()),
            _ => None,
        }
    }

    pub fn live_code(&self) -> Option<String> {
        if !self.enabled || self.mode != Mode::Live {
            return None;
        }
        match &self.live {
            Some(Ok(Some(record))) => record.error_code.clone(),
            _ => None,
        }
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
                ui.horizontal(|ui| {
                    let before = self.benchmark_selected;
                    ui.selectable_value(&mut self.benchmark_selected, false, "Single input");
                    ui.selectable_value(&mut self.benchmark_selected, true, "Benchmark replay");
                    if before != self.benchmark_selected {
                        self.benchmark.playing = false;
                        self.playback = None;
                        if self.benchmark_selected && self.benchmark.events.is_empty() {
                            self.load_benchmark();
                        }
                        ui.ctx().request_repaint();
                    }
                });
                if self.benchmark_selected {
                    self.benchmark_controls(ui);
                    return;
                }
                if ui
                    .add_enabled(simulation.is_some(), egui::Button::new("Replay path"))
                    .clicked()
                {
                    self.replay_path();
                    ui.ctx().request_repaint();
                }
                ui.add_space(2.0);
                let status = simulation.unwrap_or("Waiting for a simulation");
                ui.add_sized(
                    [240.0, ui.text_style_height(&egui::TextStyle::Body)],
                    egui::Label::new(status).truncate(),
                )
                .on_hover_text(status);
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
    fn benchmark_step_and_fast_play_advance_the_recorded_route() {
        let ctx = egui::Context::default();
        let trace = b"{\"event\":\"provider_cooldown_skip\",\"provider\":\"groq\",\"model\":\"test\"}\n{\"provider\":\"ollama\",\"model\":\"test\",\"http_status\":200,\"outcome\":\"success\"}\n";
        let mut network = Network {
            benchmark_selected: true,
            simulation_speed: 4.0,
            ..Network::default()
        };
        network.benchmark.events = benchmark::parse(&trace[..]).unwrap();
        network.step_benchmark();
        assert_eq!(network.benchmark_event().unwrap().result, "Cooldown skip");

        network.benchmark.playing = true;
        network.playback = Some((Instant::now() - Duration::from_secs(1), 0.0));
        network.animation_progress(&ctx);
        assert!(network.benchmark_event().unwrap().success);

        network.playback = Some((Instant::now() - Duration::from_secs(1), 0.0));
        network.animation_progress(&ctx);
        assert!(!network.benchmark.playing);
        assert!(network.benchmark_event().unwrap().success);
    }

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
