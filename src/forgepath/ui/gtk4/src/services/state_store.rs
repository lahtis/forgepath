//! Append-only local chat/task log (JSONL). Source of truth for UI state.
//! Vector index is derived later and must be rebuildable from this log.

use crate::domain::events::ChatMessage;
use serde::{Deserialize, Serialize};
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct LogEntry {
    pub kind: String,
    pub created_at: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub project: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub task_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub run_id: Option<String>,
    #[serde(default)]
    pub payload: serde_json::Value,
}

impl LogEntry {
    pub fn chat(message: ChatMessage) -> Self {
        Self {
            kind: "chat".to_string(),
            created_at: message.created_at.clone(),
            project: message.project.clone(),
            task_id: None,
            run_id: message.run_id.clone(),
            payload: serde_json::to_value(message).unwrap_or(serde_json::Value::Null),
        }
    }
}

pub fn default_log_file() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("gtk4-chat.jsonl"))
}

pub fn append_jsonl(path: &Path, entry: &LogEntry) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut f = OpenOptions::new().create(true).append(true).open(path)?;
    let line = serde_json::to_string(entry).unwrap_or_else(|_| "{}".into());
    f.write_all(line.as_bytes())?;
    f.write_all(b"\n")?;
    Ok(())
}

pub fn read_jsonl(path: &Path) -> std::io::Result<Vec<LogEntry>> {
    let file = match OpenOptions::new().read(true).open(path) {
        Ok(f) => f,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(e) => return Err(e),
    };
    let reader = BufReader::new(file);
    let mut out = Vec::new();
    for line in reader.lines() {
        let line = line?;
        let trimmed = line.trim();
        if trimmed.is_empty() { continue; }
        if let Ok(entry) = serde_json::from_str::<LogEntry>(trimmed) {
            out.push(entry);
        }
    }
    Ok(out)
}

pub fn redact_basic(text: &str) -> String {
    // Phase 1 redaction: mask obvious key/token assignments.
    // This is intentionally conservative; deeper redaction belongs in shared core.
    let mut out = text.to_string();
    for prefix in ["OPENAI_API_KEY=", "GEMINI_API_KEY=", "ANTHROPIC_API_KEY=", "MISTRAL_API_KEY=", "COHERE_API_KEY=", "HF_TOKEN="] {
        if let Some(pos) = out.find(prefix) {
            let start = pos + prefix.len();
            let end = out[start..].find(char::is_whitespace).map(|i| start + i).unwrap_or(out.len());
            if end > start {
                out.replace_range(start..end, "[REDACTED]");
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn append_and_read_roundtrip() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("log.jsonl");
        let msg = ChatMessage {
            id: "m1".into(),
            role: "user".into(),
            kind: "chat".into(),
            text: "hei".into(),
            created_at: "2026-12-06T00:00:00Z".into(),
            run_id: None,
            project: Some("/tmp/repo".into()),
        };
        append_jsonl(&file, &LogEntry::chat(msg.clone())).unwrap();
        let entries = read_jsonl(&file).unwrap();
        assert_eq!(entries.len(), 1);
        assert_eq!(entries[0].kind, "chat");
    }

    #[test]
    fn redacts_common_keys() {
        let s = "export OPENAI_API_KEY=sk-123456 SECRET=ok";
        let r = redact_basic(s);
        assert!(r.contains("OPENAI_API_KEY=[REDACTED]"));
        assert!(!r.contains("sk-123456"));
    }
}
