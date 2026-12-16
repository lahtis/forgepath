use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};

use serde::Deserialize;

use crate::Outcome;

pub const DEFAULT_TRACE: &str =
    "docs/compare-runs/1.48/diff/trace-02-in-app-py-import-optional-from-typing-and-use-opti.jsonl";

#[derive(Deserialize)]
struct TraceRow {
    event: Option<String>,
    provider: Option<String>,
    model: Option<String>,
    outcome: Option<String>,
    http_status: Option<u16>,
    error_code: Option<String>,
    cooldown_seconds: Option<f64>,
    timestamp: Option<f64>,
    latency_ms: Option<f64>,
    #[serde(default)]
    meta: Metadata,
}

#[derive(Default, Deserialize)]
struct Metadata {
    retry_after: Option<f64>,
    response_http_status: Option<u16>,
}

#[derive(Debug)]
pub struct Event {
    pub label: String,
    pub source: String,
    pub result: String,
    pub time: Option<f64>,
    pub cooldown: bool,
    pub success: bool,
    status: Option<u16>,
}

impl Event {
    pub fn route_id(&self) -> String {
        format!("{}\0{}", self.label, self.result)
    }

    pub fn outcome(&self) -> Outcome {
        Outcome {
            rule_id: Some(self.route_id()),
            code: Some(self.result.clone()),
            cooldown: self.cooldown.then(|| "recorded".into()),
            success_status: self.status.filter(|_| self.success),
        }
    }

    fn from_row(row: TraceRow) -> Option<Self> {
        let provider = row.provider?;
        let model = row.model?;
        let status = row.meta.response_http_status.or(row.http_status);
        let mut source = format!("{provider} · {model}");
        let mut time = row.timestamp;
        let (label, result, cooldown, success) = match row.event.as_deref() {
            Some("circuit_open") => (
                "Circuit opened".into(),
                format!("Cooldown · {} s", row.cooldown_seconds?),
                true,
                false,
            ),
            Some("provider_cooldown_skip") => (
                "Provider skipped".into(),
                "Cooldown skip".into(),
                true,
                false,
            ),
            Some("provider_rate_limit_skip") => (
                "Provider skipped".into(),
                "Rate limit skip".into(),
                false,
                false,
            ),
            None => {
                let outcome = row.outcome?;
                let success = outcome == "success";
                time = time.map(|start| start + row.latency_ms.unwrap_or_default() / 1000.0);
                if let Some(wait) = row.meta.retry_after {
                    source.push_str(&format!(" · Retry-After {wait} s"));
                }
                let label = status
                    .map_or_else(|| "Provider response".into(), |code| format!("HTTP {code}"));
                let result = row
                    .error_code
                    .unwrap_or_else(|| if success { "Success".into() } else { outcome });
                (label, result, false, success)
            }
            _ => return None,
        };
        Some(Self {
            label,
            source,
            result,
            time,
            cooldown,
            success,
            status,
        })
    }
}

pub fn default_path() -> PathBuf {
    std::env::current_dir()
        .ok()
        .and_then(|cwd| {
            cwd.ancestors()
                .map(|directory| directory.join(DEFAULT_TRACE))
                .find(|path| path.is_file())
        })
        .unwrap_or_else(|| DEFAULT_TRACE.into())
}

pub fn load(path: &Path) -> Result<Vec<Event>, String> {
    let file = std::fs::File::open(path)
        .map_err(|error| format!("Could not open {}: {error}", path.display()))?;
    parse(BufReader::new(file))
}

pub(super) fn parse(reader: impl BufRead) -> Result<Vec<Event>, String> {
    let mut events = Vec::new();
    for (index, line) in reader.lines().enumerate() {
        let line = line.map_err(|error| format!("Line {}: {error}", index + 1))?;
        if line.trim().is_empty() {
            continue;
        }
        let row: TraceRow =
            serde_json::from_str(&line).map_err(|error| format!("Line {}: {error}", index + 1))?;
        events.extend(Event::from_row(row));
    }
    if events.is_empty() {
        return Err("The trace contains no replayable provider events".into());
    }
    Ok(events)
}

#[cfg(test)]
#[path = "tests/benchmark.rs"]
mod tests;
