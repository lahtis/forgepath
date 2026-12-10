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
mod tests {
    use super::*;

    #[test]
    #[ignore = "requires the local raw trace from benchmark 1.48"]
    fn replays_the_actual_benchmark_trace() {
        let events = load(&default_path()).unwrap();
        assert_eq!(events.len(), 52);
        let start = events
            .iter()
            .position(|event| event.result == "Cooldown · 390 s")
            .unwrap();
        assert_eq!(events[start + 1].label, "HTTP 429");
        assert!(events[start + 1].source.contains("Retry-After 390 s"));
        assert_eq!(events[start + 2].result, "Cooldown skip");
        assert_eq!(events[start + 3].result, "Rate limit skip");
        assert!(events[start + 6].success);
        let graph = crate::graph::benchmark_graph(&events);
        let route_count = graph
            .nodes()
            .filter(|node| matches!(node, crate::graph::PolicyNode::Rule { .. }))
            .count();
        assert_eq!(route_count, 5);
        for event in &events {
            assert!(graph.nodes().any(|node| matches!(node, crate::graph::PolicyNode::Rule { id, .. } if id == &event.route_id())));
            assert!(crate::animation::Route::from_outcome(&graph, &event.outcome()).is_some());
        }
    }

    #[test]
    fn keeps_logged_order_and_ignores_diagnostics() {
        let trace = br#"
{"event":"model_call_started","provider":"groq","model":"test"}
{"event":"circuit_open","provider":"groq","model":"test","cooldown_seconds":390,"timestamp":11}
{"provider":"groq","model":"test","http_status":429,"error_code":"RATE_LIMIT_EXCEEDED","outcome":"failover","timestamp":10,"latency_ms":1100,"meta":{"retry_after":390}}
{"event":"provider_cooldown_skip","provider":"codestral","model":"test"}
{"event":"provider_rate_limit_skip","provider":"openrouter","model":"test"}
{"provider":"ollama","model":"test","http_status":200,"outcome":"success"}
"#;
        let events = parse(&trace[..]).unwrap();
        assert_eq!(
            events
                .iter()
                .map(|event| event.result.as_str())
                .collect::<Vec<_>>(),
            [
                "Cooldown · 390 s",
                "RATE_LIMIT_EXCEEDED",
                "Cooldown skip",
                "Rate limit skip",
                "Success"
            ]
        );
        assert!(events[0].cooldown);
        assert!(events[1].source.contains("Retry-After 390 s"));
        assert_eq!(events[1].time, Some(11.1));
        assert!(events[2].time.is_none());
        assert!(events[4].success);
    }
}
